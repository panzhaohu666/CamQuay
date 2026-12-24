#Requires -Version 7.0
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $AppDir,
    [Parameter(Mandatory)][string] $OutputDir,
    [string] $Compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
)
$ErrorActionPreference = 'Stop'
$app = Get-Item -LiteralPath $AppDir
$source = [IO.Path]::TrimEndingDirectorySeparator($app.FullName)
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)
if (!$app.PSIsContainer -or $app.LinkType -or $source -match '[{}]' -or $source -eq [IO.Path]::GetPathRoot($source)) {
    throw '请选择完整、未修改的便携版目录，不要使用链接或含花括号的路径。'
}
if ($out -eq $source -or $out.StartsWith("$source\", [StringComparison]::OrdinalIgnoreCase)) {
    throw '不能在应用目录内生成安装包。'
}
if ((Test-Path -LiteralPath $out) -and (
    !(Test-Path -LiteralPath $out -PathType Container) -or
    (Get-Item -LiteralPath $out).LinkType -or (Get-ChildItem -LiteralPath $out -Force | Select-Object -First 1)
)) {
    throw '安装包输出位置必须是新目录或空目录。'
}

# 只接收构建产物，阻止把本机台账、日志或导出表一起发布。
$required = @(
    'CamQuay.exe', 'CamQuay.dll', 'CamQuay.deps.json', 'CamQuay.runtimeconfig.json',
    'Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll',
    'WebView2Loader.dll', 'runtimes\win-x64\native\WebView2Loader.dll',
    'engine\CamQuayCore.exe', 'engine\_internal\base_library.zip', 'web\index.html',
    'README.md', 'LICENSE', 'CHANGELOG.md', 'KNOWN_ISSUES.md', 'SECURITY.md',
    'licenses\INDEX.txt', 'licenses\Microsoft.Web.WebView2-LICENSE.txt',
    'licenses\Microsoft.Web.WebView2-NOTICE.txt', 'licenses\Python.txt', 'licenses\PyInstaller.txt',
    'licenses\Expat.txt', 'licenses\openpyxl.txt', 'licenses\et-xmlfile.txt', 'licenses\defusedxml.txt',
    'licenses\vue.txt', 'licenses\vue-runtime-dom.txt', 'licenses\vue-runtime-core.txt',
    'licenses\vue-shared.txt', 'licenses\vue-reactivity.txt', 'licenses\lucide-vue-next.txt', 'licenses\vite.txt'
)
$hashes = @{}
foreach ($item in Get-ChildItem -LiteralPath $source -Force -Recurse) {
    $relative = [IO.Path]::GetRelativePath($source, $item.FullName)
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "输入目录不能包含链接 $relative" }
    if ($item.PSIsContainer) { continue }
    if ($relative -notin $required -and
        $relative -notmatch '^engine\\_internal\\[\w.-]+\.(pyd|dll)$' -and
        $relative -notmatch '^web\\assets\\[\w.-]+\.(js|css)$') {
        throw "发现预期以外的文件 $relative"
    }
    if (!$item.Length) { throw "输入文件为空 $relative" }
    $hashes[$item.FullName] = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
}
foreach ($relative in $required) {
    if (!$hashes.ContainsKey((Join-Path $source $relative))) { throw "缺少 $relative" }
}
if (!($hashes.Keys -match '\\engine\\_internal\\python3\d+\.dll$')) { throw '缺少引擎运行时。' }
$html = Get-Content -LiteralPath (Join-Path $source 'web\index.html') -Raw
foreach ($type in 'js', 'css') {
    if ($html -notmatch "\./assets/([\w.-]+\.$type)`"" -or
        !$hashes.ContainsKey((Join-Path $source 'web\assets' $Matches[1]))) {
        throw "缺少页面引用的 $type 文件。"
    }
}
foreach ($relative in 'CamQuay.exe', 'CamQuay.dll', 'engine\CamQuayCore.exe', 'WebView2Loader.dll') {
    $pe = [System.Reflection.PortableExecutable.PEReader]::new([IO.File]::OpenRead((Join-Path $source $relative)))
    try {
        if ($pe.PEHeaders.CoffHeader.Machine -ne 'Amd64') { throw "需要 x64 文件 $relative" }
    }
    finally { $pe.Dispose() }
}
$exe = (Get-Item -LiteralPath (Join-Path $source 'CamQuay.exe')).VersionInfo
$dll = (Get-Item -LiteralPath (Join-Path $source 'CamQuay.dll')).VersionInfo
if ($exe.FileVersion -ne $dll.FileVersion -or $exe.ProductVersion -ne $dll.ProductVersion -or
    $exe.FileVersion -notmatch '^(\d+\.\d+\.\d+)\.0$') {
    throw 'CamQuay.exe 和 CamQuay.dll 版本缺失或不一致。'
}
$version = $Matches[1]
$compilerPath = (Get-Item -LiteralPath $Compiler).FullName
& $compilerPath /Q "/DAppDir=$source" "/DAppVer=$version" "/O$out" (Join-Path $PSScriptRoot 'CamQuay.iss')
if ($LASTEXITCODE -ne 0) { throw "Inno Setup 编译失败，退出码 $LASTEXITCODE" }

# 编译器清单含本机绝对路径，仅用于核对，不随安装包发布。
$manifest = Import-Csv -LiteralPath (Join-Path $out 'installer-inputs.tsv') -Delimiter "`t"
foreach ($row in $manifest) {
    if (!$hashes.ContainsKey($row.SourceFilename) -or $hashes[$row.SourceFilename] -ne $row.SHA256Sum) {
        throw "编译器清单出现未知或已更改的输入 $($row.SourceFilename)"
    }
    $hashes.Remove($row.SourceFilename)
}
if ($hashes.Count) { throw "安装包缺少文件 $($hashes.Keys -join '、')" }
$setup = Get-Item -LiteralPath (Join-Path $out "CamQuay-v$version-setup-x64.exe")
if ($setup.VersionInfo.FileVersionRaw -ne $exe.FileVersionRaw) { throw '安装包版本信息不符。' }
Write-Output "已核对 $($manifest.Count) 个文件的 SHA-256，生成 $($setup.FullName)"
