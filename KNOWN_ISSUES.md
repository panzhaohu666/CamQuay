# 已知问题与待验证事项

2026-12-24 记录于 [v0.3.0 发布验证](https://github.com/panzhaohu666/CamQuay/releases/tag/v0.3.0)。以下三项均未关闭。

## 01 · 受限沙箱内 WebView2 启动失败

- **证据**　在本机受限沙箱运行 `CamQuay.exe --smoke-test`，v0.2.0 和 v0.3.0 均在 `CreateCoreWebView2ControllerAsync` 返回 `0x8000FFFF (E_UNEXPECTED)`。v0.3.0 的 [GitHub Actions Windows 界面测试](https://github.com/panzhaohu666/CamQuay/actions/runs/51528156828) 通过。
- **v0.4.0 复测**　本机构建已通过桌面桥接、视频帧和打包引擎测试。受限沙箱内运行同一启动测试，仍在 WebView2 初始化时返回 `0x8000FFFF`。
- **同一环境下的独立现象**　视频预览的 .NET HTTPS 测试在 Schannel 客户端初始化时返回 `0x8009030E`。在本机回环中切换两种测试服务端，均未收到 TLS 握手数据。未确定它与 WebView2 问题有相同根因，请在普通 Windows 会话中分别核验。
- **影响**　该沙箱中无法加载主界面。尚未确认同一台电脑在普通 Windows 桌面会话中能否启动，根因待查。
- **下一步**　在普通桌面使用同一发布包运行 `CamQuay.exe --demo`，对照沙箱复测并记录 Windows、WebView2 版本和脱敏错误信息。
- **关闭条件**　确认普通桌面能加载台账并完成演示操作，且已修复沙箱问题或确认并记录触发限制及可用的验证方式。

## 02 · 海康威视真机兼容性待验证

- **证据**　现有验证覆盖模拟设备和本机回环服务，缺少海康威视实体设备的测试记录。
- **影响**　尚不能确认具体型号和固件支持设备发现、授权读取、定时监测或视频预览。
- **下一步**　在获授权的测试网络中核对设备型号、固件和 ONVIF 设置，逐项测试发现、HTTPS 授权读取及定时监测。对支持 HTTPS MJPEG 流或 JPEG 快照的设备，另行验证视频预览、主辅码流切换和截图，记录认证要求和实际结果。
- **关闭条件**　至少完成一组真实型号与固件的验证并公布脱敏结果，注明支持范围及限制。其他型号仍需单独验证。

## 03 · Windows 程序未进行 Authenticode 签名

- **证据**　v0.3.0 的 `CamQuay.exe` 和 `engine\CamQuayCore.exe` 均未嵌入数字签名。v0.4.0 本机构建的两个程序经 `Get-AuthenticodeSignature` 核对，状态均为 `NotSigned`。
- **影响**　Windows 可能提示发布者未知，企业策略也可能阻止运行。发布页的 SHA-256 可用于核对下载文件完整性，无法证明发布者身份。
- **下一步**　评估代码签名证书、密钥保管和时间戳服务，在正式打包前对两个程序签名。
- **关闭条件**　从正式发布页下载并解压新版本，用 PowerShell 的 `Get-AuthenticodeSignature` 核对两个程序的状态均为 `Valid`，签名者与预期发布者一致，并确认时间戳有效。
