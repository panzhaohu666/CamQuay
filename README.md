# CamQuay 镜港

**Windows 上的安防设备交付助手** · v0.2.0 · MIT

为工程人员整理摄像机、录像机台账，规划 IP 地址，核对设备信息，导出交付清单。所有项目保存在本机。没有硬件也可以使用 100 台模拟设备走完流程。

[下载 Windows x64 版](https://github.com/panzhaohu666/CamQuay/releases/latest) · [构建验证](https://github.com/panzhaohu666/CamQuay/actions/workflows/verify.yml) · [安全说明](SECURITY.md)

## 开始使用

1. 在 Releases 下载名称含 `win-x64` 的 ZIP，完整解压到一个新目录。系统需要 Windows 10/11 x64、[.NET 10 桌面运行时 x64](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。无需安装 Python、Node.js 或数据库服务器。
2. 双击 `CamQuay.exe`。首次使用可点右上角「体验演示」，也可以在 PowerShell 中运行 `.\CamQuay.exe --demo`。演示使用内存数据库，检查和公告均为模拟，退出后丢弃修改。手动导出的报告会保留。
3. 在左上角切换项目或点「＋」新建项目。手动添加设备，或保存模板、填表后导入。预览后确认才会写入。导入只新增记录，项目内 IP 重复会中止整批导入。
4. 在台账中搜索、筛选、勾选设备。可跨页选择，变更筛选条件后自动清空勾选。点「检查所选」核对名单并确认。仅在获得授权的可信网络使用。
5. 「交付报告」优先导出勾选项，未勾选时导出当前筛选结果。Excel 有设备明细与交付汇总两张表，CSV 为 UTF-8 BOM 明细。分享前检查 IP、序列号和项目名称。

## v0.2.0 · 单台登录读取

在设备行点击「登录读取」。演示模式下点击「模拟读取」即可查看结果和检查历史，不会发送网络请求。正式项目中请先核对设备所属项目、IP 和 HTTPS 端口。使用电脑信任且匹配设备 IP 的证书。确认后在 Windows 原生对话框输入已授权的 **ONVIF 账号**，点击「授权读取」。取消时不发请求，也不写记录。

单次请求使用 WS-Security UsernameToken PasswordDigest，读取型号、序列号和固件版本。设备即使接受匿名访问也可能返回信息，读取成功只表明获得了数据，不能证明设备验证了账号。程序不会保持登录状态。批量检查始终不携带账号信息。

| 现场提示 | 建议检查 |
| --- | --- |
| HTTPS 证书验证失败 | 核对证书链、有效期和证书标注的 IP，联系设备管理员处理。 |
| HTTP 401、403 或 SOAP 授权被拒绝 | 确认账号拥有 ONVIF 读取权限，设备支持 UsernameToken。仅支持 HTTP Digest 的型号暂不适用。 |
| 时间或安全校验失败 | 核对电脑和设备的时钟、时区与时间同步状态。 |
| HTTP 404、未收到 SOAP 响应 | 核实 ONVIF 服务是否启用，确认端口与标准路径。 |
| 超时或连接被拒绝 | 核实设备供电、网络可达性、连接协议和服务端口。 |

升级时请先关闭旧版并备份本地数据。v0.2.0 沿用 v0.1.0 的台账结构，无需迁移。详见[版本记录](CHANGELOG.md)。

## 功能与边界

| 功能 | v0.2.0 行为 |
| --- | --- |
| 项目台账 | SQLite 本地持久化，支持设备增改、移除、批量分组、搜索与排序。不同项目可以有相同 IP。 |
| IP 规划 | 按当前台账排序生成连续 IPv4 建议，检查网络地址、广播地址、跨子网与台账占用。仅作预览，不判断现场实际占用，不写设备。 |
| 设备公告 | 点击「接收设备公告」后，在默认 IPv4 网卡被动监听 WS-Discovery Hello 约 8 秒。仅显示来源与服务地址一致的候选项。设备没有主动公告时可手动添加。 |
| 只读检查 | 对确认的设备调用一次 ONVIF GetDeviceInformation，最多同时 4 台、每批不超过 100 台。成功时回填非空型号、序列号、固件版本。可查看最近 30 次检查明细。 |
| 支持范围 | 标准路径 `/onvif/device_service`、SOAP 1.2 和 IPv4 地址。免登录检查可使用 HTTP 或 HTTPS，单台授权读取仅支持 HTTPS。所有操作均不修改设备网络、口令或固件。 |

**状态代表最近一次检查结果。** 在线表示成功读取型号。离线表示服务连接失败、被拒或中断。异常包括服务要求授权、证书错误、接口不兼容等。未检查表示尚无记录。各状态均不能代替现场验收。IP、协议或端口改变后会清空上次检查状态，已有型号等台账字段保留。

### 导入格式

首表首行为列名，前两项必填。支持 XLSX、UTF-8 或 GB18030 CSV。一次最多 1,000 行、8 MiB，XLSX 展开后最多 16 MiB。请粘贴纯文本值，勿添加密码列或公式。长序列号及前导零请用 Excel 文本格式。

| 设备名称 | IP地址 | 分组 | 端口 | HTTPS | 型号 | 序列号 | 固件版本 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 东门入口 | 192.0.2.11 | 周界 | 80 | 否 | CQ-B420 | DEMO-000001 | V2.0.3 |

示例使用文档专用地址。端口留空使用 80，HTTPS 请填写相应端口。重新导入报告时忽略检查结果，无法从报告还原检查历史。

### 本地数据

关闭应用后备份 `%LOCALAPPDATA%\CamQuay\data.sqlite3`。该文件由同一 Windows 用户的不同应用版本共享。项目库未额外加密。移除设备会删除台账记录，已存检查记录保留当时的设备名和地址。程序退出时未完成的检查不写入历史。更新时请先备份，解压到新目录。

## 从源码构建

在 Windows x64 使用 PowerShell 7、Python 3.11 或 3.13 x64、Node.js 24、.NET 10 SDK。首次构建需能访问 PyPI、npm 和 NuGet。使用独立虚拟环境避免带入本机其他包。

```powershell
git clone https://github.com/panzhaohu666/CamQuay.git
Set-Location .\CamQuay
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
.\build.ps1 -Python .\.venv\Scripts\python.exe
dotnet run --project desktop\tests\BridgeTests.csproj -- .\dist\CamQuay
.\desktop\tests\Smoke.ps1 -AppDir .\dist\CamQuay -OutputDir .\build\smoke
.\dist\CamQuay\CamQuay.exe --demo
```

构建脚本会安装项目内的前端依赖、运行前端测试和类型检查、构建桌面宿主、打包 Python 引擎并收集许可。再次构建请传入新的空目录，例如 `-OutputDir .\dist\CamQuay-next`。测试输出也需要独立目录。

- `desktop/` 包含 WinForms 宿主、WebView2 来源限制、原生文件对话框与管道测试。
- `frontend/` 为 Vue 3 + TypeScript 界面。
- `engine.py` 通过标准输入输出处理 JSON 行消息，无需启动本地 HTTP 服务。
- `core/` 为项目存储、报表和 ONVIF 适配，`tests/` 包含模拟设备及本地回环测试。

## 许可及兼容性

原创代码采用 [MIT 许可](LICENSE)。Windows 分发包内的 `licenses` 目录列出第三方组件及其许可。CamQuay 是独立的社区项目，未包含设备厂商客户端、私有 SDK 或品牌素材。未通过 ONVIF 认证。目前已使用模拟设备和本地 HTTPS 回环服务测试，尚未验证具体厂商型号及固件。如需反馈兼容性，请提供脱敏后的型号、固件和现象。
