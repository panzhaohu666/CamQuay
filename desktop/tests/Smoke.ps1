param(
    [Parameter(Mandatory)][string] $AppDir,
    [Parameter(Mandatory)][string] $OutputDir
)
$ErrorActionPreference = 'Stop'
$app = Join-Path (Resolve-Path -LiteralPath $AppDir) 'CamQuay.exe'
if (-not (Test-Path -LiteralPath $app -PathType Leaf)) { throw "Build CamQuay first: $app" }
if (-not (Test-Path -LiteralPath $OutputDir)) {
    New-Item -ItemType Directory -Path $OutputDir | Out-Null
}
$out = (Resolve-Path -LiteralPath $OutputDir).Path
$status = Join-Path $out 'smoke.txt'
$preview = Join-Path $out 'CamQuay-preview.png'
$inventory = Join-Path $out 'CamQuay-inventory.png'
if (Get-ChildItem -LiteralPath $out -Force | Select-Object -First 1) {
    throw 'Choose a new output directory for this test.'
}
$process = Start-Process -FilePath $app -WorkingDirectory $out -ArgumentList '--smoke-test' -WindowStyle Hidden -PassThru
if (-not $process.WaitForExit(65000)) {
    $process.Kill($true)
    throw 'CamQuay did not exit within 65 seconds.'
}
if (-not (Test-Path -LiteralPath $status)) { throw "Missing smoke result, exit $($process.ExitCode)" }
$result = Get-Content -LiteralPath $status -Raw -Encoding UTF8
if ($process.ExitCode -ne 0 -or -not $result.StartsWith('OK')) { throw $result }
foreach ($image in $preview, $inventory, (Join-Path $out 'CamQuay-frame.jpg')) {
    if ((Get-Item -LiteralPath $image).Length -lt 4096) { throw "Missing or empty preview: $image" }
}
# Exercise the independent controller probe in a fresh directory without a project database.
$probe = New-Item -ItemType Directory -Path (Join-Path $out 'standalone')
$diagnose = Start-Process -FilePath $app -WorkingDirectory $probe.FullName -ArgumentList '--diagnose','--save-report' -WindowStyle Hidden -PassThru
if (!$diagnose.WaitForExit(55000)) {
    $diagnose.Kill($true)
    throw 'Standalone diagnostics timed out.'
}
$report = Get-Content -LiteralPath (Join-Path $probe.FullName 'CamQuay-diagnostics.txt') -Raw -Encoding UTF8
if ($diagnose.ExitCode -ne 0 -or [regex]::Matches($report, '\[通过\]').Count -ne 5 -or
    $report -notmatch '空白控制器创建成功' -or $report -match '192\.0\.2\.|云岭|DEMO-|[a-z]:\\') {
    throw 'Standalone diagnostics failed or returned unexpected data.'
}
Write-Output "$result ($preview) and standalone diagnostics"
