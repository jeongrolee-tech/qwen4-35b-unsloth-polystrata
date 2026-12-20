Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# Ensure Python stdout/stderr (UTF-8) is decoded as UTF-8 in PowerShell 5.1 (avoids CP949 mojibake on non-ASCII paths).
$script:Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = $script:Utf8NoBom
try { [Console]::OutputEncoding = $script:Utf8NoBom } catch { }
try { [Console]::InputEncoding = $script:Utf8NoBom } catch { }
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

function Get-RepoRoot {
    return (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
}

function Read-LocalEnv {
    param(
        [string]$Path = ""
    )
    $root = Get-RepoRoot
    if ([string]::IsNullOrWhiteSpace($Path)) {
        $Path = Join-Path $root "configs/local.env"
    }
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Missing local env file: $Path. Copy configs/local.env.example to configs/local.env and set QWEN4_GGUF_DIR (do NOT download the base model)."
    }
    $envMap = @{}
    foreach ($rawLine in (Get-Content -LiteralPath $Path -Encoding UTF8)) {
        $line = $rawLine.Trim()
        if ($line.Length -eq 0 -or $line.StartsWith("#")) {
            continue
        }
        $idx = $line.IndexOf("=")
        if ($idx -lt 1) {
            continue
        }
        $key = $line.Substring(0, $idx).Trim()
        $val = $line.Substring($idx + 1).Trim()
        if (($val.StartsWith('"') -and $val.EndsWith('"')) -or ($val.StartsWith("'") -and $val.EndsWith("'"))) {
            $val = $val.Substring(1, $val.Length - 2)
        }
        $envMap[$key] = $val
    }
    return $envMap
}

function Read-ServeConfig {
    param(
        [string]$Path = ""
    )
    $root = Get-RepoRoot
    if ([string]::IsNullOrWhiteSpace($Path)) {
        $Path = Join-Path $root "configs/serve.json"
    }
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Missing serve config: $Path"
    }
    return (Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json)
}

function Resolve-BaseGgufPath {
    param(
        [hashtable]$LocalEnv
    )
    $dir = $LocalEnv["QWEN4_GGUF_DIR"]
    $shard1 = $LocalEnv["QWEN4_GGUF_SHARD1"]
    if ([string]::IsNullOrWhiteSpace($dir)) {
        throw "QWEN4_GGUF_DIR is empty in configs/local.env. Base model download is forbidden; wait for the user's download and fill configs/local.env."
    }
    if ([string]::IsNullOrWhiteSpace($shard1)) {
        throw "QWEN4_GGUF_SHARD1 is empty in configs/local.env."
    }
    $fullShard1 = Join-Path $dir $shard1
    if (-not (Test-Path -LiteralPath $fullShard1)) {
        throw "Base GGUF shard1 not found at: $fullShard1. Do NOT download the base model."
    }
    if ($shard1 -match "-00001-of-00002\.gguf$") {
        $shard2Name = $shard1 -replace "-00001-of-00002\.gguf$", "-00002-of-00002.gguf"
        $fullShard2 = Join-Path $dir $shard2Name
        if (-not (Test-Path -LiteralPath $fullShard2)) {
            throw "Expected PLE shard2 not found beside shard1: $fullShard2"
        }
    }
    return (Resolve-Path -LiteralPath $fullShard1).Path
}

function Assert-LoopbackHost {
    param(
        [string]$BindHost
    )
    if ($BindHost -ne "127.0.0.1") {
        throw "Security policy (AGENTS.md Rule 6): server host must be 127.0.0.1, got '$BindHost'."
    }
}

function Assert-GpuLockPresent {
    param(
        [string]$RepoRoot,
        [string]$ExpectedOwner = "antigravity"
    )
    $lockPath = Join-Path $RepoRoot ".locks/gpu.lock"
    if (-not (Test-Path -LiteralPath $lockPath)) {
        throw "GPU lock missing ($lockPath). Acquire .locks/gpu.lock before starting any GPU server (AGENTS.md GPU lock)."
    }
    $owner = (Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8).Trim()
    if (-not ($owner -match ("^" + [regex]::Escape($ExpectedOwner) + "(\s|$)"))) {
        throw "다른 에이전트가 GPU 사용 중 ($lockPath): '$owner' (expected owner prefix '$ExpectedOwner')."
    }
    Write-Host "[gpu-lock] Active lock ($ExpectedOwner): $owner"
}

