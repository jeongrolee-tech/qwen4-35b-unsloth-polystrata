<#
.SYNOPSIS
    R24 fair idle-host benchmark runner: PolyStrata B0 (385-row eval + native & API speed)
    followed by llama.cpp B0L (API speed), under matching >= 19 GiB free RAM conditions.
.DESCRIPTION
    Do NOT run without GO and >= 19 GiB available RAM (unless -DryRun).
    Sequence:
      0. Check available RAM >= MinFreeRamGiB (default 19.0 GiB); abort if below.
      1. Acquire .locks/gpu.lock (fail fast if already held).
      (a) Start PolyStrata base (same args as previous B0).
      (b) Re-run B0 385-row eval -> results/B0-polystrata-base/ (requires busy backup present).
      (c) Run bench.speed --mode polystrata (max_tokens=256, prompt_tokens=2000,8000)
          and bench.speed --mode api (max_tokens=128, warmup=1, repeats=2).
      (d) Stop PolyStrata server.
      (e) Start llama.cpp base (no LoRA).
      (f) Run bench.speed --mode api (max_tokens=128, warmup=1, repeats=2)
          -> results/B0L-llamacpp-base/speed_api.json.
      (g) Stop llama.cpp server, check nvidia-smi, and release .locks/gpu.lock in finally.
      (h) Regenerate results/COMPARE.md and diff new B0 vs archived busy B0 predictions.
#>
param(
    [switch]$DryRun,
    [double]$MinFreeRamGiB = 19.0,
    [string]$OutDir = "outputs/r24"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$outFull = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $repoRoot $OutDir }
New-Item -ItemType Directory -Force -Path $outFull | Out-Null

$logPath = Join-Path $outFull "r24.log"
$summaryPath = Join-Path $outFull "r24_summary.json"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($logPath, "", $utf8NoBom)

function Write-R24Log {
    param([string]$Message)
    $ts = Get-Date -Format "yyyy-MM-ddTHH:mm:ssK"
    $line = "[$ts] $Message"
    Write-Host $line
    [System.IO.File]::AppendAllText($logPath, $line + "`n", $utf8NoBom)
}

function Get-HostRamInfo {
    param([string]$PythonExe)
    try {
        $os = Get-CimInstance Win32_OperatingSystem -ErrorAction Stop
        return [ordered]@{
            avail_gib = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
            total_gib = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
        }
    } catch {
        $pyCode = @"
import ctypes, json
class M(ctypes.Structure):
    _fields_ = [('len',ctypes.c_uint32),('load',ctypes.c_uint32),('tot_p',ctypes.c_uint64),('avail_p',ctypes.c_uint64),('tot_pf',ctypes.c_uint64),('avail_pf',ctypes.c_uint64),('tot_v',ctypes.c_uint64),('avail_v',ctypes.c_uint64),('avail_ev',ctypes.c_uint64)]
m = M(); m.len = ctypes.sizeof(m)
ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
print(json.dumps({'avail_gib': round(m.avail_p / (1024**3), 2), 'total_gib': round(m.tot_p / (1024**3), 2)}))
"@
        try {
            $raw = & $PythonExe -c $pyCode 2>$null
            if ($LASTEXITCODE -eq 0 -and -not [string]::IsNullOrWhiteSpace($raw)) {
                $obj = $raw | ConvertFrom-Json
                return [ordered]@{
                    avail_gib = [double]$obj.avail_gib
                    total_gib = [double]$obj.total_gib
                }
            }
        } catch { }
        return [ordered]@{ avail_gib = $null; total_gib = $null }
    }
}

function Invoke-StopServerSafe {
    param([switch]$IsDryRun)
    if ($IsDryRun) {
        Write-R24Log "[DryRun] Would invoke .\serve\stop_server.ps1 and check nvidia-smi."
        return $true
    }
    try {
        $out = & (Join-Path $PSScriptRoot "stop_server.ps1") 2>&1
        foreach ($l in @($out)) { Write-R24Log "  [stop_server] $l" }
        return $true
    } catch {
        Write-R24Log "[WARN] stop_server.ps1 failed: $($_.Exception.Message)"
        return $false
    }
}

$runStart = Get-Date
$py = Resolve-BenchPython -RepoRoot $repoRoot
$serveCfg = Read-ServeConfig
$polyHost = [string]$serveCfg.polystrata.host
$polyPort = [int]$serveCfg.polystrata.port
$llamaHost = [string]$serveCfg.llamacpp.host
$llamaPort = [int]$serveCfg.llamacpp.port
Assert-LoopbackHost -BindHost $polyHost
Assert-LoopbackHost -BindHost $llamaHost

$polyBaseUrl = "http://${polyHost}:${polyPort}/v1"
$llamaBaseUrl = "http://${llamaHost}:${llamaPort}/v1"
$polyModelId = "qwen4-35b-a3b-ud-q4_k_xl"

