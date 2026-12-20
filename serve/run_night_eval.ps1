<#
.SYNOPSIS
    Unattended overnight evaluation runner (B0L -> F2L -> COMPARE) for llama.cpp.
.DESCRIPTION
    Follows docs/handoff/night-run.md and docs/INTERFACE.md (I4, I5, I6).
    - Records available RAM at start.
    - Exits immediately without waiting if .locks/gpu.lock is already held.
    - B0L: skips if results/B0L-llamacpp-base/ already has 385 rows matching eval.jsonl sha256;
      otherwise starts llama-server, runs bench.eval, and stops server.
    - F2L: finds the newest completed run (with manifest.json) under artifacts/runs/,
      verifies it with bench/manifest.py, and if valid runs F2L with --lora and stops server.
    - Regenerates results/COMPARE.md via bench.compare.
    - Always stops any running server and releases our GPU lock in finally.
    - Writes outputs/night/eval.log and outputs/night/eval_summary.json.
#>
param(
    [switch]$DryRun,
    [ValidateSet("", "b0l", "f2l", "compare")]
    [string]$SimulateFailureStep = "",
    [string]$OutDir = "outputs/night"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

if (-not $DryRun -and -not [string]::IsNullOrWhiteSpace($SimulateFailureStep)) {
    throw "-SimulateFailureStep is only allowed with -DryRun."
}

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$outFull = if ([System.IO.Path]::IsPathRooted($OutDir)) { $OutDir } else { Join-Path $repoRoot $OutDir }
New-Item -ItemType Directory -Force -Path $outFull | Out-Null

$logPath = Join-Path $outFull "eval.log"
$summaryPath = Join-Path $outFull "eval_summary.json"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

# Initialize fresh log for this run
[System.IO.File]::WriteAllText($logPath, "", $utf8NoBom)

function Write-NightLog {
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
        # Fallback for environments where WMI/CIM is restricted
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
        } catch {
            # fall through
        }
        return [ordered]@{ avail_gib = $null; total_gib = $null }
    }
}

