[CmdletBinding()]
param([switch]$DryRun, [switch]$SimulateFailure)

$code = 1
Push-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
try {
    $nightArgs = @()
    if ($DryRun) { $nightArgs += '--dry-run' }
    if ($SimulateFailure) { $nightArgs += '--simulate-failure' }
    & .\.venv-train\Scripts\python.exe -X utf8 -B -u train/night.py @nightArgs
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $code