$evalPath = Join-Path $repoRoot "data/processed/eval.jsonl"
$labelsPath = Join-Path $repoRoot "data/processed/labels.json"
$b0Dir = Join-Path $repoRoot "results/B0-polystrata-base"
$b0BackupDir = Join-Path $repoRoot "outputs/B0-polystrata-base-busy-20261220"
$b0lDir = Join-Path $repoRoot "results/B0L-llamacpp-base"
$logCallback = { param([string]$msg) Write-R24Log $msg }

$ramInfo = Get-HostRamInfo -PythonExe $py
$summary = [ordered]@{
    started_at        = $runStart.ToString("o")
    finished_at       = $null
    duration_s        = $null
    dry_run           = [bool]$DryRun
    min_free_ram_gib  = $MinFreeRamGiB
    avail_ram_gib     = $ramInfo.avail_gib
    total_ram_gib     = $ramInfo.total_gib
    backup_verified   = (Test-Path -LiteralPath (Join-Path $b0BackupDir "predictions.jsonl"))
    lock_acquired     = $false
    lock_released     = $false
    overall_status    = "running"
    failure_reason    = $null
}

Write-R24Log "=== run_r24_bench.ps1 start (DryRun=$($DryRun.IsPresent), MinFreeRamGiB=$MinFreeRamGiB) ==="
Write-R24Log "Host RAM at start: avail=$($ramInfo.avail_gib) GiB / total=$($ramInfo.total_gib) GiB"

$locksDir = Join-Path $repoRoot ".locks"
New-Item -ItemType Directory -Force -Path $locksDir | Out-Null
$lockPath = Join-Path $locksDir "gpu.lock"
$lockTag = if ($DryRun) { "antigravity R24-dryrun $($runStart.ToString('o'))" } else { "antigravity R24 $($runStart.ToString('o'))" }
$acquiredLock = $false
$exitCode = 0

