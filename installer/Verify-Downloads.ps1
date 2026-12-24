#Requires -Version 7.0
$ErrorActionPreference = 'Stop'
if ($env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:GITHUB_REF -cne 'refs/heads/verify/v1.0.0-installer' -or
    $env:GITHUB_REPOSITORY -cne 'panzhaohu666/CamQuay' -or $env:RUNNER_OS -cne 'Windows' -or
    $env:GITHUB_ACTIONS -cne 'true') { throw 'Wrong runner' }
$folder = (New-Item -ItemType Directory -Path (Join-Path $env:RUNNER_TEMP "CamQuay-$([guid]::NewGuid())")).FullName
Write-Output ([Environment]::OSVersion.VersionString)
Write-Output ([System.Runtime.InteropServices.RuntimeInformation]::OSDescription)
Write-Output "Windows image $env:ImageOS $env:ImageVersion"
function Get-CamQuayArtifact([string]$Tag, [string]$Suffix, [string]$Digest) {
    $name = "CamQuay-$Tag-$Suffix"
    $file = Join-Path $folder $name
    $url = "https://github.com/panzhaohu666/CamQuay/releases/download/$Tag/$name"
    Invoke-WebRequest -Uri $url -OutFile $file -MaximumRetryCount 2 -RetryIntervalSec 3
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $Digest) { throw "Wrong digest for $name" }
    Write-Host "PASS $name SHA-256 $Digest"
    return $file
}
$zip = Get-CamQuayArtifact v1.0.0 win-x64.zip '570ddac1d88e54a0a141a6e0ccd4eb9d5fa5a95fbe79f11fedeeb651a70d7547'
$setup = Get-CamQuayArtifact v1.0.0 setup-x64.exe 'cc154b04914f9ffabd315dde8f6416f1d7ce2563e87e9ae3d2d461260b8d937d'
$old = Get-CamQuayArtifact v0.9.0 setup-x64.exe 'd082b6c66ab7be98ed6bc15d12368d477f41bc72690e1912f72c4e229b12a8fb'
$portable = Join-Path $folder 'portable'
Expand-Archive -LiteralPath $zip -DestinationPath $portable
$work = (New-Item -ItemType Directory -Path (Join-Path $folder 'test')).FullName
& "$PSScriptRoot\Verify-Install.ps1" -Setup $setup -PreviousSetup $old -Portable $portable -WorkDir $work