function Assert-NoRunningServer {
    param(
        [string]$RepoRoot
    )
    $pidPath = Join-Path $RepoRoot ".locks/server.pid"
    if (Test-Path -LiteralPath $pidPath) {
        $existingPidText = (Get-Content -LiteralPath $pidPath -Raw -Encoding UTF8).Trim()
        $existingPid = 0
        if ([int]::TryParse($existingPidText, [ref]$existingPid)) {
            $proc = Get-Process -Id $existingPid -ErrorAction SilentlyContinue
            if ($null -ne $proc) {
                throw "Another server process is already running (PID $existingPid from $pidPath). Run serve/stop_server.ps1 first."
            }
        }
        Remove-Item -LiteralPath $pidPath -Force
    }
}

function Resolve-BenchPython {
    param(
        [string]$RepoRoot
    )
    $venvPy = Join-Path $RepoRoot ".venv-bench/Scripts/python.exe"
    if (Test-Path -LiteralPath $venvPy) {
        return $venvPy
    }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($null -ne $pyCmd) {
        return $pyCmd.Source
    }
    throw "Python interpreter not found (.venv-bench/Scripts/python.exe or python on PATH)."
}

function Assert-NoGgufInThirdParty {
    param(
        [string]$RepoRoot
    )
    $tp = Join-Path $RepoRoot "third_party"
    if (-not (Test-Path -LiteralPath $tp)) {
        return
    }
    $tracked = @{}
    $polyDir = Join-Path $tp "PolyStrata"
    if (Test-Path -LiteralPath (Join-Path $polyDir ".git")) {
        $trackedRel = & git -C $polyDir ls-files "*.gguf" 2>$null
        if ($LASTEXITCODE -eq 0 -and $null -ne $trackedRel) {
            foreach ($rel in $trackedRel) {
                if (-not [string]::IsNullOrWhiteSpace($rel)) {
                    $full = (Resolve-Path -LiteralPath (Join-Path $polyDir $rel) -ErrorAction SilentlyContinue)
                    if ($null -ne $full) {
                        $tracked[$full.Path.ToLowerInvariant()] = $true
                    }
                }
            }
        }
    }
    $found = @(Get-ChildItem -Path $tp -Recurse -Filter "*.gguf" -File -ErrorAction SilentlyContinue |
        Where-Object { -not $tracked.ContainsKey($_.FullName.ToLowerInvariant()) })
    if ($found.Count -gt 0) {
        $names = ($found | ForEach-Object { $_.FullName }) -join ", "
        throw "SAFETY VIOLATION: newly downloaded/untracked .gguf file(s) detected under third_party/: $names. Base model downloads are strictly forbidden."
    }
}

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$ArgumentList = @(),
        [string]$LogPrefix = "native",
        [scriptblock]$LogCallback = $null
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $stdoutLines = [System.Collections.Generic.List[string]]::new()
    $stderrLines = [System.Collections.Generic.List[string]]::new()
    $code = 0
    try {
        $merged = & $FilePath @ArgumentList 2>&1
        $code = if ($null -eq $LASTEXITCODE) { 0 } else { [int]$LASTEXITCODE }
        foreach ($item in @($merged)) {
            if ($null -eq $item) {
                continue
            }
            if ($item -is [System.Management.Automation.ErrorRecord]) {
                $text = if ($null -ne $item.Exception -and -not [string]::IsNullOrEmpty($item.Exception.Message)) {
                    $item.Exception.Message
                } else {
                    $item.ToString()
                }
                $stderrLines.Add($text)
                if ($null -ne $LogCallback) {
                    & $LogCallback "  [$LogPrefix][stderr] $text"
                }
            } else {
                $text = "$item"
                $stdoutLines.Add($text)
                if ($null -ne $LogCallback) {
                    & $LogCallback "  [$LogPrefix] $text"
                }
            }
        }
    } finally {
        $ErrorActionPreference = $prevEap
    }
    return [ordered]@{
        exit_code = $code
        stdout    = ($stdoutLines -join "`n")
        stderr    = ($stderrLines -join "`n")
    }
}
