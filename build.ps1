#Requires -Version 7.0
[CmdletBinding()]
param(
    [ValidateNotNullOrEmpty()][string] $Python = 'python',
    [ValidateNotNullOrEmpty()][string] $OutputDir = (Join-Path $PSScriptRoot 'dist\CamQuay'),
    [switch] $SkipNpmInstall
)

$ErrorActionPreference = 'Stop'

function Assert-CamQuayOutput([string] $Path) {
    if ((Test-Path -LiteralPath $Path) -and (
        -not (Test-Path -LiteralPath $Path -PathType Container) -or
        (Get-ChildItem -LiteralPath $Path -Force | Select-Object -First 1)
    )) {
        throw "输出目录必须是新的或空目录，请换用 -OutputDir 指定其他路径。$Path"
    }
}

function Assert-CamQuayExit([string] $Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step 失败，退出码 $LASTEXITCODE" }
}

# 相对路径按调用者当前目录解析，之后再进入源码目录。
$target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)
Assert-CamQuayOutput $target
$pythonExe = (Get-Command -Name $Python -CommandType Application | Select-Object -First 1).Source
$work = Join-Path $PSScriptRoot "build\$([Guid]::NewGuid().ToString('N'))"
$stage = Join-Path $work 'app'
$oldCache = $env:PYINSTALLER_CONFIG_DIR

Push-Location -LiteralPath $PSScriptRoot
try {
    Push-Location -LiteralPath 'frontend'
    try {
        if (-not $SkipNpmInstall) {
            npm.cmd ci --ignore-scripts --no-audit --no-fund
            Assert-CamQuayExit 'npm ci'
        }
        npm.cmd test
        Assert-CamQuayExit 'npm test'
        npm.cmd run build
        Assert-CamQuayExit 'npm run build'
    } finally {
        Pop-Location
    }

    dotnet publish .\desktop\CamQuay.csproj -c Release -r win-x64 --self-contained false -o $stage -p:UseSharedCompilation=false
    Assert-CamQuayExit 'dotnet publish'
    Copy-Item -LiteralPath 'frontend\dist' -Destination (Join-Path $stage 'web') -Recurse

    # 隐藏窗口由宿主负责。控制台子系统保留标准输入输出管道。
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $work 'cache'
    $options = @(
        '--name', 'CamQuayCore', '--onedir', '--console', '--noupx',
        '--specpath', $work, '--workpath', (Join-Path $work 'pyinstaller'),
        '--distpath', (Join-Path $work 'engine-dist'),
        '--exclude-module', 'numpy', '--exclude-module', 'lxml',
        '--exclude-module', 'PIL', '--exclude-module', 'tkinter',
        '.\engine.py'
    )
    & $pythonExe -m PyInstaller @options
    Assert-CamQuayExit 'PyInstaller'
    Copy-Item -LiteralPath (Join-Path $work 'engine-dist\CamQuayCore') -Destination (Join-Path $stage 'engine') -Recurse
    Copy-Item -LiteralPath 'README.md', 'CHANGELOG.md', 'LICENSE', 'SECURITY.md', 'KNOWN_ISSUES.md' -Destination $stage
    & $pythonExe .\tools\notices.py $stage
    Assert-CamQuayExit '第三方许可收集'

    foreach ($file in 'CamQuay.exe', 'engine\CamQuayCore.exe', 'web\index.html') {
        if (-not (Test-Path -LiteralPath (Join-Path $stage $file) -PathType Leaf)) {
            throw "构建产物缺失 $file"
        }
    }
    Assert-CamQuayOutput $target
    [System.IO.Directory]::CreateDirectory($target) | Out-Null
    Get-ChildItem -LiteralPath $stage -Force | Copy-Item -Destination $target -Recurse
    Write-Output "已生成 CamQuay Windows x64 版本，输出目录 $target"
} finally {
    $env:PYINSTALLER_CONFIG_DIR = $oldCache
    Pop-Location
}
