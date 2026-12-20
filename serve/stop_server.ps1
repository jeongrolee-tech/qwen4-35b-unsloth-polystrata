<#
.SYNOPSIS
    Stop only the local inference server tracked in .locks/server.pid and verify GPU release.
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

. (Join-Path $PSScriptRoot "common.ps1")

$repoRoot = Get-RepoRoot
$pidFile = Join-Path $repoRoot ".locks/server.pid"

if (-not (Test-Path -LiteralPath $pidFile)) {
    Write-Host "[stop] No .locks/server.pid found. Nothing to stop."
} else {
    $pidText = (Get-Content -LiteralPath $pidFile -Raw -Encoding UTF8).Trim()
    $targetPid = 0
    if (-not [int]::TryParse($pidText, [ref]$targetPid)) {
        Remove-Item -LiteralPath $pidFile -Force
        throw "Invalid PID in ${pidFile}: '$pidText'"
    }

    $proc = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
    if ($null -ne $proc) {
        Write-Host "[stop] Stopping server process tree for PID $targetPid ($($proc.ProcessName))..."
        # Use taskkill /T /F so child engine process (strata-poly.exe) is also terminated cleanly.
        & taskkill.exe /PID $targetPid /T /F | Out-Null
        Start-Sleep -Seconds 2
        $stillAlive = Get-Process -Id $targetPid -ErrorAction SilentlyContinue
        if ($null -ne $stillAlive) {
            Stop-Process -Id $targetPid -Force -ErrorAction SilentlyContinue
        }
        Write-Host "[stop] Stopped PID $targetPid."
    } else {
        Write-Host "[stop] PID $targetPid is already exited."
    }
    Remove-Item -LiteralPath $pidFile -Force -ErrorAction SilentlyContinue
}

$nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
if ($null -ne $nvidiaSmi) {
    Write-Host "[stop] Checking nvidia-smi compute processes:"
    & nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv
}
Write-Host "[stop] Done. Remember to release .locks/gpu.lock after verifying nvidia-smi is clear."
