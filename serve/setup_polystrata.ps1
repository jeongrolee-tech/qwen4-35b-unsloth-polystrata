<#
.SYNOPSIS
    A0: Install PolyStrata and configure an existing local Qwen4-35B-A3B GGUF without downloading any base model.
.DESCRIPTION
    - Clones simplexai-labs/PolyStrata into third_party/PolyStrata (if absent).
    - With -CloneOnly: only ensures the repo clone and verifies zero .gguf files under third_party/.
    - Without -CloneOnly: reads configs/local.env, inspects the existing GGUF header via START-HERE.bat --inspect,
      and runs PolyStrata setup using --custom-gguf ... --yes --no-start (prebuilt CUDA 13 strata-poly, no --build).
    - NEVER runs `--family qwen4 --model UD-Q4_K_XL` without `--custom-gguf`, so the 36GB model is never downloaded.
#>
param(
    [string]$LocalEnvPath = "",
    [string]$ServeConfigPath = "",
    [string]$CustomGgufPath = "",
    [string]$ReleaseTag = "v0.2.20-poly.16",
    [switch]$CloneOnly,
    [switch]$InspectOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$serveCfg = Read-ServeConfig -Path $ServeConfigPath
$polyRel = "third_party/PolyStrata"

if (-not $CloneOnly) {
    $localEnv = Read-LocalEnv -Path $LocalEnvPath
    if ($localEnv.ContainsKey("POLYSTRATA_DIR") -and -not [string]::IsNullOrWhiteSpace($localEnv["POLYSTRATA_DIR"])) {
        $polyRel = $localEnv["POLYSTRATA_DIR"]
    }
}

$polyDir = if ([System.IO.Path]::IsPathRooted($polyRel)) { $polyRel } else { Join-Path $repoRoot $polyRel }
if (-not (Test-Path -LiteralPath $polyDir)) {
    Write-Host "[A0] Cloning simplexai-labs/PolyStrata ($ReleaseTag) into $polyDir ..."
    $parent = Split-Path -Parent $polyDir
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Force -Path $parent | Out-Null
    }
    & git clone --depth 1 --branch $ReleaseTag https://github.com/simplexai-labs/PolyStrata.git $polyDir
    if ($LASTEXITCODE -ne 0) {
        throw "git clone failed with exit code $LASTEXITCODE"
    }
} else {
    Write-Host "[A0] PolyStrata repository already present at $polyDir"
}

Assert-NoGgufInThirdParty -RepoRoot $repoRoot

if ($CloneOnly) {
    Write-Host "[A0] -CloneOnly complete. No GGUF files in third_party/."
    exit 0
}

$terminalDir = Join-Path $polyDir "terminal"
$setupPy = Join-Path $terminalDir "setup.py"
if (-not (Test-Path -LiteralPath $setupPy)) {
    throw "PolyStrata terminal/setup.py not found at $setupPy"
}

$polyVenvPy = Join-Path $terminalDir ".venv/Scripts/python.exe"
if (-not (Test-Path -LiteralPath $polyVenvPy)) {
    Write-Host "[A0] Creating PolyStrata private venv in $terminalDir/.venv ..."
    $basePy = Resolve-BenchPython -RepoRoot $repoRoot
    # Use the underlying system Python if .venv-bench is selected, so PolyStrata venv is independent.
    $pyCfg = Join-Path (Split-Path -Parent (Split-Path -Parent $basePy)) "pyvenv.cfg"
    if (Test-Path -LiteralPath $pyCfg) {
        foreach ($cfgLine in (Get-Content -LiteralPath $pyCfg -Encoding UTF8)) {
            if ($cfgLine -match "^executable\s*=\s*(.+)$") {
                $cand = $Matches[1].Trim()
                if (Test-Path -LiteralPath $cand) {
                    $basePy = $cand
                }
            }
        }
    }
    & $basePy -m venv (Join-Path $terminalDir ".venv")
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $polyVenvPy)) {
        throw "Failed to create PolyStrata venv at $terminalDir/.venv"
    }
}

$targetGguf = $CustomGgufPath
if ([string]::IsNullOrWhiteSpace($targetGguf)) {
    $targetGguf = Resolve-BaseGgufPath -LocalEnv $localEnv
} else {
    if (-not (Test-Path -LiteralPath $targetGguf)) {
        throw "Custom GGUF path not found: $targetGguf"
    }
    $targetGguf = (Resolve-Path -LiteralPath $targetGguf).Path
}

$env:PYTHONUTF8 = "1"
Write-Host "[A0] Inspecting GGUF header (no download): $targetGguf"
& $polyVenvPy $setupPy --inspect $targetGguf
if ($LASTEXITCODE -ne 0) {
    throw "PolyStrata --inspect failed for $targetGguf (exit code $LASTEXITCODE)"
}

Assert-NoGgufInThirdParty -RepoRoot $repoRoot

if ($InspectOnly) {
    Write-Host "[A0] -InspectOnly complete."
    exit 0
}

$polyHost = [string]$serveCfg.polystrata.host
Assert-LoopbackHost -BindHost $polyHost
$polyPort = [int]$serveCfg.polystrata.port
$polyCtx = [int]$serveCfg.polystrata.context
$polyKv = [string]$serveCfg.polystrata.kv
$polyVision = [string]$serveCfg.polystrata.vision
$vramReserve = [int]$serveCfg.polystrata.vram_reserve_mib

# Important: use --custom-gguf with the existing local GGUF + --yes --no-start.
# Do NOT pass `--family qwen4 --model UD-Q4_K_XL` alone (that would trigger a 36GB model download).
$setupArgs = @(
    $setupPy,
    "--setup",
    "--custom-gguf", $targetGguf,
    "--context", "$polyCtx",
    "--kv", "$polyKv",
    "--vision", "$polyVision",
    "--vram-reserve-mib", "$vramReserve",
    "--host", "$polyHost",
    "--port", "$polyPort",
    "--no-browser",
    "--yes",
    "--no-start"
)
Write-Host "[A0] Running PolyStrata setup (prebuilt CUDA 13 strata-poly, --custom-gguf, --no-start):"
Write-Host "     $polyVenvPy $($setupArgs -join ' ')"

& $polyVenvPy @setupArgs
if ($LASTEXITCODE -ne 0) {
    throw "PolyStrata setup failed with exit code $LASTEXITCODE"
}

Assert-NoGgufInThirdParty -RepoRoot $repoRoot
Write-Host "[A0] PolyStrata setup complete. Verified zero .gguf files created under third_party/."
