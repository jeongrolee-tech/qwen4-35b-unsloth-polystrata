<#
.SYNOPSIS
    A5 (Fallback): Start llama.cpp llama-server on 127.0.0.1:8081 for B0L (base) or F2L (base + --lora).
.DESCRIPTION
    Used ONLY if F1 (merged GGUF on PolyStrata) fails or merged_gguf is null (docs/TASKS.md A5, docs/INTERFACE.md I5/I6).
    Requires llama.cpp Windows CUDA 12.8+/13 build with Qwen4 support (PR #33626+) installed in third_party/llama.cpp.
#>
param(
    [string]$LocalEnvPath = "",
    [string]$ServeConfigPath = "",
    [string]$RunDir = "",
    [string]$LoraPath = "",
    [string]$EvalPath = "data/processed/eval.jsonl",
    [int]$Port = 0,
    [int]$Context = 0,
    [int]$NCpuMoe = 0,
    [string[]]$ExtraArgs = @(),
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$localEnv = Read-LocalEnv -Path $LocalEnvPath
$serveCfg = Read-ServeConfig -Path $ServeConfigPath

$bindHost = [string]$serveCfg.llamacpp.host
Assert-LoopbackHost -BindHost $bindHost

if ($Port -le 0) {
    if ($localEnv.ContainsKey("LLAMACPP_PORT") -and -not [string]::IsNullOrWhiteSpace($localEnv["LLAMACPP_PORT"])) {
        $Port = [int]$localEnv["LLAMACPP_PORT"]
    } else {
        $Port = [int]$serveCfg.llamacpp.port
    }
}
if ($Context -le 0) {
    $Context = [int]$serveCfg.llamacpp.context
}

$llamaRel = if ($localEnv.ContainsKey("LLAMACPP_DIR") -and -not [string]::IsNullOrWhiteSpace($localEnv["LLAMACPP_DIR"])) {
    $localEnv["LLAMACPP_DIR"]
} else {
    "third_party/llama.cpp"
}
$llamaDir = if ([System.IO.Path]::IsPathRooted($llamaRel)) { $llamaRel } else { Join-Path $repoRoot $llamaRel }
$llamaServer = Join-Path $llamaDir "llama-server.exe"

$baseGguf = Resolve-BaseGgufPath -LocalEnv $localEnv

if (-not [string]::IsNullOrWhiteSpace($RunDir)) {
    $py = Resolve-BenchPython -RepoRoot $repoRoot
    $envArg = if ([string]::IsNullOrWhiteSpace($LocalEnvPath)) { Join-Path $repoRoot "configs/local.env" } else { $LocalEnvPath }
    $evalFull = if ([System.IO.Path]::IsPathRooted($EvalPath)) { $EvalPath } else { Join-Path $repoRoot $EvalPath }
    Write-Host "[A5] Verifying training run manifest (INTERFACE.md I4): $RunDir"
    $verifiedJson = & $py (Join-Path $repoRoot "bench/manifest.py") `
        --run-dir $RunDir `
        --local-env $envArg `
        --eval $evalFull `
        --json
    if ($LASTEXITCODE -ne 0) {
        throw "Manifest verification failed for $RunDir."
    }
    $verified = $verifiedJson | ConvertFrom-Json
    $LoraPath = [string]$verified.adapter_gguf_path
}

$argsList = [System.Collections.Generic.List[string]]::new()
$argsList.Add("-m")
$argsList.Add($baseGguf)
$argsList.Add("--host")
$argsList.Add($bindHost)
$argsList.Add("--port")
$argsList.Add("$Port")
$argsList.Add("-c")
$argsList.Add("$Context")

foreach ($a in @($serveCfg.llamacpp.extra_args)) {
    $argsList.Add([string]$a)
}

$effectiveNCpuMoe = $NCpuMoe
if ($effectiveNCpuMoe -le 0 -and $null -ne $serveCfg.llamacpp.n_cpu_moe) {
    $effectiveNCpuMoe = [int]$serveCfg.llamacpp.n_cpu_moe
}
if ($effectiveNCpuMoe -gt 0) {
    $argsList.Add("--n-cpu-moe")
    $argsList.Add("$effectiveNCpuMoe")
}

if (-not [string]::IsNullOrWhiteSpace($LoraPath)) {
    if (-not (Test-Path -LiteralPath $LoraPath)) {
        throw "LoRA GGUF not found: $LoraPath"
    }
    $LoraPath = (Resolve-Path -LiteralPath $LoraPath).Path
    $argsList.Add("--lora")
    $argsList.Add($LoraPath)
}

foreach ($ea in $ExtraArgs) {
    $argsList.Add($ea)
}

$serverArgsStr = ($argsList -join " ")

if ($DryRun) {
    Write-Host "[DryRun] llama-server: $llamaServer"
    Write-Host "[DryRun] Bind: http://$bindHost`:$Port/v1"
    Write-Host "[DryRun] Args: $serverArgsStr"
    exit 0
}

if (-not (Test-Path -LiteralPath $llamaServer)) {
    throw "llama-server.exe not found at $llamaServer. Install a Qwen4-capable (PR #33626+) CUDA 12.8+/13 Windows build into $llamaDir."
}

Assert-GpuLockPresent -RepoRoot $repoRoot -ExpectedOwner "antigravity"
Assert-NoRunningServer -RepoRoot $repoRoot

$locksDir = Join-Path $repoRoot ".locks"
New-Item -ItemType Directory -Force -Path $locksDir | Out-Null
$outLog = Join-Path $locksDir "llamacpp-server.out.log"
$errLog = Join-Path $locksDir "llamacpp-server.err.log"
$pidFile = Join-Path $locksDir "server.pid"
$argsFile = Join-Path $locksDir "server.args"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$env:HF_HUB_OFFLINE = "1"
Write-Host "[A5] Starting llama-server on http://$bindHost`:$Port/v1 ..."
Write-Host "[A5] Args: $serverArgsStr"

$proc = Start-Process -FilePath $llamaServer `
    -ArgumentList @($argsList) `
    -WorkingDirectory $llamaDir `
    -RedirectStandardOutput $outLog `
    -RedirectStandardError $errLog `
    -PassThru `
    -WindowStyle Hidden

[System.IO.File]::WriteAllText($pidFile, "$($proc.Id)", $utf8NoBom)
[System.IO.File]::WriteAllText($argsFile, $serverArgsStr, $utf8NoBom)

$timeoutSec = [int]$serveCfg.llamacpp.health_timeout_s
$deadline = (Get-Date).AddSeconds($timeoutSec)
$healthUrl = "http://$bindHost`:$Port/health"
$modelsUrl = "http://$bindHost`:$Port/v1/models"
$ready = $false

while ((Get-Date) -lt $deadline) {
    if ($proc.HasExited) {
        Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
        $errTail = if (Test-Path -LiteralPath $errLog) { (Get-Content -LiteralPath $errLog -Tail 30) -join "`n" } else { "" }
        throw "llama-server exited early (code $($proc.ExitCode)).`n--- STDERR ---`n$errTail"
    }
    try {
        $h = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 5 -Method Get
        if ($h.status -eq "ok") {
            $ready = $true
            break
        }
    } catch {
        try {
            $m = Invoke-RestMethod -Uri $modelsUrl -TimeoutSec 5 -Method Get
            if ($null -ne $m.data) {
                $ready = $true
                break
            }
        } catch {
            # still loading
        }
    }
    Start-Sleep -Seconds 2
}

if (-not $ready) {
    Write-Warning "llama-server did not become ready within $timeoutSec s. Stopping PID $($proc.Id)..."
    & (Join-Path $PSScriptRoot "stop_server.ps1")
    throw "llama-server healthcheck timed out."
}

Write-Host "[A5] llama-server READY (PID $($proc.Id)) at http://$bindHost`:$Port/v1"
