#Requires -Version 7.0
param(
    [Parameter(Mandatory)][string] $AppDir,
    [Parameter(Mandatory)][string] $WorkDir
)
$ErrorActionPreference = 'Stop'
$build = Join-Path $PSScriptRoot 'build.ps1'
$scriptText = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'CamQuay.iss') -Raw
foreach ($rule in @(
    'PrivilegesRequired=lowest', 'ArchitecturesAllowed=x64os', 'UsePreviousAppDir=no',
    'SetupMutex={#InstallId}', 'AppId={#InstallId}', 'onlyifdoesntexist',
    'DefaultDirName={#InstallPath}', 'DefaultGroupName={#MenuName}', 'UsePreviousGroup=no',
    'ExpandConstant(''{app}'')', 'ExpandConstant(''{group}'')',
    'function PrepareToInstall', 'RegKeyExists(HKCU', 'DirExists(', 'FileExists(',
    'Name: "{group}\{#MenuName}"', 'Name: "{group}\{#MenuName} · 诊断"', 'Parameters: "--diagnose"'
)) {
    if (!$scriptText.Contains($rule)) { throw "安装规则缺失 $rule" }
}
if ($scriptText -match '(?im)^\s*\[(Run|Registry|InstallDelete|UninstallDelete|UninstallRun)\]|\{\w*desktop\}|PrivilegesRequiredOverridesAllowed' -or
    $scriptText -match '--demo|演示' -or
    [regex]::Matches($scriptText, '(?im)^Name: "\{group\}\\').Count -ne 2) {
    throw '开始菜单仅保留启动和诊断入口，禁止自动运行、删除或变更权限。'
}

$app = [IO.Path]::TrimEndingDirectorySeparator((Get-Item -LiteralPath $AppDir).FullName)
$root = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($WorkDir)
if ((Test-Path -LiteralPath $root) -or $root.StartsWith("$app\", [StringComparison]::OrdinalIgnoreCase)) {
    throw '请指定应用目录以外的新测试目录。'
}
$copy = Join-Path $root '便携 应用'
$out = Join-Path $root '安装 包'
[IO.Directory]::CreateDirectory($root) | Out-Null
Copy-Item -LiteralPath $app -Destination $copy -Recurse
function Assert-CamQuayRejected([string] $Destination, [string] $Reason) {
    try { & $build -AppDir "$copy\" -OutputDir $Destination }
    catch {
        if ($_.Exception.Message.Contains($Reason)) { return }
        throw
    }
    throw "未阻止错误输入，应拒绝 $Reason"
}

Assert-CamQuayRejected (Join-Path $copy 'out') '应用目录内'
$readme = Join-Path $copy 'README.md'
$backup = Join-Path $root 'README.md'
Move-Item -LiteralPath $readme -Destination $backup
Assert-CamQuayRejected $out 'README.md'
Move-Item -LiteralPath $backup -Destination $readme
$js = Get-ChildItem -LiteralPath (Join-Path $copy 'web\assets') -Filter 'index-*.js' | Select-Object -First 1
Move-Item -LiteralPath $js.FullName -Destination $root
Assert-CamQuayRejected $out 'js 文件'
Move-Item -LiteralPath (Join-Path $root $js.Name) -Destination $js.FullName
Set-Content -LiteralPath (Join-Path $copy 'private.sqlite3') -Value 'fixture'
Assert-CamQuayRejected $out 'private.sqlite3'
Move-Item -LiteralPath (Join-Path $copy 'private.sqlite3') -Destination $root

& $build -AppDir $copy -OutputDir $out
$version = (Get-Item -LiteralPath (Join-Path $copy 'CamQuay.exe')).VersionInfo.FileVersion
$setup = Join-Path $out "CamQuay-v$($version -replace '\.0$','')-setup-x64.exe"
$file = Get-Item -LiteralPath $setup
if ($file.VersionInfo.FileVersionRaw -ne [version]$version -or $file.Length -lt 1MB) {
    throw '安装包版本或大小不符合预期。'
}
$hash = (Get-FileHash -LiteralPath $setup).Hash
Assert-CamQuayRejected $out '空目录'
if ((Get-FileHash -LiteralPath $setup).Hash -ne $hash) { throw '重复构建覆盖了原文件。' }
Write-Output '通过安装规则静态检查、输入边界检查和实际编译。未启动安装程序。'
