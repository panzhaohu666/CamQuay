; 用 installer\build.ps1 检查便携版并提供版本、输入和输出目录。
#define InstallId "CamQuay-v" + AppVer + "-x64"
#define InstallPath "{localappdata}\Programs\CamQuay-v" + AppVer
#define MenuName "CamQuay 镜港 v" + AppVer

[Setup]
AppId={#InstallId}
SetupMutex={#InstallId}
AppName=CamQuay 镜港
AppVersion={#AppVer}
AppVerName={#MenuName}
VersionInfoVersion={#AppVer}.0
UninstallDisplayName={#MenuName}
UninstallDisplayIcon={app}\CamQuay.exe
SetupIconFile=..\desktop\app.ico
OutputBaseFilename=CamQuay-v{#AppVer}-setup-x64
OutputManifestFile=installer-inputs.tsv
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
MinVersion=10.0
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
PrivilegesRequired=lowest
DefaultDirName={#InstallPath}
DefaultGroupName={#MenuName}
UsePreviousAppDir=no
UsePreviousGroup=no
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
AlwaysShowDirOnReadyPage=yes
AlwaysShowGroupOnReadyPage=yes
CloseApplications=no
RestartApplications=no

[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs onlyifdoesntexist

[Icons]
Name: "{group}\{#MenuName}"; Filename: "{app}\CamQuay.exe"; WorkingDir: "{app}"
Name: "{group}\{#MenuName} · 演示"; Filename: "{app}\CamQuay.exe"; Parameters: "--demo"; WorkingDir: "{app}"
Name: "{group}\{#MenuName} · 诊断"; Filename: "{app}\CamQuay.exe"; Parameters: "--diagnose"; WorkingDir: "{app}"

[Messages]
SetupAppTitle=安装
SetupWindowTitle=安装 %1
ButtonBack=上一步(&B)
ButtonNext=下一步(&N)
ButtonInstall=安装(&I)
ButtonCancel=取消
ButtonFinish=完成(&F)
WelcomeLabel1=安装 [name/ver]
WelcomeLabel2=仅为当前用户安装，在开始菜单添加启动、演示和诊断入口。不会更改桌面快捷方式。%n%n运行需要 .NET 10 桌面运行时 x64 和 Microsoft Edge WebView2 Runtime。安装包不会联网下载或更改这些组件。%n%n各版本共享本机台账。更换版本前请先备份数据。
WizardReady=确认安装位置
ReadyLabel1=将为当前用户安装 [name/ver]。
ReadyLabel2a=点击「安装」继续，或点击「上一步」查看说明。
ReadyLabel2b=点击「安装」继续。
ReadyMemoDir=程序目录
ReadyMemoGroup=开始菜单
WizardPreparing=准备安装
PreparingDesc=正在检查 [name] 的安装条件。
WizardInstalling=正在安装
InstallingLabel=正在复制 [name] 的程序文件，请稍候。
FinishedHeadingLabel=已安装 [name/ver]
FinishedLabel=请从开始菜单启动。首次使用可选「演示」，运行异常时可选「诊断」。
UninstallAppTitle=卸载
ConfirmUninstall=要卸载 %1 吗？%n%n将移除此版本的程序文件和开始菜单入口，保留本机台账。
WizardUninstalling=正在卸载
UninstallStatusLabel=正在移除 %1，请稍候。
UninstalledAll=已卸载 %1，本机台账已保留。

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Target, Menu: String;
begin
  Target := ExpandConstant('{#InstallPath}');
  Menu := ExpandConstant('{userprograms}\{#MenuName}');
  Result := '';
  if (CompareText(ExpandConstant('{app}'), Target) <> 0) or
     (CompareText(ExpandConstant('{group}'), Menu) <> 0) then
    Result := '此安装包仅支持默认的当前用户目录和开始菜单位置。'
  else if DirExists(Target) or FileExists(Target) or DirExists(Menu) or FileExists(Menu) or
          RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{#InstallId}_is1') then
    Result := '同版本的程序目录、开始菜单或卸载记录已存在。请先核对现有文件，避免覆盖。' + #13#10 +
              Target + #13#10 + Menu;
end;
