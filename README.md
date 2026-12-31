# CamQuay 镜港

面向安防工程人员的 Windows 交付助手，支持本地设备台账、IP 规划、ONVIF 信息核对和 Excel 验收报告。

[![Windows verification](https://github.com/panzhaohu666/CamQuay/actions/workflows/verify.yml/badge.svg?branch=main)](https://github.com/panzhaohu666/CamQuay/actions/workflows/verify.yml) [![Latest release](https://img.shields.io/github/v/release/panzhaohu666/CamQuay?label=Latest%20release&color=2563eb)](https://github.com/panzhaohu666/CamQuay/releases/latest) [![MIT](https://img.shields.io/badge/License-MIT-15803d)](LICENSE) [![Windows 10/11 x64](https://img.shields.io/badge/Windows-10%2F11%20x64-0078D4)](#下载与校验)

**[下载](https://github.com/panzhaohu666/CamQuay/releases/latest)** · [更新日志](CHANGELOG.md) · [安全说明](SECURITY.md) · [已知问题](KNOWN_ISSUES.md) · [MIT](LICENSE)

![镜港 v1.1.1 设备发现界面，在两张模拟网卡上设置自定义 IP 段](docs/preview.png)

*图为 [v1.1.1 发布版](https://github.com/panzhaohu666/CamQuay/releases/tag/v1.1.1) 的设备发现页面（测试数据，模拟设备）。正常启动直接进入本地项目。*

**目录**　[功能概览](#功能概览) · [三步上手](#三步上手) · [下载与校验](#下载与校验) · [验证状态](#验证状态) · [已知限制](#已知限制) · [使用手册](#使用手册)

## 功能概览

| 任务 | 镜港能做什么 |
| --- | --- |
| 整理台账 | 按项目管理摄像机和录像机，导入、导出 Excel 或 CSV，分组查找设备。项目保存在本机，可备份并只读校验。 |
| 发现与监测 | 按网卡接收 ONVIF 回应或公告，支持当前网段或最多 8 个直连 IP 段。对已登记设备定时检查，查看状态变化。 |
| 核对设备 | 单台授权读取型号、序列号和固件版本，离线核对品牌信息，最多预览 4 路 HTTPS MJPEG 或 JPEG 画面。 |
| 规划与配置 | 预览连续 IPv4 地址，单台改址限同一子网。批量配置每次选择名称、时间、OSD 文字或码率上限中的一项，逐台授权。 |
| 估算与交付 | 按分组估算录像容量和盘数，比对历史台账，导出 Excel 估算表和验收报告，供现场核实和签收。 |

## 三步上手

1. **启动镜港**　[下载并校验](#下载与校验)后，将便携版完整解压到新目录，双击 `CamQuay.exe`，或安装后从开始菜单启动。升级前请先[备份项目库](docs/manual.md#安装与升级)。
2. **建立台账**　点左上角「＋」新建项目，手动添加设备，或保存模板、填写后[导入](docs/manual.md#导入格式)。确认预览后才会新增记录，同一项目内 IP 重复会中止整批导入。
3. **导出交付资料**　在台账中勾选设备，进入「智能交付」查看健康明细、比对历史台账并导出验收报告。未勾选时会分析当前筛选结果的全部页。**交付页内的筛选不会缩小导出范围**，分享前请核对并脱敏。

以上流程无需连接现场设备。需要更新检查结果时，请先阅读[安全说明](SECURITY.md)，仅在获授权的可信网络内操作。

## 下载与校验

**Windows 10/11 x64** 需要 [.NET 10 桌面运行时 x64](https://dotnet.microsoft.com/download/dotnet/10.0) 和 [WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/)。使用发布版无需安装 Python、Node.js 或数据库服务器。

**v1.1.1**　[便携版 ZIP](https://github.com/panzhaohu666/CamQuay/releases/download/v1.1.1/CamQuay-v1.1.1-win-x64.zip) · [当前用户安装包](https://github.com/panzhaohu666/CamQuay/releases/download/v1.1.1/CamQuay-v1.1.1-setup-x64.exe) · [SHA-256 校验清单](https://github.com/panzhaohu666/CamQuay/releases/download/v1.1.1/CamQuay-v1.1.1-SHA256SUMS.txt)

在下载目录用 PowerShell 运行所选文件对应的命令，与清单中同名文件的值逐位核对。不一致时请勿运行。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath ".\CamQuay-v1.1.1-win-x64.zip"
Get-FileHash -Algorithm SHA256 -LiteralPath ".\CamQuay-v1.1.1-setup-x64.exe"
```

## 验证状态

| 环境 | 结果与范围 |
| --- | --- |
| [Windows 自动验证](https://github.com/panzhaohu666/CamQuay/actions/runs/52718210738) | **v1.1.1 通过**。覆盖前端、引擎、桌面桥接、WebView2、独立自检和视频 HTTPS 回环，使用模拟设备。 |
| [普通 Windows 11 桌面](KNOWN_ISSUES.md#01--v111-普通桌面已通过受限沙箱仍有两项失败) | **v1.1.1 便携版启动通过**。2026-12-31 在 Windows 11 x64（10.0.26300.10251）、.NET 10.0.12、WebView2 159.0.4402.78 下，独立自检 5/5 通过（退出码 `0`），无参数启动后正常显示本地项目的设备台账。 |
| [受限沙箱](KNOWN_ISSUES.md#01--v100-普通桌面已通过受限沙箱仍有两项失败) | WebView2 初始化仍报 `0x8000FFFF`，视频 HTTPS 回环的证书加载问题仍未解决。 |
| [厂商真机](KNOWN_ISSUES.md#04--多品牌识别与-jpeg-快照路径待实机核对) | 海康威视、大华、宇视的具体型号和固件均待真机验证。镜港未通过 ONVIF 认证。 |
| [签名](KNOWN_ISSUES.md#03--windows-程序未进行-authenticode-签名)与[安装](KNOWN_ISSUES.md#06--v100-安装与卸载已在托管-windows-验证客户端普通账号待测) | 程序及安装包未签名。v1.1.1 在干净 Windows 10/11 普通账号下的安装与卸载仍待实测。 |

## 已知限制

- SHA-256 只能核对文件完整性，无法证明发布者身份。请勿关闭系统防护、设备认证或证书验证。
- 自定义 IP 段只筛选本地回应，不能跨路由发现设备。同一链路上范围外的设备也可能收到组播请求。
- 视频预览不支持 RTSP、H.264、H.265 或录制。容量按输入值估算，需另计 RAID 等损耗。健康分类不能代替现场验收。
- **改址和批量配置会写入设备，可能导致失联，且不会自动回滚。** 请先确认授权、备份设备配置并具备现场恢复条件。项目备份未加密，不含设备配置，无法撤销现场改动。

## 使用手册

[完整操作手册](docs/manual.md) · [GitHub 在线版](https://github.com/panzhaohu666/CamQuay/blob/main/docs/manual.md) · [全部已知问题](KNOWN_ISSUES.md)

- <a name="安装与升级"></a>[安装与升级](docs/manual.md#安装与升级) · [运行自检](docs/manual.md#运行自检) · [项目备份与校验](docs/manual.md#项目备份与校验) · <a name="人工恢复"></a>[人工恢复](docs/manual.md#人工恢复)
- <a name="从本地网络添加设备"></a>[设备发现与自定义 IP 段](docs/manual.md#从本地网络添加设备) · [定时监测](docs/manual.md#监测已登记的设备) · [单台登录读取](docs/manual.md#单台登录读取) · [品牌适配](docs/manual.md#品牌适配) · [视频预览](docs/manual.md#视频预览)
- [网络配置](docs/manual.md#网络配置) · [批量配置](docs/manual.md#批量配置) · [录像存储](docs/manual.md#录像存储) · [智能交付](docs/manual.md#智能交付) · [从源码构建](docs/manual.md#从源码构建)
