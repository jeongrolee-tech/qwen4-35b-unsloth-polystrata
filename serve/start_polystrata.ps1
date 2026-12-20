<#
.SYNOPSIS
    A1/A4: Start PolyStrata local API server on 127.0.0.1:8080 with RTX 5060 8GB settings.
.DESCRIPTION
    - Requires .locks/gpu.lock (AGENTS.md GPU lock) and ensures no other server is running.
    - Supports base GGUF from configs/local.env (B0) or a verified training run via -RunDir (F1) or explicit -GgufPath.
    - Builds a runtime config in .locks/polystrata-runtime.json injecting RTX 5060 Laptop 8GB flags
      (--kv q8_0 --cold-q2-lut --tail-skip 4 --defer-rank 4 --vram-reserve-mib 640) and binds strictly to 127.0.0.1.
    - Saves server PID to .locks/server.pid and waits until /v1/models and /api/models/current report ready.
#>
param(
    [string]$LocalEnvPath = "",
    [string]$ServeConfigPath = "",
    [string]$GgufPath = "",
    [string]$RunDir = "",
    [string]$EvalPath = "data/processed/eval.jsonl",
    [string]$BaseConfigPath = "",
    [int]$Port = 0,
    [int]$Context = 0,
    [int]$RamExpertsMib = 0,
    [switch]$NoDraft,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$localEnv = Read-LocalEnv -Path $LocalEnvPath
$serveCfg = Read-ServeConfig -Path $ServeConfigPath

$bindHost = [string]$serveCfg.polystrata.host
Assert-LoopbackHost -BindHost $bindHost

if ($Port -le 0) {
    if ($localEnv.ContainsKey("POLYSTRATA_PORT") -and -not [string]::IsNullOrWhiteSpace($localEnv["POLYSTRATA_PORT"])) {
        $Port = [int]$localEnv["POLYSTRATA_PORT"]
    } else {
        $Port = [int]$serveCfg.polystrata.port
    }
}
if ($Context -le 0) {
    $Context = [int]$serveCfg.polystrata.context
}

$polyRel = if ($localEnv.ContainsKey("POLYSTRATA_DIR") -and -not [string]::IsNullOrWhiteSpace($localEnv["POLYSTRATA_DIR"])) {
    $localEnv["POLYSTRATA_DIR"]
} else {
    "third_party/PolyStrata"
}
$polyDir = if ([System.IO.Path]::IsPathRooted($polyRel)) { $polyRel } else { Join-Path $repoRoot $polyRel }
$terminalDir = Join-Path $polyDir "terminal"

# Resolve target GGUF: -RunDir (I4 verified merged_gguf) > -GgufPath > base from local.env
$modelTag = "base"
if (-not [string]::IsNullOrWhiteSpace($RunDir)) {
    $py = Resolve-BenchPython -RepoRoot $repoRoot
    $envArg = if ([string]::IsNullOrWhiteSpace($LocalEnvPath)) { Join-Path $repoRoot "configs/local.env" } else { $LocalEnvPath }
    $evalFull = if ([System.IO.Path]::IsPathRooted($EvalPath)) { $EvalPath } else { Join-Path $repoRoot $EvalPath }
    Write-Host "[A4] Verifying training run manifest (INTERFACE.md I4): $RunDir"
    $verifiedJson = & $py (Join-Path $repoRoot "bench/manifest.py") `
        --run-dir $RunDir `
        --local-env $envArg `
        --eval $evalFull `
        --require-merged `
        --json
    if ($LASTEXITCODE -ne 0) {
        throw "Manifest verification failed for $RunDir. Do NOT serve unverified or mismatched artifacts."
    }
    $verified = $verifiedJson | ConvertFrom-Json
    $GgufPath = [string]$verified.merged_gguf_path
    $modelTag = [string]$verified.run_id
} elseif (-not [string]::IsNullOrWhiteSpace($GgufPath)) {
    if (-not (Test-Path -LiteralPath $GgufPath)) {
        throw "Specified -GgufPath not found: $GgufPath"
    }
    $GgufPath = (Resolve-Path -LiteralPath $GgufPath).Path
    $modelTag = [System.IO.Path]::GetFileNameWithoutExtension($GgufPath)
} else {
    $GgufPath = Resolve-BaseGgufPath -LocalEnv $localEnv
}

# Locate generated PolyStrata base config (strata-*.json) from A0 setup
$cfgFile = $BaseConfigPath
if ([string]::IsNullOrWhiteSpace($cfgFile)) {
    $candidates = @(Get-ChildItem -Path $terminalDir -Filter "strata-*qwen4*.json" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -notlike "*.shared-settings.json" } |
        Sort-Object LastWriteTime -Descending)
    if ($candidates.Count -eq 0) {
        $candidates = @(Get-ChildItem -Path $terminalDir -Filter "strata-*.json" -File -ErrorAction SilentlyContinue |
            Where-Object { $_.Name -notlike "*.shared-settings.json" } |
            Sort-Object LastWriteTime -Descending)
    }
    if ($candidates.Count -eq 0) {
        throw "No PolyStrata config (terminal/strata-*.json) found in $terminalDir. Run serve/setup_polystrata.ps1 first."
    }
    $cfgFile = $candidates[0].FullName
}
if (-not (Test-Path -LiteralPath $cfgFile)) {
    throw "Base PolyStrata config not found: $cfgFile"
}

$baseCfg = Get-Content -LiteralPath $cfgFile -Raw -Encoding UTF8 | ConvertFrom-Json

# Helper to set or append flag in args list without duplication
$argsList = [System.Collections.Generic.List[string]]::new()
foreach ($item in $baseCfg.args) {
    $argsList.Add([string]$item)
}

function Set-FlagValue {
    param(
        [System.Collections.Generic.List[string]]$List,
        [string]$Flag,
        [string]$Value
    )
    $idx = $List.IndexOf($Flag)
    if ($idx -ge 0) {
        if ($idx + 1 -lt $List.Count) {
            $List[$idx + 1] = $Value
        } else {
            $List.Add($Value)
        }
    } else {
        $List.Add($Flag)
        $List.Add($Value)
    }
}

function Ensure-FlagSwitch {
    param(
        [System.Collections.Generic.List[string]]$List,
        [string]$Flag
    )
    if (-not $List.Contains($Flag)) {
        $List.Add($Flag)
    }
}

function Remove-FlagSwitch {
    param(
        [System.Collections.Generic.List[string]]$List,
        [string]$Flag
    )
    while ($List.Contains($Flag)) {
        [void]$List.Remove($Flag)
    }
}

Set-FlagValue -List $argsList -Flag "--model" -Value $GgufPath
Set-FlagValue -List $argsList -Flag "--max-context" -Value "$Context"
Set-FlagValue -List $argsList -Flag "--kv" -Value ([string]$serveCfg.polystrata.kv)
Set-FlagValue -List $argsList -Flag "--vram-reserve-mib" -Value ([string]$serveCfg.polystrata.vram_reserve_mib)

# Apply RTX 5060 Laptop 8GB / 32GB RAM recommended flags from docs/models/qwen4.md
$rtxFlags = @($serveCfg.polystrata.rtx5060_8gb_args)
$i = 0
while ($i -lt $rtxFlags.Count) {
    $tok = [string]$rtxFlags[$i]
    if ($i + 1 -lt $rtxFlags.Count -and -not ([string]$rtxFlags[$i + 1]).StartsWith("--")) {
        Set-FlagValue -List $argsList -Flag $tok -Value ([string]$rtxFlags[$i + 1])
        $i += 2
    } else {
        Ensure-FlagSwitch -List $argsList -Flag $tok
        $i += 1
    }
}

# Leave --cold-lut and --lock-experts OFF on 32GB RAM so the 11.52 GiB PLE shard stays in OS page cache.
Remove-FlagSwitch -List $argsList -Flag "--cold-lut"
Remove-FlagSwitch -List $argsList -Flag "--lock-experts"

$effectiveRamCap = $RamExpertsMib
if ($effectiveRamCap -le 0 -and $null -ne $serveCfg.polystrata.ram_experts_mib) {
    $effectiveRamCap = [int]$serveCfg.polystrata.ram_experts_mib
}
if ($effectiveRamCap -gt 0) {
    Set-FlagValue -List $argsList -Flag "--ram-experts-mib" -Value "$effectiveRamCap"
}

$useNoDraft = $NoDraft.IsPresent -or ([bool]$serveCfg.polystrata.no_draft)
if ($useNoDraft) {
    Ensure-FlagSwitch -List $argsList -Flag "--no-draft"
} else {
    Remove-FlagSwitch -List $argsList -Flag "--no-draft"
}

# Build runtime config in .locks/polystrata-runtime.json
$locksDir = Join-Path $repoRoot ".locks"
New-Item -ItemType Directory -Force -Path $locksDir | Out-Null

$runtimeCfg = [ordered]@{}
foreach ($prop in $baseCfg.PSObject.Properties) {
    $runtimeCfg[$prop.Name] = $prop.Value
}
$runtimeCfg["args"] = @($argsList)
$runtimeCfg["host"] = $bindHost
$runtimeCfg["port"] = $Port
$runtimeCfg["open_browser"] = $false
if ($useNoDraft) {
    $runtimeCfg["mtp"] = $false
}
$runtimeCfgPath = Join-Path $locksDir "polystrata-runtime.json"
$serverArgsStr = ($argsList -join " ")

if ($DryRun) {
    Write-Host "[DryRun] Target GGUF: $GgufPath"
    Write-Host "[DryRun] Bind: http://$bindHost`:$Port/v1"
    Write-Host "[DryRun] Engine args: $serverArgsStr"
    Write-Host "[DryRun] Runtime config preview:"
    ($runtimeCfg | ConvertTo-Json -Depth 6) | Write-Host
    exit 0
}

Assert-GpuLockPresent -RepoRoot $repoRoot -ExpectedOwner "antigravity"
Assert-NoRunningServer -RepoRoot $repoRoot

$polyVenvPy = Join-Path $terminalDir ".venv/Scripts/python.exe"
if (-not (Test-Path -LiteralPath $polyVenvPy)) {
    $bundledPy = Join-Path $terminalDir "python/python.exe"
    if (Test-Path -LiteralPath $bundledPy) {
        $polyVenvPy = $bundledPy
    } else {
        throw "PolyStrata Python runtime not found at $polyVenvPy. Run serve/setup_polystrata.ps1 first."
    }
}
$serverPy = Join-Path $terminalDir "serve/server.py"
if (-not (Test-Path -LiteralPath $serverPy)) {
    throw "PolyStrata server.py not found at $serverPy"
}

# When serving the base model from terminal/strata-*.json, update that config in-place (keeping a one-time .orig.bak)
# so `polystrata.py benchmark --model <id>` recognizes the already-loaded model via /api/models/current without reloading.
$targetCfgPath = $runtimeCfgPath
if ($modelTag -eq "base" -and -not $DryRun) {
    $origBak = $cfgFile + ".orig.bak"
    if (-not (Test-Path -LiteralPath $origBak)) {
        Copy-Item -LiteralPath $cfgFile -Destination $origBak
    }
    $targetCfgPath = $cfgFile
}

# Write UTF-8 without BOM
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($runtimeCfgPath, ($runtimeCfg | ConvertTo-Json -Depth 6), $utf8NoBom)
if ($targetCfgPath -ne $runtimeCfgPath) {
    [System.IO.File]::WriteAllText($targetCfgPath, ($runtimeCfg | ConvertTo-Json -Depth 6), $utf8NoBom)
}

$outLog = Join-Path $locksDir "polystrata-server.out.log"
$errLog = Join-Path $locksDir "polystrata-server.err.log"
$pidFile = Join-Path $locksDir "server.pid"
$argsFile = Join-Path $locksDir "server.args"

$env:HF_HUB_OFFLINE = "1"
$env:PYTHONUTF8 = "1"

$procArgs = @(
    "`"$serverPy`"",
    "--engine", "strata",
    "--config", "`"$targetCfgPath`"",
    "--port", "$Port"
)

Write-Host "[A1] Starting PolyStrata ($modelTag) on http://$bindHost`:$Port/v1 ..."
Write-Host "[A1] Engine args: $serverArgsStr"
Write-Host "[A1] Note: Close heavy desktop apps on 32GB RAM before loading UD-Q4_K_XL."

$proc = Start-Process -FilePath $polyVenvPy `
    -ArgumentList $procArgs `
    -WorkingDirectory $terminalDir `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog `
    -PassThru `
    -WindowStyle Hidden

[System.IO.File]::WriteAllText($pidFile, "$($proc.Id)", $utf8NoBom)
[System.IO.File]::WriteAllText($argsFile, $serverArgsStr, $utf8NoBom)

$timeoutSec = [int]$serveCfg.polystrata.health_timeout_s
$deadline = (Get-Date).AddSeconds($timeoutSec)
$modelsUrl = "http://$bindHost`:$Port/v1/models"
$currentUrl = "http://$bindHost`:$Port/api/models/current"
$ready = $false

while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
        $errTail = if (Test-Path -LiteralPath $errLog) { (Get-Content -LiteralPath $errLog -Tail 30) -join "`n" } else { "" }
        $outTail = if (Test-Path -LiteralPath $outLog) { (Get-Content -LiteralPath $outLog -Tail 30) -join "`n" } else { "" }
        throw "PolyStrata server exited early (code $($proc.ExitCode)).`n--- STDERR ---`n$errTail`n--- STDOUT ---`n$outTail"
    }
    try {
        $resp = Invoke-RestMethod -Uri $modelsUrl -TimeoutSec 5 -Method Get
        if ($null -ne $resp -and $null -ne $resp.data) {
            try {
                $cur = Invoke-RestMethod -Uri $currentUrl -TimeoutSec 5 -Method Get
                if ($null -eq $cur.loaded -or $cur.loaded -eq $true) {
                    $ready = $true
                    break
                }
            } catch {
                $ready = $true
                break
            }
        }
    } catch {
        # Still loading model weights
    }
    Start-Sleep -Seconds 2
}

if (-not $ready) {
    Write-Warning "PolyStrata did not become ready within $timeoutSec s. Stopping PID $($proc.Id)..."
    & (Join-Path $PSScriptRoot "stop_server.ps1")
    throw "PolyStrata healthcheck timed out ($modelsUrl). Check $errLog and $outLog."
}

Write-Host "[A1] PolyStrata READY (PID $($proc.Id)) at http://$bindHost`:$Port/v1"
try {
    $modelsResp = Invoke-RestMethod -Uri $modelsUrl -TimeoutSec 5 -Method Get
    $modelIds = ($modelsResp.data | ForEach-Object { $_.id }) -join ", "
    Write-Host "[A1] /v1/models -> $modelIds"
} catch {
    Write-Warning "Could not print /v1/models summary: $_"
}
