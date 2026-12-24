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
if ((Test-Path -LiteralPath $status) -or (Test-Path -LiteralPath $preview) -or (Test-Path -LiteralPath $inventory)) {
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
foreach ($image in $preview, $inventory) {
    if ((Get-Item -LiteralPath $image).Length -lt 4096) { throw "Missing or empty preview: $image" }
}
Write-Output "$result ($preview)"