try {
    if (-not $summary.backup_verified) {
        throw "Required backup missing: outputs/B0-polystrata-base-busy-20261220/predictions.jsonl"
    }
    Write-R24Log "[check] Verified backup: outputs/B0-polystrata-base-busy-20261220/"

    if ($null -eq $ramInfo.avail_gib) {
        throw "Unable to measure available host RAM."
    }
    if ($ramInfo.avail_gib -lt $MinFreeRamGiB) {
        $ramMsg = "Available RAM ($($ramInfo.avail_gib) GiB) is below required $MinFreeRamGiB GiB. Close desktop apps before starting."
        if ($DryRun) {
            Write-R24Log "[DryRun][RAM-GATE] Would abort here in real run: $ramMsg"
        } else {
            throw $ramMsg
        }
    } else {
        Write-R24Log "[check] RAM gate passed: $($ramInfo.avail_gib) GiB >= $MinFreeRamGiB GiB"
    }

    # Acquire GPU lock
    if (Test-Path -LiteralPath $lockPath) {
        $existingOwner = (Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8).Trim()
        throw "GPU lock already held (.locks/gpu.lock): '$existingOwner'. Exiting without waiting."
    }
    New-Item -ItemType File -Path $lockPath -Value $lockTag -ErrorAction Stop | Out-Null
    $acquiredLock = $true
    $summary.lock_acquired = $true
    Write-R24Log "[lock] Acquired .locks/gpu.lock ('$lockTag')"

    # (a)-(d) PolyStrata B0
    if ($DryRun) {
        Write-R24Log "[DryRun] (a) Would run: .\serve\start_polystrata.ps1 (same B0 args from configs/serve.json)"
        Write-R24Log "[DryRun] (b) Would clear results/B0-polystrata-base/{predictions.jsonl,metrics.json} and run: .venv-bench/Scripts/python.exe -m bench.eval --base-url $polyBaseUrl --eval data/processed/eval.jsonl --labels data/processed/labels.json --out results/B0-polystrata-base --case B0 --engine polystrata --model base"
        Write-R24Log "[DryRun] (c1) Would run: .venv-bench/Scripts/python.exe -m bench.speed --mode polystrata --model $polyModelId --out results/B0-polystrata-base/speed.json --port $polyPort --max-tokens 256 --prompt-tokens 2000,8000"
        Write-R24Log "[DryRun] (c2) Would run: .venv-bench/Scripts/python.exe -m bench.speed --mode api --base-url $polyBaseUrl --out results/B0-polystrata-base/speed_api.json --max-tokens 128 --warmup 1 --repeats 2"
        Write-R24Log "[DryRun] (d) Would run: .\serve\stop_server.ps1"
        Write-R24Log "[DryRun] (e) Would run: .\serve\start_llamacpp.ps1"
        Write-R24Log "[DryRun] (f) Would run: .venv-bench/Scripts/python.exe -m bench.speed --mode api --base-url $llamaBaseUrl --out results/B0L-llamacpp-base/speed_api.json --max-tokens 128 --warmup 1 --repeats 2"
        Write-R24Log "[DryRun] (g) Would run: .\serve\stop_server.ps1 and check nvidia-smi"
        Write-R24Log "[DryRun] (h) Would run: .venv-bench/Scripts/python.exe -m bench.compare"
        $summary.overall_status = "dry_run_ok"
    } else {
        # (a)-(d) PolyStrata
        try {
            Write-R24Log "[(a)] Starting PolyStrata base server..."
            & (Join-Path $PSScriptRoot "start_polystrata.ps1")

            Write-R24Log "[(b)] Clearing previous B0 eval files (backup verified) and running 385-row B0 eval..."
            Remove-Item -LiteralPath (Join-Path $b0Dir "predictions.jsonl") -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath (Join-Path $b0Dir "metrics.json") -Force -ErrorAction SilentlyContinue
            $evalRes = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                "-m", "bench.eval",
                "--base-url", $polyBaseUrl,
                "--eval", $evalPath,
                "--labels", $labelsPath,
                "--out", $b0Dir,
                "--case", "B0",
                "--engine", "polystrata",
                "--model", "base"
            ) -LogPrefix "B0-eval" -LogCallback $logCallback
            if ($evalRes.exit_code -ne 0) { throw "B0 bench.eval failed (exit $($evalRes.exit_code))" }

            Write-R24Log "[(c1)] Running PolyStrata native speed benchmark (2 runs, saving run #2)..."
            $spdNative = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                "-m", "bench.speed",
                "--mode", "polystrata",
                "--model", $polyModelId,
                "--out", (Join-Path $b0Dir "speed.json"),
                "--port", "$polyPort",
                "--max-tokens", "256",
                "--prompt-tokens", "2000,8000"
            ) -LogPrefix "B0-speed-native" -LogCallback $logCallback
            if ($spdNative.exit_code -ne 0) { throw "PolyStrata native speed failed (exit $($spdNative.exit_code))" }

            Write-R24Log "[(c2)] Running PolyStrata API speed benchmark..."
            $spdPolyApi = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                "-m", "bench.speed",
                "--mode", "api",
                "--base-url", $polyBaseUrl,
                "--out", (Join-Path $b0Dir "speed_api.json"),
                "--max-tokens", "128",
                "--warmup", "1",
                "--repeats", "2"
            ) -LogPrefix "B0-speed-api" -LogCallback $logCallback
            if ($spdPolyApi.exit_code -ne 0) { throw "PolyStrata API speed failed (exit $($spdPolyApi.exit_code))" }
        } finally {
            Write-R24Log "[(d)] Stopping PolyStrata server..."
            $null = Invoke-StopServerSafe
        }

        # (e)-(g) llama.cpp base API speed
        try {
            Write-R24Log "[(e)] Starting llama.cpp base server (no LoRA)..."
            & (Join-Path $PSScriptRoot "start_llamacpp.ps1")

            Write-R24Log "[(f)] Running llama.cpp API speed benchmark (same settings as PolyStrata)..."
            $spdLlamaApi = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                "-m", "bench.speed",
                "--mode", "api",
                "--base-url", $llamaBaseUrl,
                "--out", (Join-Path $b0lDir "speed_api.json"),
                "--max-tokens", "128",
                "--warmup", "1",
                "--repeats", "2"
            ) -LogPrefix "B0L-speed-api" -LogCallback $logCallback
            if ($spdLlamaApi.exit_code -ne 0) { throw "llama.cpp API speed failed (exit $($spdLlamaApi.exit_code))" }
        } finally {
            Write-R24Log "[(g)] Stopping llama.cpp server..."
            $null = Invoke-StopServerSafe
        }

        Write-R24Log "[(h)] Regenerating results/COMPARE.md..."
        $cmpRes = Invoke-NativeCommand -FilePath $py -ArgumentList @("-m", "bench.compare") -LogPrefix "compare" -LogCallback $logCallback
        if ($cmpRes.exit_code -ne 0) { throw "bench.compare failed (exit $($cmpRes.exit_code))" }

        $summary.overall_status = "done"
    }
} catch {
    $summary.overall_status = "failed"
    $summary.failure_reason = $_.Exception.Message
    Write-R24Log "[ERROR] $($_.Exception.Message)"
    $exitCode = 1
} finally {
    if ($acquiredLock) {
        $null = Invoke-StopServerSafe -IsDryRun:$DryRun
        if (Test-Path -LiteralPath $lockPath) {
            $curOwner = (Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8).Trim()
            if ($curOwner -eq $lockTag) {
                Remove-Item -LiteralPath $lockPath -Force
                $summary.lock_released = $true
                Write-R24Log "[lock] Released .locks/gpu.lock"
            } else {
                Write-R24Log "[WARN] Refusing to remove .locks/gpu.lock because owner changed ('$curOwner')"
            }
        } else {
            $summary.lock_released = $true
        }
    }
    $runEnd = Get-Date
    $summary.finished_at = $runEnd.ToString("o")
    $summary.duration_s = [math]::Round(($runEnd - $runStart).TotalSeconds, 3)
    [System.IO.File]::WriteAllText($summaryPath, ($summary | ConvertTo-Json -Depth 5) + "`n", $utf8NoBom)
    Write-R24Log "Wrote summary -> $OutDir/r24_summary.json (overall_status=$($summary.overall_status), lock_released=$($summary.lock_released))"
    Write-R24Log "=== run_r24_bench.ps1 end (exit=$exitCode) ==="
}

exit $exitCode