function Get-FileSha256Hex {
    param([string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-EvalComplete {
    param(
        [string]$ResultDir,
        [string]$ExpectedSha256,
        [int]$ExpectedRows = 385
    )
    $metricsFile = Join-Path $ResultDir "metrics.json"
    $predFile = Join-Path $ResultDir "predictions.jsonl"
    if (-not (Test-Path -LiteralPath $metricsFile) -or -not (Test-Path -LiteralPath $predFile)) {
        return $false
    }
    try {
        $metrics = Get-Content -LiteralPath $metricsFile -Raw -Encoding UTF8 | ConvertFrom-Json
        if ([int]$metrics.n -ne $ExpectedRows) {
            return $false
        }
        if ([string]$metrics.eval_sha256 -ne $ExpectedSha256) {
            return $false
        }
        $lineCount = @(Get-Content -LiteralPath $predFile -Encoding UTF8 | Where-Object { -not [string]::IsNullOrWhiteSpace($_) }).Count
        return ($lineCount -eq $ExpectedRows)
    } catch {
        return $false
    }
}

function Find-LatestCompletedRunDir {
    param([string]$RepoRoot)
    $runsRoot = Join-Path $RepoRoot "artifacts/runs"
    if (-not (Test-Path -LiteralPath $runsRoot)) {
        return $null
    }
    $candidates = @(Get-ChildItem -LiteralPath $runsRoot -Directory -ErrorAction SilentlyContinue |
        Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName "manifest.json") } |
        Sort-Object -Property @{ Expression = { (Get-Item -LiteralPath (Join-Path $_.FullName "manifest.json")).LastWriteTimeUtc }; Descending = $true }, @{ Expression = { $_.Name }; Descending = $true })
    if ($candidates.Count -eq 0) {
        return $null
    }
    return $candidates[0]
}

function Invoke-StopServerSafe {
    param([switch]$IsDryRun)
    if ($IsDryRun) {
        Write-NightLog "[DryRun] Would invoke serve/stop_server.ps1 to stop llama-server and verify nvidia-smi."
        return $true
    }
    try {
        $out = & (Join-Path $PSScriptRoot "stop_server.ps1") 2>&1
        foreach ($l in @($out)) {
            Write-NightLog "  [stop_server] $l"
        }
        return $true
    } catch {
        Write-NightLog "[WARN] stop_server.ps1 failed: $($_.Exception.Message)"
        return $false
    }
}

$runStart = Get-Date
$py = Resolve-BenchPython -RepoRoot $repoRoot
$serveCfg = Read-ServeConfig
$port = [int]$serveCfg.llamacpp.port
$bindHost = [string]$serveCfg.llamacpp.host
Assert-LoopbackHost -BindHost $bindHost
$baseUrl = "http://${bindHost}:${port}/v1"

$evalPath = Join-Path $repoRoot "data/processed/eval.jsonl"
$labelsPath = Join-Path $repoRoot "data/processed/labels.json"
$localEnvPath = Join-Path $repoRoot "configs/local.env"

$ramInfo = Get-HostRamInfo -PythonExe $py

$summary = [ordered]@{
    started_at                 = $runStart.ToString("o")
    finished_at                = $null
    duration_s                 = $null
    dry_run                    = [bool]$DryRun
    simulate_failure_step      = if ([string]::IsNullOrWhiteSpace($SimulateFailureStep)) { $null } else { $SimulateFailureStep }
    avail_ram_gib              = $ramInfo.avail_gib
    total_ram_gib              = $ramInfo.total_gib
    lock_acquired              = $false
    lock_released              = $false
    server_stopped_in_finally  = $false
    overall_status             = "running"
    failure_reason             = $null
    steps                      = [ordered]@{
        lock    = [ordered]@{ status = "pending"; duration_s = 0.0; detail = $null; failure_reason = $null }
        b0l     = [ordered]@{ status = "pending"; duration_s = 0.0; detail = $null; failure_reason = $null }
        f2l     = [ordered]@{ status = "pending"; duration_s = 0.0; detail = $null; failure_reason = $null }
        compare = [ordered]@{ status = "pending"; duration_s = 0.0; detail = $null; failure_reason = $null }
    }
}

Write-NightLog "=== run_night_eval.ps1 start (DryRun=$($DryRun.IsPresent), SimulateFailureStep='$SimulateFailureStep') ==="
Write-NightLog "Host RAM at start: avail=$($ramInfo.avail_gib) GiB / total=$($ramInfo.total_gib) GiB"

$logCallback = { param([string]$msg) Write-NightLog $msg }

$locksDir = Join-Path $repoRoot ".locks"
New-Item -ItemType Directory -Force -Path $locksDir | Out-Null
$lockPath = Join-Path $locksDir "gpu.lock"
$lockTag = if ($DryRun) { "antigravity night-dryrun $($runStart.ToString('o'))" } else { "antigravity night $($runStart.ToString('o'))" }
$acquiredLock = $false
$exitCode = 0

try {
    # Step 1: Acquire GPU lock (fail fast if already held)
    $t0 = Get-Date
    if (Test-Path -LiteralPath $lockPath) {
        $existingOwner = (Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8).Trim()
        $msg = "GPU lock already held ($lockPath): '$existingOwner'. Exiting without waiting."
        $summary.steps.lock.status = "failed"
        $summary.steps.lock.failure_reason = $msg
        $summary.steps.lock.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        throw $msg
    }
    try {
        New-Item -ItemType File -Path $lockPath -Value $lockTag -ErrorAction Stop | Out-Null
        $acquiredLock = $true
        $summary.lock_acquired = $true
        $summary.steps.lock.status = "done"
        $summary.steps.lock.detail = $lockTag
        $summary.steps.lock.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        Write-NightLog "[lock] Acquired .locks/gpu.lock ('$lockTag')"
    } catch {
        $msg = "Failed to acquire GPU lock ($lockPath): $($_.Exception.Message)"
        $summary.steps.lock.status = "failed"
        $summary.steps.lock.failure_reason = $msg
        $summary.steps.lock.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        throw $msg
    }

    if (-not (Test-Path -LiteralPath $evalPath)) {
        throw "Eval dataset not found: $evalPath"
    }
    $evalSha = Get-FileSha256Hex -Path $evalPath
    Write-NightLog "Eval dataset sha256: $evalSha"

    # Step 2: B0L (base on llama.cpp)
    $t0 = Get-Date
    $b0lDir = Join-Path $repoRoot "results/B0L-llamacpp-base"
    if ($SimulateFailureStep -eq "b0l") {
        $msg = "Simulated failure in step b0l (DryRun)."
        $summary.steps.b0l.status = "failed"
        $summary.steps.b0l.failure_reason = $msg
        $summary.steps.b0l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        throw $msg
    }
    if (Test-EvalComplete -ResultDir $b0lDir -ExpectedSha256 $evalSha -ExpectedRows 385) {
        $summary.steps.b0l.status = "skipped"
        $summary.steps.b0l.detail = "results/B0L-llamacpp-base already has n=385 with matching eval_sha256"
        $summary.steps.b0l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        Write-NightLog "[B0L] SKIP: $($summary.steps.b0l.detail)"
    } else {
        Write-NightLog "[B0L] Running 385-row evaluation -> results/B0L-llamacpp-base"
        if ($DryRun) {
            Write-NightLog "[DryRun] Would run: .\serve\start_llamacpp.ps1"
            Write-NightLog "[DryRun] Would run: .venv-bench/Scripts/python.exe -m bench.eval --base-url $baseUrl --eval data/processed/eval.jsonl --labels data/processed/labels.json --out results/B0L-llamacpp-base --case B0L --engine llamacpp --model base"
            Write-NightLog "[DryRun] Would run: .\serve\stop_server.ps1"
            $summary.steps.b0l.status = "dry_run"
            $summary.steps.b0l.detail = "would run start_llamacpp.ps1 -> bench.eval (B0L) -> stop_server.ps1"
            $summary.steps.b0l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        } else {
            try {
                & (Join-Path $PSScriptRoot "start_llamacpp.ps1")
                $evalRes = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                    "-m", "bench.eval",
                    "--base-url", $baseUrl,
                    "--eval", $evalPath,
                    "--labels", $labelsPath,
                    "--out", $b0lDir,
                    "--case", "B0L",
                    "--engine", "llamacpp",
                    "--model", "base"
                ) -LogPrefix "B0L" -LogCallback $logCallback
                if ($evalRes.exit_code -ne 0) {
                    throw "bench.eval (B0L) failed with exit code $($evalRes.exit_code)"
                }
                if (-not (Test-EvalComplete -ResultDir $b0lDir -ExpectedSha256 $evalSha -ExpectedRows 385)) {
                    throw "B0L verification failed after eval (expected n=385 and matching eval_sha256)"
                }
                $summary.steps.b0l.status = "done"
                $summary.steps.b0l.detail = "completed n=385 in results/B0L-llamacpp-base"
            } catch {
                $summary.steps.b0l.status = "failed"
                $summary.steps.b0l.failure_reason = $_.Exception.Message
                Write-NightLog "[B0L] FAILED: $($_.Exception.Message)"
                # Continue to F2L / compare after stopping server, or record failure
            } finally {
                $null = Invoke-StopServerSafe
                $summary.steps.b0l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
            }
        }
    }

    # Step 3: F2L (latest verified manifest under artifacts/runs/)
    $t0 = Get-Date
    if ($SimulateFailureStep -eq "f2l") {
        $msg = "Simulated failure in step f2l (DryRun)."
        $summary.steps.f2l.status = "failed"
        $summary.steps.f2l.failure_reason = $msg
        $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        throw $msg
    }
    $latestRun = Find-LatestCompletedRunDir -RepoRoot $repoRoot
    if ($null -eq $latestRun) {
        $summary.steps.f2l.status = "skipped"
        $summary.steps.f2l.detail = "no completed run with manifest.json under artifacts/runs"
        $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        Write-NightLog "[F2L] SKIP: $($summary.steps.f2l.detail)"
    } else {
        $runDirPath = $latestRun.FullName
        $runName = $latestRun.Name
        Write-NightLog "[F2L] Found latest run with manifest.json: artifacts/runs/$runName"
        $manifestRes = Invoke-NativeCommand -FilePath $py -ArgumentList @(
            (Join-Path $repoRoot "bench/manifest.py"),
            "--run-dir", $runDirPath,
            "--local-env", $localEnvPath,
            "--eval", $evalPath,
            "--json"
        ) -LogPrefix "manifest" -LogCallback $logCallback
        if ($manifestRes.exit_code -ne 0) {
            $errText = if (-not [string]::IsNullOrWhiteSpace($manifestRes.stderr)) { $manifestRes.stderr.Trim() } else { $manifestRes.stdout.Trim() }
            $summary.steps.f2l.status = "skipped"
            $summary.steps.f2l.failure_reason = "manifest verification failed for artifacts/runs/${runName} (exit=$($manifestRes.exit_code)): $errText"
            $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
            Write-NightLog "[F2L] SKIP (manifest invalid, exit=$($manifestRes.exit_code)): $errText"
        } else {
            $verified = $manifestRes.stdout | ConvertFrom-Json
            $runId = [string]$verified.run_id
            $f2lDir = Join-Path $repoRoot "results/F2L-llamacpp-$runId"
            if (Test-EvalComplete -ResultDir $f2lDir -ExpectedSha256 $evalSha -ExpectedRows 385) {
                $summary.steps.f2l.status = "skipped"
                $summary.steps.f2l.detail = "results/F2L-llamacpp-$runId already has n=385 with matching eval_sha256"
                $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
                Write-NightLog "[F2L] SKIP: $($summary.steps.f2l.detail)"
            } elseif ($DryRun) {
                Write-NightLog "[DryRun] Manifest verified for run_id=$runId"
                Write-NightLog "[DryRun] Would run: .\serve\start_llamacpp.ps1 -RunDir artifacts/runs/$runName"
                Write-NightLog "[DryRun] Would run: .venv-bench/Scripts/python.exe -m bench.eval --base-url $baseUrl --eval data/processed/eval.jsonl --labels data/processed/labels.json --out results/F2L-llamacpp-$runId --case F2L --engine llamacpp --model $runId"
                Write-NightLog "[DryRun] Would run: .\serve\stop_server.ps1"
                $summary.steps.f2l.status = "dry_run"
                $summary.steps.f2l.detail = "verified run_id=$runId; would run start_llamacpp.ps1 -RunDir -> bench.eval (F2L) -> stop_server.ps1"
                $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
            } else {
                Write-NightLog "[F2L] Manifest verified for run_id=$runId. Starting llama-server with --lora..."
                try {
                    & (Join-Path $PSScriptRoot "start_llamacpp.ps1") -RunDir $runDirPath
                    $evalRes = Invoke-NativeCommand -FilePath $py -ArgumentList @(
                        "-m", "bench.eval",
                        "--base-url", $baseUrl,
                        "--eval", $evalPath,
                        "--labels", $labelsPath,
                        "--out", $f2lDir,
                        "--case", "F2L",
                        "--engine", "llamacpp",
                        "--model", $runId
                    ) -LogPrefix "F2L" -LogCallback $logCallback
                    if ($evalRes.exit_code -ne 0) {
                        throw "bench.eval (F2L) failed with exit code $($evalRes.exit_code)"
                    }
                    if (-not (Test-EvalComplete -ResultDir $f2lDir -ExpectedSha256 $evalSha -ExpectedRows 385)) {
                        throw "F2L verification failed after eval (expected n=385 and matching eval_sha256)"
                    }
                    $summary.steps.f2l.status = "done"
                    $summary.steps.f2l.detail = "completed n=385 in results/F2L-llamacpp-$runId"
                } catch {
                    $summary.steps.f2l.status = "failed"
                    $summary.steps.f2l.failure_reason = $_.Exception.Message
                    Write-NightLog "[F2L] FAILED: $($_.Exception.Message)"
                } finally {
                    $null = Invoke-StopServerSafe
                    $summary.steps.f2l.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
                }
            }
        }
    }

    # Step 4: Regenerate results/COMPARE.md
    $t0 = Get-Date
    if ($SimulateFailureStep -eq "compare") {
        $msg = "Simulated failure in step compare (DryRun)."
        $summary.steps.compare.status = "failed"
        $summary.steps.compare.failure_reason = $msg
        $summary.steps.compare.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
        throw $msg
    }
    if ($DryRun) {
        Write-NightLog "[DryRun] Would run: .venv-bench/Scripts/python.exe -m bench.compare"
        $summary.steps.compare.status = "dry_run"
        $summary.steps.compare.detail = "would regenerate results/COMPARE.md"
        $summary.steps.compare.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
    } else {
        $cmpRes = Invoke-NativeCommand -FilePath $py -ArgumentList @("-m", "bench.compare") -LogPrefix "compare" -LogCallback $logCallback
        if ($cmpRes.exit_code -ne 0) {
            throw "bench.compare failed with exit code $($cmpRes.exit_code)"
        }
        $summary.steps.compare.status = "done"
        $summary.steps.compare.detail = "regenerated results/COMPARE.md"
        $summary.steps.compare.duration_s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 3)
    }

    $anyFailed = ($summary.steps.b0l.status -eq "failed") -or ($summary.steps.f2l.status -eq "failed")
    if ($anyFailed) {
        $summary.overall_status = "failed"
        $reasons = @()
        if ($summary.steps.b0l.failure_reason) { $reasons += "b0l: $($summary.steps.b0l.failure_reason)" }
        if ($summary.steps.f2l.failure_reason) { $reasons += "f2l: $($summary.steps.f2l.failure_reason)" }
        $summary.failure_reason = ($reasons -join "; ")
        $exitCode = 1
    } else {
        $summary.overall_status = if ($DryRun) { "dry_run_ok" } else { "done" }
    }
} catch {
    $summary.overall_status = "failed"
    $summary.failure_reason = $_.Exception.Message
    Write-NightLog "[ERROR] $($_.Exception.Message)"
    $exitCode = 1
} finally {
    # Always stop any lingering server and release ONLY our own GPU lock
    if ($acquiredLock) {
        $summary.server_stopped_in_finally = Invoke-StopServerSafe -IsDryRun:$DryRun
        if (Test-Path -LiteralPath $lockPath) {
            $curOwner = (Get-Content -LiteralPath $lockPath -Raw -Encoding UTF8).Trim()
            if ($curOwner -eq $lockTag) {
                Remove-Item -LiteralPath $lockPath -Force
                $summary.lock_released = $true
                Write-NightLog "[lock] Released .locks/gpu.lock"
            } else {
                Write-NightLog "[WARN] Refusing to remove $lockPath because content changed ('$curOwner')"
            }
        } else {
            $summary.lock_released = $true
        }
    }

    $runEnd = Get-Date
    $summary.finished_at = $runEnd.ToString("o")
    $summary.duration_s = [math]::Round(($runEnd - $runStart).TotalSeconds, 3)
    $summaryJson = $summary | ConvertTo-Json -Depth 6
    [System.IO.File]::WriteAllText($summaryPath, $summaryJson + "`n", $utf8NoBom)
    Write-NightLog "Wrote summary -> $OutDir/eval_summary.json (overall_status=$($summary.overall_status), lock_released=$($summary.lock_released))"
    Write-NightLog "=== run_night_eval.ps1 end (exit=$exitCode) ==="
}

exit $exitCode
