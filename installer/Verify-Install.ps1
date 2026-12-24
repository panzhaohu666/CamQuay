#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Setup,
    [Parameter(Mandatory)][string] $PreviousSetup,
    [Parameter(Mandatory)][string] $Portable,
    [Parameter(Mandatory)][string] $WorkDir
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (!$IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or
    $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows' -or
    $env:GITHUB_REPOSITORY -cne 'panzhaohu666/CamQuay' -or
    $env:GITHUB_REF -cne 'refs/heads/verify/v1.0.0-installer') {
    throw 'This install test runs only on its dedicated GitHub-hosted Windows branch.'
}

# 一次性托管环境。遇到现有用户文件或注册项立即退出，绝不清理既有内容。
$Setup = (Get-Item -LiteralPath $Setup).FullName
$Portable = (Get-Item -LiteralPath $Portable).FullName
$WorkDir = (Get-Item -LiteralPath $WorkDir).FullName
$local = [Environment]::GetFolderPath('LocalApplicationData')
$programs = [Environment]::GetFolderPath('Programs')
if (!$local -or !$programs -or $local -ne $env:LOCALAPPDATA) { throw 'Missing profile folders' }
$app = Join-Path $local 'Programs\CamQuay-v1.0.0'
$menuName = 'CamQuay 镜港 v1.0.0'
$menu = Join-Path $programs $menuName
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CamQuay-v1.0.0-x64_is1'
$profileDir = Join-Path $local 'CamQuay'
$db = Join-Path $profileDir 'data.sqlite3'
$exe = Join-Path $app 'CamQuay.exe'
$uninstaller = Join-Path $app 'unins000.exe'
$engine = Join-Path $Portable 'engine\CamQuayCore.exe'
$oldApp = Join-Path $local 'Programs\CamQuay-v0.9.0'
$oldMenu = Join-Path $programs 'CamQuay 镜港 v0.9.0'
$oldKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\CamQuay-v0.9.0-x64_is1'
$oldExe = Join-Path $oldApp 'CamQuay.exe'
$oldUninstall = Join-Path $oldApp 'unins000.exe'
$oldSetupDigest = 'd082b6c66ab7be98ed6bc15d12368d477f41bc72690e1912f72c4e229b12a8fb'
$setupDigest = 'cc154b04914f9ffabd315dde8f6416f1d7ce2563e87e9ae3d2d461260b8d937d'
$coreDigest = '335a29dc08f46c76c588611f7a88e7b09fbee5c15f2a0ad0034ec33a93772fe8'
foreach ($entry in $app, $menu, $key, $profileDir, $oldApp, $oldMenu, $oldKey) {
    if (Test-Path -LiteralPath $entry) { throw "Not a clean runner: $entry" }
}
if (!(Test-Path -LiteralPath $WorkDir -PathType Container) -or
    (Get-ChildItem -LiteralPath $WorkDir -Force | Select-Object -First 1)) { throw 'Need an empty working folder' }
