# 可选的 Windows 安装包

在 Windows x64 上使用 PowerShell 7 和 Inno Setup 6.4.3。从仓库根目录执行，输入可信构建产出的完整便携版目录，例如已解压的 GitHub Actions 工件。不要用日常运行目录或源码目录。

```powershell
.\installer\build.ps1 -AppDir .\dist\CamQuay -OutputDir .\dist\setup
```

输出目录必须为空或尚不存在。若 Inno Setup 装在其他位置，追加 `-Compiler "D:\Inno Setup 6\ISCC.exe"`。脚本核对主程序与 DLL 版本、x64 架构、页面入口及许可文件，再用编译器清单逐项比对输入文件的 SHA-256。只发布 `CamQuay-v1.1.1-setup-x64.exe`（版本号来自主程序）。`installer-inputs.tsv` 含本机绝对路径，仅留作本地核验。脚本不联网下载依赖，不为程序签名。

## 安装与卸载

- 仅安装给当前用户。以 v1.1.1 为例，程序目录为 `%LOCALAPPDATA%\Programs\CamQuay-v1.1.1`，开始菜单文件夹为「CamQuay 镜港 v1.1.1」，只包含启动和诊断两个入口。不会启动程序、改动桌面快捷方式或安装运行时。运行需 .NET 10 桌面运行时 x64 和 Microsoft Edge WebView2 Runtime。
- 每个版本有单独的目录、菜单和 Windows 卸载记录。同版目录、菜单或卸载记录已存在时停止安装。需要重装时，先关闭程序，在 Windows「已安装的应用」中卸载对应版本。请先核对残留文件的来源与用途。
- 卸载移除该版本安装的程序文件、快捷方式及卸载记录。请勿用个人文件替换安装文件。各版本共用 `%LOCALAPPDATA%\CamQuay` 下的数据，安装和卸载均不清理此目录。切换版本前请先备份台账。

## 验证

```powershell
.\installer\test.ps1 -AppDir .\dist\CamQuay -WorkDir .\build\installer-test
```

测试使用新的工作目录，保留测试副本和编译产物。它检查安装规则，验证缺文件、夹带数据库和重复输出等失败路径并执行编译。测试不会启动安装程序。

[独立测试分支](https://github.com/panzhaohu666/CamQuay/actions/runs/51565691085)在 GitHub 托管的 Windows Server 2025 上使用 v1.0.0 安装包，实测静默安装、旧版的三个开始菜单入口、同版拒绝、与 v0.9.0 并存和卸载。安装目录中的 100 个程序文件与便携版逐一匹配，模拟台账在卸载后可读且 SHA-256 未变。v1.1.1 的两个开始菜单入口及干净 Windows 10/11 普通账号下的图形向导仍待实测，详见[已知问题](../KNOWN_ISSUES.md)。
