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
if ((Test-Path -LiteralPath $status) -or (Test-Path -LiteralPath $preview)) {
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
if ((Get-Item -LiteralPath $preview).Length -lt 4096) { throw 'Missing or empty preview.' }
Write-Output "$result ($preview)"