function Get-CamQuayDigest([string]$File) {
    return (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash
}
if ((Get-CamQuayDigest $Setup) -ne $setupDigest -or (Get-CamQuayDigest $engine) -ne $coreDigest) {
    throw 'Expected the published CamQuay v1.0.0 installer and engine'
}
$files = @(Get-ChildItem -LiteralPath $Portable -File -Recurse -Force)
if ($files.Count -ne 100) { throw "Unexpected portable file count $($files.Count)" }
Write-Output 'PASS clean profile, fixed release hashes and 100 portable files'

function Invoke-CamQuayProcess([string]$File, [string[]]$Options, [string]$Folder, [int]$Seconds) {
    $process = Start-Process -FilePath $File -ArgumentList $Options -WorkingDirectory $Folder -WindowStyle Hidden -PassThru
    try {
        if (!$process.WaitForExit(1000 * $Seconds)) {
            $process.Kill($true)
            throw "Timeout after $Seconds seconds: $File"
        }
        return $process.ExitCode
    } finally { $process.Dispose() }
}

function Invoke-CamQuayFixture([switch]$Create) {
    # Only a local save or read. The engine does not receive discovery or check commands.
    $request = '{"id":1,"action":"state","payload":{}}'
    if ($Create) {
        $request = '{"id":1,"action":"save","payload":{"rows":[{"name":"CI sample","group":"Fixtures","ip":"192.0.2.9","serial":"DEMO-10"}]}}'
    }
    $start = [Diagnostics.ProcessStartInfo]::new($engine)
    $start.WorkingDirectory = Split-Path -Parent $engine
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.StandardInputEncoding = [Text.UTF8Encoding]::new($false)
    $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    $start.ArgumentList.Add('--db')
    $start.ArgumentList.Add($db)
    $process = [Diagnostics.Process]::Start($start)
    try {
        $result = $process.StandardOutput.ReadToEndAsync()
        $process.StandardInput.WriteLine($request)
        $process.StandardInput.Close()
        if (!$process.WaitForExit(30000)) { $process.Kill($true); throw 'Engine timeout' }
        if ($process.ExitCode -ne 0) { throw "Engine exit $($process.ExitCode)" }
        $line = $result.GetAwaiter().GetResult().Trim()
        $reply = ConvertFrom-Json -InputObject $line
        if (!$reply.ok -or $reply.data.demo -or $reply.data.devices.Count -ne 1 -or
            $reply.data.devices[0].serial -cne 'DEMO-10') { throw 'Unexpected synthetic inventory' }
        return $line
    } finally { $process.Dispose() }
}

$badLinks = [System.Collections.Generic.HashSet[string]]::new()
function Assert-CamQuayFiles {
    foreach ($file in $files) {
        $name = [IO.Path]::GetRelativePath($Portable, $file.FullName)
        $installed = Join-Path $app $name
        if ((Get-CamQuayDigest $installed) -ne (Get-CamQuayDigest $file.FullName)) {
            throw "Installed content differs: $name"
        }
    }
    $registration = Get-ItemProperty -LiteralPath $key
    if ($registration.DisplayVersion -ne '1.0.0' -or $registration.DisplayName -ne $menuName -or
        $registration.UninstallString.Trim('"') -ne $uninstaller -or
        !(Test-Path -LiteralPath $uninstaller -PathType Leaf)) { throw 'Unexpected uninstall registration' }
    $shell = New-Object -ComObject WScript.Shell
    $entries = @{ '' = ''; ' · 演示' = '--demo'; ' · 诊断' = '--diagnose' }
    if (@(Get-ChildItem -LiteralPath $menu -Filter '*.lnk' -File).Count -ne 3) { throw 'Expected three shortcuts' }
    foreach ($suffix in $entries.Keys) {
        $linkPath = Join-Path $menu "$menuName$suffix.lnk"
        if (!(Test-Path -LiteralPath $linkPath -PathType Leaf)) { throw "Missing shortcut: $suffix" }
        # Compare the exact same .lnk bytes with an ASCII-only file name. WSH may
        # return an empty shortcut object for a path outside the active code page.
        $copy = Join-Path $WorkDir ("check-" + [guid]::NewGuid().ToString('N') + '.lnk')
        Copy-Item -LiteralPath $linkPath -Destination $copy
        if ((Get-CamQuayDigest $linkPath) -ne (Get-CamQuayDigest $copy)) { throw 'Shortcut copy differs' }
        $original = $shell.CreateShortcut($linkPath)
        $link = $shell.CreateShortcut($copy)
        Write-Host "Original WSH target=[$($original.TargetPath)] args=[$($original.Arguments)]"
        $dest = [Environment]::ExpandEnvironmentVariables($link.TargetPath)
        $cwd = [Environment]::ExpandEnvironmentVariables($link.WorkingDirectory).TrimEnd('\')
        Write-Host "Shortcut [$suffix] target=[$($link.TargetPath)] args=[$($link.Arguments)] cwd=[$($link.WorkingDirectory)]"
        if ($dest -ne $exe -or $link.Arguments -cne $entries[$suffix] -or $cwd -ne $app) {
            [void]$badLinks.Add($linkPath)
            Write-Warning "Incorrect shortcut [$suffix]. Expected [$exe] args=[$($entries[$suffix])] cwd=[$app]"
        }
    }
    if ((Get-CamQuayDigest $db) -ne $baseline) { throw 'Synthetic inventory changed' }
}

$snapshot = Invoke-CamQuayFixture -Create
$baseline = Get-CamQuayDigest $db
Write-Output "PASS saved isolated synthetic inventory SHA-256 $baseline"
$switches = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/SP-')
$code = Invoke-CamQuayProcess $Setup ($switches + ('/LOG="{0}\install.log"' -f $WorkDir)) $WorkDir 90
if ($code -ne 0) { throw "Setup failed: $code" }
Assert-CamQuayFiles
$uninstallDigest = Get-CamQuayDigest $uninstaller
Write-Output 'PASS installed, all 100 payload hashes, HKCU registration, three shortcuts present, original inventory'

dotnet run --project .\desktop\tests\BridgeTests.csproj -- $app
if ($LASTEXITCODE -ne 0) { throw 'Installed engine or video transport tests failed' }

$probe = (New-Item -ItemType Directory -Path (Join-Path $WorkDir 'diagnostics')).FullName
$code = Invoke-CamQuayProcess $exe @('--diagnose', '--save-report') $probe 65
$report = Get-Content -LiteralPath (Join-Path $probe 'CamQuay-diagnostics.txt') -Encoding utf8 -Raw
if ($code -ne 0 -or [regex]::Matches($report, '\[通过\]').Count -ne 5 -or
    $report -notmatch '空白控制器创建成功' -or $report -notmatch 'v1\.0\.0' -or
    $report -match '192\.0\.2\.|云岭|DEMO-|[a-z]:\\') { throw "Installed diagnostics failed: $code" }
Write-Output 'PASS installed standalone diagnostics, five successful checks'
$smoke = (New-Item -ItemType Directory -Path (Join-Path $WorkDir 'smoke')).FullName
$code = Invoke-CamQuayProcess $exe @('--smoke-test') $smoke 95
$status = Get-Content -LiteralPath (Join-Path $smoke 'smoke.txt') -Encoding utf8 -Raw
if ($code -ne 0 -or !$status.StartsWith('OK:') -or !$status.Contains('theme switching') -or
    !$status.Contains('five diagnostics')) { throw "Installed WebView2 smoke failed: $code $status" }
Write-Output "PASS installed WebView2 $status"

# Launch the actual Chinese-named links. Only the runner's synthetic profile exists.
if ($badLinks.Count -eq 0) {
    foreach ($mode in ' · 诊断', ' · 演示', '') {
        $lnk = Join-Path $menu "$menuName$mode.lnk"
        $start = [Diagnostics.ProcessStartInfo]::new($lnk)
        $start.UseShellExecute = $true
        $existing = @(Get-Process -Name CamQuay -ErrorAction SilentlyContinue)
        if ($existing.Count) { throw "CamQuay still running before launch [$mode]" }
        $launched = [Diagnostics.Process]::Start($start)
        if (!$launched) { throw "No process handle returned for [$mode]" }
        Write-Host "Shell returned PID $($launched.Id)"
        $diagnose = $mode -eq ' · 诊断'
        $expectedTitle = if ($diagnose) { 'CamQuay 镜港 · 运行自检' } else { 'CamQuay 镜港 · 安防交付助手' }
        $process = $null
        for ($n=0; $n -lt 60; $n++) {
            $apps = @(Get-Process -Name CamQuay -ErrorAction SilentlyContinue)
            if ($apps.Count -gt 1) { throw "Unexpected number of app instances" }
            if ($apps.Count -eq 1 -and $apps[0].MainWindowTitle -eq $expectedTitle) {
                $process = $apps[0]
                break
            }
            Start-Sleep -Milliseconds 500
        }
        if (!$process) { throw "Missing main window [$mode]" }
        $hostProcess = Get-CimInstance Win32_Process -Filter "ProcessId=$($process.Id) AND Name='CamQuay.exe'"
        Write-Host "Window ready: [$($process.MainWindowTitle)] PID $($process.Id) File [$($hostProcess.ExecutablePath)]"
        if ($hostProcess.ExecutablePath -ne $exe -or $process.Id -ne $launched.Id) { throw "Unexpected executable [$mode]" }
        if ($diagnose) {
            Start-Sleep -Seconds 20
        } else {
            $child = $null
            for ($n=0; $n -lt 25; $n++) {
                $child = Get-CimInstance Win32_Process -Filter "ParentProcessId=$($process.Id) AND Name='CamQuayCore.exe'"
                if ($child) { break }
                Start-Sleep -Seconds 1
            }
            if (!$child -or $child.ExecutablePath -ne (Join-Path $app 'engine\CamQuayCore.exe') -or
                (($child.CommandLine -match '--demo') -ne ($mode -eq ' · 演示'))) { throw "Incorrect engine mode [$mode]" }
            Start-Sleep -Seconds 3
        }
        # Only the original Start handle reliably retains an exit code after teardown.
        $launched.Refresh()
        if (!$launched.CloseMainWindow()) { throw "Close request failed [$mode]" }
        if (!$launched.WaitForExit(25000)) { throw "Exit timeout [$mode]" }
        $statusCode = $launched.ExitCode
        Write-Host "Exit code for [$mode] = [$statusCode]"
        if ($null -eq $statusCode -or $statusCode -ne 0) { throw "Unexpected exit status [$mode]" }
        $launched.Dispose()
        Write-Output "PASS original Start menu shortcut [$mode] launched expected window and exited normally"
        $process.Dispose()
    }
}

# Inno Setup code 7 indicates a PrepareToInstall rejection without requesting a reboot.
if ((Get-CamQuayDigest $Setup) -ne $setupDigest) { throw 'Changed installer' }
$code = Invoke-CamQuayProcess $Setup ($switches + ('/LOG="{0}\repeat.log"' -f $WorkDir)) $WorkDir 90
if ($code -ne 7) { throw "Expected repeat installation to be refused with code 7, got $code" }
Assert-CamQuayFiles
if ((Get-CamQuayDigest $uninstaller) -ne $uninstallDigest) { throw 'Uninstaller replaced' }
Write-Output 'PASS repeat installation rejected (7), existing files, links, registration and inventory intact'

if ((Get-CamQuayDigest $PreviousSetup) -ne $oldSetupDigest) { throw 'Unexpected prior installer' }
$code = Invoke-CamQuayProcess $PreviousSetup ($switches + ('/LOG="{0}\install-old.log"' -f $WorkDir)) $WorkDir 90
if ($code -ne 0) { throw "Side-by-side install failed: $code" }
Assert-CamQuayFiles
function Assert-CamQuayPrevious {
    if ((Get-Item -LiteralPath $oldExe).VersionInfo.FileVersionRaw -ne [version]'0.9.0.0' -or
        (Get-ItemProperty -LiteralPath $oldKey).DisplayVersion -ne '0.9.0' -or
        @(Get-ChildItem -LiteralPath $oldMenu -Filter '*.lnk' -File).Count -ne 3) { throw 'Previous version missing' }
}
Assert-CamQuayPrevious
$priorDigest = Get-CamQuayDigest $oldUninstall
Write-Output 'PASS side-by-side install of 0.9.0 and 1.0.0'

# Never invoke a command line from the registry. Only use the exact generated uninstaller.
$uninstallOptions = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', ('/LOG="{0}\uninstall.log"' -f $WorkDir))
$code = Invoke-CamQuayProcess $uninstaller $uninstallOptions $WorkDir 90
if ($code -ne 0) { throw "Uninstall failed: $code" }
foreach ($entry in $app, $menu, $key) {
    for ($attempt = 0; $attempt -lt 40 -and (Test-Path -LiteralPath $entry); $attempt++) {
        Start-Sleep -Milliseconds 250
    }
    if (Test-Path -LiteralPath $entry) { throw "Left behind after uninstall: $entry" }
}
if ((Get-CamQuayDigest $db) -ne $baseline -or (Invoke-CamQuayFixture) -cne $snapshot -or
    (Get-CamQuayDigest $db) -ne $baseline) { throw 'Inventory missing, changed or unreadable after uninstall' }
Write-Output "PASS program directory, Start menu and HKCU registration removed. Inventory reread unchanged SHA-256 $baseline"
Assert-CamQuayPrevious
if ((Get-CamQuayDigest $oldUninstall) -ne $priorDigest) { throw 'Previous uninstaller changed' }
$code = Invoke-CamQuayProcess $oldUninstall ($switches + ('/LOG="{0}\remove-old.log"' -f $WorkDir)) $WorkDir 90
if ($code -ne 0) { throw "Previous uninstall failed: $code" }
foreach ($entry in $oldApp, $oldMenu, $oldKey) {
    for ($attempt = 0; $attempt -lt 40 -and (Test-Path -LiteralPath $entry); $attempt++) {
        Start-Sleep -Milliseconds 250
    }
    if (Test-Path -LiteralPath $entry) { throw "Previous version left behind: $entry" }
}
if ((Get-CamQuayDigest $db) -ne $baseline -or (Invoke-CamQuayFixture) -cne $snapshot) { throw 'Inventory mismatch' }
Write-Output 'PASS previous version survived v1 uninstall. Its own uninstall also preserved inventory.'
if ($badLinks.Count) { throw "Unexpected shortcut settings: $($badLinks.Count)" }
Write-Output 'PASS all three shortcut targets, launch parameters and working directories'
