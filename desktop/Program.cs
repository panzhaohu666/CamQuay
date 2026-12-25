using System.Diagnostics;
using System.Text.Json;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

namespace CamQuay;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        if (args.Contains("--diagnose"))
        {
            using var diagnostics = new DiagnosticWindow(args.Contains("--save-report"));
            Application.Run(diagnostics);
            return diagnostics.ExitCode;
        }
        bool smoke = args.Contains("--smoke-test");
        using var instance = smoke ? null : Engine.SingleInstance("CamQuay-LocalData");
        if (!smoke && instance == null)
        {
            MessageBox.Show("CamQuay 已在运行，请切换到现有窗口。", "CamQuay 镜港");
            return 0;
        }
        using var window = new MainWindow(args.Contains("--demo"), smoke);
        Application.Run(window);
        return window.ExitCode;
    }
}

internal sealed class MainWindow : Form
{
    private readonly WebView2 view = new() { Dock = DockStyle.Fill, AllowExternalDrop = false };
    private readonly SemaphoreSlim input = new(1);
    private readonly PreviewHost previews = new();
    private bool demo;
    private long? modeRequest;
    private readonly bool smoke;
    private Process? engine;
    private DiagnosticReport? diagnostics;
    private bool diagnosing;
    private bool stopping;
    internal int ExitCode { get; private set; }

    public MainWindow(bool demo, bool smoke)
    {
        this.demo = demo || smoke;
        this.smoke = smoke;
        ExitCode = smoke ? 1 : 0;
        Text = "CamQuay 镜港 · 安防交付助手";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.None;
        var available = Screen.FromPoint(Cursor.Position).WorkingArea.Size;
        Size Fit(int width, int height) => new(
            Math.Min(available.Width, LogicalToDeviceUnits(width)),
            Math.Min(available.Height, LogicalToDeviceUnits(height)));
        MinimumSize = Fit(1060, 700);
        Size = Fit(1360, 850);
        Controls.Add(view);
        Shown += Start;
    }

    private async void Start(object? sender, EventArgs args)
    {
        try
        {
            var root = AppContext.BaseDirectory;
            var web = Path.Combine(root, "web");
            if (!File.Exists(Path.Combine(web, "index.html")))
                throw new FileNotFoundException("缺少 web/index.html，请完整解压应用。");

            var folder = smoke ? Directory.CreateTempSubdirectory("CamQuay-").FullName
                : Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CamQuay");
            Directory.CreateDirectory(folder);
            var env = await CoreWebView2Environment.CreateAsync(userDataFolder: Path.Combine(folder, "WebView2"));
            if (stopping) return;
            await view.EnsureCoreWebView2Async(env);
            if (stopping) return;
            ConfigureView(env, web);
            engine = Engine.Start(root, folder, demo);
            _ = ReadReplies(engine);
            view.CoreWebView2.Navigate(Request.Entry);
            if (smoke) await CaptureDemo();
        }
        catch (WebView2RuntimeNotFoundException)
        {
            Failure("未找到 Microsoft Edge WebView2 运行时，请安装后再试。\n可运行 CamQuay.exe --diagnose 查看自检结果。");
        }
        catch (Exception ex)
        {
            Failure(smoke ? ex.ToString() : $"启动失败（0x{ex.HResult:X8}）。{ex.Message}\n可运行 CamQuay.exe --diagnose 查看自检结果。");
        }
    }

    private void ConfigureView(CoreWebView2Environment env, string folder)
    {
        var core = view.CoreWebView2;
        var settings = core.Settings;
        settings.AreDefaultContextMenusEnabled = false;
        settings.AreDevToolsEnabled = false;
        settings.AreHostObjectsAllowed = false;
        settings.AreBrowserAcceleratorKeysEnabled = false;
        settings.IsGeneralAutofillEnabled = false;
        settings.IsPasswordAutosaveEnabled = false;
        settings.IsStatusBarEnabled = false;
        core.SetVirtualHostNameToFolderMapping(Request.Host, folder, CoreWebView2HostResourceAccessKind.Deny);
        core.NavigationStarting += (_, e) =>
        {
            e.Cancel = e.Uri != Request.Entry;
            if (!e.Cancel) previews.Dispose();
        };
        core.FrameNavigationStarting += (_, e) => e.Cancel = true;
        core.NewWindowRequested += (_, e) => e.Handled = true;
        core.DownloadStarting += (_, e) => e.Cancel = true;
        core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
        core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All,
            CoreWebView2WebResourceRequestSourceKinds.All);
        core.WebResourceRequested += (_, e) =>
        {
            if (!Request.IsLocal(e.Request.Uri))
                e.Response = env.CreateWebResourceResponse(null, 403, "Forbidden", "");
        };
        core.WebMessageReceived += (_, e) =>
        {
            if (stopping || e.Source != Request.Entry) return;
            var message = e.WebMessageAsJson;
            // 在 WebView2 的事件回调返回后再打开模态文件对话框。
            BeginInvoke(() => SendRequest(message));
        };
    }

    private async Task ReadReplies(Process process)
    {
        try
        {
            while (await process.StandardOutput.ReadLineAsync() is { } line)
            {
                if (stopping) return;
                // 预览只允许使用本地引擎已确认的项目与设备地址。
                using (var response = JsonDocument.Parse(line))
                {
                    var reply = response.RootElement;
                    if (reply.TryGetProperty("ok", out var ok))
                    {
                        if (ok.GetBoolean() && reply.TryGetProperty("data", out var data) &&
                            data.ValueKind == JsonValueKind.Object)
                        {
                            // Verified IP changes and brand rule updates include a fresh inventory.
                            var state = data.TryGetProperty("snapshot", out var snapshot) ? snapshot : data;
                            if (state.ValueKind == JsonValueKind.Object && state.TryGetProperty("devices", out var devices)
                                && devices.ValueKind == JsonValueKind.Array)
                            {
                                demo = state.GetProperty("demo").GetBoolean();
                                previews.Update(state);
                            }
                        }
                        if (modeRequest.HasValue && reply.GetProperty("id").GetInt64() == modeRequest)
                            modeRequest = null;
                    }
                }
                view.CoreWebView2.PostWebMessageAsJson(line);
            }
            Failure("设备引擎已退出，请重新启动 CamQuay。");
        }
        catch (Exception ex)
        {
            Failure($"设备引擎通信中断。{ex.Message}");
        }
    }

    private async void SendRequest(string message)
    {
        if (stopping) return;
        Request? request = null;
        try
        {
            request = Request.Parse(message);
            if (request.IsDiagnostic)
            {
                if (diagnosing) throw new InvalidDataException("请等待本轮自检完成。");
                diagnosing = true;
                try
                {
                    object? result;
                    if (request.Action == "diagnostics")
                    {
                        diagnostics = null;
                        var web = Diagnostics.WebReady(view.CoreWebView2.Environment.BrowserVersionString, true);
                        diagnostics = await Diagnostics.Run(AppContext.BaseDirectory, web);
                        result = diagnostics;
                    }
                    else
                    {
                        if (diagnostics == null) throw new InvalidDataException("请先完成运行自检。");
                        result = DiagnosticWindow.Export(this, diagnostics, smoke);
                    }
                    Reply(new { id = request.Id, ok = true, data = result });
                }
                finally { diagnosing = false; }
                return;
            }
            if (request.IsPreview)
            {
                if (modeRequest.HasValue && request.Action != "previewClose")
                    throw new InvalidDataException("正在切换项目，请稍后重试。");
                var result = await previews.Handle(request, this, demo, smoke);
                Reply(new { id = request.Id, ok = true, data = result });
                return;
            }
            if (smoke && request.Action == "demo")
                throw new InvalidDataException("自动验证仅限演示模式。");
            if (modeRequest.HasValue)
                throw new InvalidDataException("正在切换运行模式，请稍后重试。");
            if (request.Action == "interfaces")
            {
                Reply(new { id = request.Id, ok = true, data = request.Interfaces(demo) });
                return;
            }
            var line = request switch
            {
                { IsNetwork: true } => request.PrepareNetwork(previews.Inventory, demo, PromptNetwork),
                { IsConfig: true } => request.PrepareConfig(previews.Inventory, demo, PromptConfig),
                _ => request.Prepare(ChooseFile, PromptLogin, demo)
            };
            if (line is null)
            {
                Reply(new { id = request.Id, ok = true, data = (object?)null });
                return;
            }
            if (request.Action == "demo") modeRequest = request.Id;
            if (request.Action is "demo" or "project" ||
                (request.Action == "state" && request.Payload.ContainsKey("project"))) previews.Dispose();
            await input.WaitAsync();
            try
            {
                if (!stopping) await engine!.StandardInput.WriteLineAsync(line);
            }
            finally
            {
                line = null;
                input.Release();
            }
        }
        catch (InvalidDataException ex) when (request != null)
        {
            Reply(new { id = request.Id, ok = false, error = ex.Message });
        }
        catch (Exception ex) when (request?.IsPreview == true &&
            ex is OperationCanceledException or IOException or UnauthorizedAccessException or
                  System.Runtime.InteropServices.ExternalException or HttpRequestException or ObjectDisposedException)
        {
            var messageText = request.Action == "captureFrame" ? "截图无法保存，请检查文件和目录权限。" : "预览已中断，请检查连接并重新播放。";
            Reply(new { id = request.Id, ok = false, error = messageText });
        }
        catch (Exception ex)
        {
            Failure(request?.IsNetwork == true ? "网络配置中断，请人工核对新旧地址和台账，勿直接重试。" :
                request?.IsConfig == true ? "配置通信中断，请人工核对设备状态后再试。" :
                request?.Action == "login" ? "授权读取中断，请重新启动 CamQuay。" : $"请求失败。{ex.Message}");
        }
    }

    private void Reply(object reply)
    {
        if (!stopping) view.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(reply));
    }

    private string? ChooseFile(string action, string format)
    {
        if (smoke)
        {
            string testFile = action == "storageExport" ? "CamQuay-storage.xlsx" : "CamQuay-acceptance.xlsx";
            return (action is "acceptanceExport" or "storageExport") && demo && !File.Exists(testFile)
                ? Path.GetFullPath(testFile) : null;
        }
        if (action is "backup" or "verifyBackup")
        {
            if (demo) throw new InvalidDataException("演示模式不访问正式项目库。");
            using FileDialog backup = action == "verifyBackup"
                ? new OpenFileDialog { Title = "只读校验项目库备份", CheckFileExists = true }
                : new SaveFileDialog
                {
                    Title = "备份所有项目到新文件", FileName = $"镜港项目库-{DateTime.Now:yyyyMMdd-HHmmss}",
                    OverwritePrompt = false
                };
            backup.Filter = "镜港项目库备份 (*.sqlite3)|*.sqlite3";
            backup.RestoreDirectory = true;
            return backup.ShowDialog(this) == DialogResult.OK ? backup.FileName : null;
        }
        var acceptance = action == "acceptanceExport";
        var storage = action == "storageExport";
        using FileDialog dialog = action is "import" or "acceptance"
            ? new OpenFileDialog
            {
                Title = action == "acceptance" ? "选择基准台账" : "导入设备清单",
                CheckFileExists = true
            }
            : new SaveFileDialog
            {
                Title = storage ? "导出容量估算" : acceptance ? "导出验收报告" : action == "template" ? "保存导入模板" : "导出交付报告",
                FileName = storage ? $"容量估算-{DateTime.Now:yyyyMMdd-HHmmss}" :
                    acceptance ? $"验收报告-{DateTime.Now:yyyyMMdd-HHmmss}" :
                    action == "template" ? "CamQuay-设备模板" : $"交付报告-{DateTime.Now:yyyyMMdd-HHmm}",
                OverwritePrompt = true
            };
        dialog.Filter = acceptance || storage ? "Excel 工作簿 (*.xlsx)|*.xlsx" :
            "Excel 工作簿 (*.xlsx)|*.xlsx|CSV 文件 (*.csv)|*.csv";
        dialog.FilterIndex = format == "csv" ? 2 : 1;
        dialog.RestoreDirectory = true;
        return dialog.ShowDialog(this) == DialogResult.OK ? dialog.FileName : null;
    }

    private (string Username, string Password)? PromptLogin(string ip, int port)
    {
        if (smoke || stopping) return null;
        using var dialog = new LoginDialog(ip, port);
        return dialog.Prompt(this);
    }

    private (string Username, string Password)? PromptConfig(PreviewTarget target, string kind, string value, bool apply)
    {
        if (smoke || stopping) return null;
        using var dialog = new LoginDialog(target, kind, value, apply);
        return dialog.Prompt(this);
    }

    private (string Username, string Password)? PromptNetwork(PreviewTarget target, string next, int prefix, bool apply)
    {
        if (smoke || stopping) return null;
        using var dialog = new LoginDialog(target, next, prefix, apply);
        return dialog.Prompt(this);
    }

    private async Task CaptureDemo()
    {
        var timer = Stopwatch.StartNew();
        async Task WaitFor(string expression, string description)
        {
            do
            {
                await Task.Delay(150);
                if (stopping) throw new OperationCanceledException();
                if (await view.CoreWebView2.ExecuteScriptAsync(expression) == "true") return;
            }
            while (timer.Elapsed.TotalSeconds < 55);
            throw new TimeoutException($"等待{description}超时。");
        }

        async Task Capture(string file)
        {
            await Task.Delay(350);
            using var png = File.Open(file, FileMode.CreateNew, FileAccess.Write);
            await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, png);
        }

        async Task Click(string selector, string description)
        {
            var target = $"document.querySelector('{selector}:not(:disabled)')";
            await WaitFor($"!!{target}", description);
            await view.CoreWebView2.ExecuteScriptAsync($"{target}.click()");
        }

        await WaitFor("""!!document.querySelector('[data-ready="true"] button[data-login]')""", "演示台账");
        await Capture("CamQuay-inventory.png");
        await Click("button[data-login]", "演示登录预览");
        await Click("dialog[open] button[data-login-confirm][data-simulate]", "模拟读取");
        await WaitFor("""!!document.querySelector('dialog[open] [data-login-result][data-status="online"]')""",
            "演示登录读取成功");
        await Click("button[data-finish-login]", "关闭登录结果");
        await Click("button[data-nav-discover]", "设备发现");
        await WaitFor("document.querySelector('select[data-adapter]')?.value === '192.0.2.1'", "模拟网卡");
        await Click("input[data-confirm-discovery]", "确认演示发现");
        await Click("button[data-discover]", "开始演示发现");
        await WaitFor("!!document.querySelector('tr[data-discovery-result]')", "模拟设备列表");
        await Capture("CamQuay-discovery.png");
        await Click("button[data-custom-ranges]", "自定义 IP 段");
        await Click("button[data-add-range]", "添加第二个 IP 段");
        await WaitFor("document.querySelectorAll('.ranges select').length === 2", "两段模拟网卡");
        await view.CoreWebView2.ExecuteScriptAsync("""
            (() => {
                const second = document.querySelectorAll('.ranges select')[1];
                second.value = '198.51.100.1';
                second.dispatchEvent(new Event('change', { bubbles: true }));
                const values = ['192.0.2.150', '192.0.2.151', '198.51.100.11', '198.51.100.11'];
                document.querySelectorAll('.ranges input').forEach((field, i) => {
                    field.value = values[i];
                    field.dispatchEvent(new Event('input', { bubbles: true }));
                });
            })()
            """);
        await Click("input[data-confirm-discovery]:not(:checked)", "确认两张模拟网卡的范围");
        await Click("button[data-discover]", "按自定义 IP 段模拟发现");
        await WaitFor("""
            Array.from(document.querySelectorAll('tr[data-discovery-result] td:first-child'),
                c => c.textContent.trim()).join(',') === '192.0.2.150,192.0.2.151,198.51.100.11'
            """, "只显示两个指定范围内的三台设备");
        await Capture("CamQuay-preview.png");
        await Click("button[data-nav-inventory]", "返回台账");
        await Click("input[data-page-select]", "勾选本页设备");
        await Click("button[data-nav-monitor]", "打开监测工作台");
        await Click("button[data-start-monitor]", "预览监测名单");
        await Click("dialog[open] button[data-confirm-monitor]", "启动模拟监测");
        await WaitFor("!!document.querySelector('[data-monitor-results]')", "首轮监测结果");
        var sidebarFits = await view.CoreWebView2.ExecuteScriptAsync("""
            (() => {
                const aside = document.querySelector('aside');
                const subtitle = aside.querySelector('.brand small');
                return aside.scrollWidth <= aside.clientWidth &&
                       subtitle.offsetHeight <= 2 * parseFloat(getComputedStyle(subtitle).fontSize);
            })()
            """);
        if (sidebarFits != "true") throw new InvalidOperationException("监测工作台侧栏内容超出可用宽度。");
        await Capture("CamQuay-monitor.png");
        await Click("button[data-stop-monitor]", "停止监测");
        await Click("button[data-nav-inventory]", "查看监测后的台账");
        await Click("button[data-manage-groups]", "管理分组");
        await WaitFor("!!document.querySelector('dialog[open] input[data-group-destination]')", "目标分组");
        await view.CoreWebView2.ExecuteScriptAsync("""
            (() => {
                const input = document.querySelector('input[data-group-destination]');
                input.value = '验证新分组';
                input.dispatchEvent(new Event('input', { bubbles: true }));
            })()
            """);
        await Click("dialog[open] .actions button.primary", "确认整组改名");
        await WaitFor("""!!document.querySelector('td[title="验证新分组"]')""", "检查更新后的分组");
        await Click("button[data-nav-video]", "打开视频预览");
        await WaitFor("document.querySelectorAll('[data-live-frame]').length === 4", "四路演示画面");
        await Capture("CamQuay-video.png");
        await Click("button[data-tile-3]", "选择第三路");
        await Click("button[data-single]", "单画面");
        await Click("button[data-stream]", "切换辅码流");
        await WaitFor("document.querySelectorAll('[data-live-frame]').length === 1 && document.querySelector('[data-tile-3] canvas').width === 480", "第三路辅码流");
        await Click("button[data-capture]", "本地演示截图");
        await WaitFor("!!document.querySelector('[data-saved]')", "截图保存");
        using (var image = Image.FromFile("CamQuay-frame.jpg"))
            if (image.Width != 480 || image.Height != 270)
                throw new InvalidDataException("截图与选中画面的分辨率不符。");
        await Click("button[data-stop-video]", "停止预览");
        await WaitFor("!document.querySelector('[data-live-frame]')", "释放预览");
        await Click("button[data-nav-inventory]", "返回台账选择配置设备");
        await WaitFor("document.querySelectorAll('input[data-select-device]').length >= 3", "可配置的演示设备");
        for (int row = 1; row <= 3; row++)
            await Click($"tbody tr:nth-child({row}) input[data-select-device]:not(:checked)", $"勾选第 {row} 台设备");
        await WaitFor("document.querySelectorAll('input[data-select-device]:checked').length === 3", "三台演示设备");
        await Click("button[data-nav-config]", "批量配置");
        await Click("button[data-inspect-config]", "只读预检");
        await Click("button[data-apply-config]", "核对配置计划");
        await Click("dialog[open] button[data-confirm-config]", "确认模拟写入");
        await WaitFor("document.querySelectorAll('[data-config-verified] tbody tr').length === 3", "三台设备模拟回读");
        await Capture("CamQuay-config.png");
        await Click("button[data-nav-inventory]", "返回台账选择单台设备");
        for (int row = 3; row >= 2; row--)
            await Click($"tbody tr:nth-child({row}) input[data-select-device]:checked", $"取消勾选第 {row} 台设备");
        await Click("button[data-nav-plan]", "网络配置");
        await Click("button[data-plan]", "地址规划");
        await Click("button[data-network-inspect]", "模拟网络预检");
        await Click("button[data-network-apply]", "核对新旧地址");
        await Click("dialog[open] button[data-network-confirm]", "模拟更改地址");
        await WaitFor("!!document.querySelector('[data-network-verified]')", "新地址回读");
        await Capture("CamQuay-network.png");
        await Click("button[data-nav-inventory]", "核对更新后的台账");
        await WaitFor("document.querySelector('tbody tr:first-child .mono')?.textContent.trim() === '192.0.2.150'", "台账同步至验证后的地址");
        await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('input[data-select-device]:checked')?.click()");
        await WaitFor("!document.querySelector('input[data-select-device]:checked')", "恢复全项目范围");
        await Click("button[data-nav-report]", "智能交付");
        await WaitFor("!!document.querySelector('[data-acceptance-ready]')", "健康检查");
        await Click("button[data-demo-baseline]", "载入演示基准");
        await WaitFor("!!document.querySelector('[data-baseline-demo]')", "配置对比");
        await Capture("CamQuay-acceptance.png");
        await Click("button[data-export-acceptance]", "导出演示验收报告");
        await WaitFor("!!document.querySelector('[data-acceptance-exported]')", "验收报告已保存");
        using (var book = System.IO.Compression.ZipFile.OpenRead("CamQuay-acceptance.xlsx"))
            for (int i = 1; i <= 3; i++)
                if (book.GetEntry($"xl/worksheets/sheet{i}.xml") is not { Length: > 512 })
                    throw new InvalidDataException("验收报告缺少工作表。");
        await Click("button[data-nav-storage]", "录像存储");
        await WaitFor("!!document.querySelector('[data-storage-ready] [data-storage-disks=\"13\"]')", "100 台 30 天容量");
        await Capture("CamQuay-storage.png");
        await Click("button[data-theme-toggle]", "切换到深色主题");
        await WaitFor("document.documentElement.classList.contains('dark') && getComputedStyle(document.documentElement).colorScheme.includes('dark')", "深色主题生效");
        await Capture("CamQuay-dark.png");
        await Click("button[data-theme-toggle]", "切换回浅色主题");
        await WaitFor("!document.documentElement.classList.contains('dark')", "恢复浅色主题");
        await view.CoreWebView2.ExecuteScriptAsync("""
            (() => {
                const input = document.querySelector('input[data-storage-days]');
                input.value = '45';
                input.dispatchEvent(new Event('input', { bubbles: true }));
            })()
            """);
        await WaitFor("!!document.querySelector('button[data-export-storage]:disabled')", "参数修改后阻止旧结果导出");
        await Click("button[data-recalculate-storage]", "重新计算");
        await WaitFor("!!document.querySelector('[data-storage-ready][data-storage-days-result=\"45\"] [data-storage-disks=\"19\"]')", "100 台 45 天容量");
        await Click("button[data-export-storage]", "导出容量估算");
        await WaitFor("!!document.querySelector('[data-storage-exported]')", "容量估算已保存");
        using (var book = System.IO.Compression.ZipFile.OpenRead("CamQuay-storage.xlsx"))
            for (int i = 1; i <= 2; i++)
                if (book.GetEntry($"xl/worksheets/sheet{i}.xml") is not { Length: > 512 })
                    throw new InvalidDataException("容量估算缺少工作表。");
        await Click("button[data-nav-adapters]", "品牌适配");
        await WaitFor("!!document.querySelector('[data-adapters-ready][data-adapter-count=\"100\"]')", "演示品牌列表");
        await Capture("CamQuay-adapters.png");
        const string toggle = "button[data-toggle-adapter=hikvision]";
        await Click(toggle + "[aria-checked=true]", "停用海康威视规则");
        await WaitFor("!!document.querySelector('[data-adapters-ready] button[data-toggle-adapter=hikvision][aria-checked=false]')", "品牌规则已停用");
        await Click(toggle, "启用海康威视规则");
        await WaitFor("!!document.querySelector('[data-adapters-ready] button[data-toggle-adapter=hikvision][aria-checked=true]')", "品牌规则已启用");
        await Click("button[data-filter-adapter=hikvision]", "筛选海康威视演示设备");
        await WaitFor("!!document.querySelector('[data-adapters-ready][data-adapter-count=\"25\"]')", "核对品牌筛选数量");
        await Click("button[data-select-adapters]", "勾选筛选结果并返回台账");
        await WaitFor("!!document.querySelector('tbody tr:first-child input[data-select-device]:checked')", "台账已勾选对应设备");
        await Click("button[data-nav-diagnostics]", "打开运行自检");
        await WaitFor("!!document.querySelector('[data-diagnostics-ready]')", "运行自检");
        await Click("button[data-retry-diagnostics]", "重新自检");
        await WaitFor("!!document.querySelector('[data-diagnostics-ready][data-diagnostics-round=\"2\"]')", "第二次自检");
        await WaitFor("document.querySelectorAll('[data-diagnostic-ok=true]').length === 5", "五项自检通过");
        await Capture("CamQuay-diagnostics.png");
        await Click("button[data-export-diagnostics]", "导出自检报告");
        await WaitFor("!!document.querySelector('[data-diagnostics-exported]')", "检查自检报告");
        if (diagnostics == null || File.ReadAllText(Diagnostics.FileName) != diagnostics.Text())
            throw new InvalidDataException("自检报告内容不一致。");
        File.WriteAllText("smoke.txt", "OK: inventory, login, discovery, custom IP ranges on two demo adapters, monitoring, groups, four demo feeds, single view, substream, JPEG capture and stop, config readback, IP planning and verified change, inventory sync, health review, baseline comparison, three-sheet acceptance workbook, storage calculation, theme switching, two-sheet storage workbook, brand rules, toggle, filter and inventory selection, five diagnostics, retry and text export");
        ExitCode = 0;
        Close();
    }

    private void Failure(string message)
    {
        if (stopping) return;
        stopping = true;
        ExitCode = 1;
        if (smoke) File.WriteAllText("smoke.txt", message);
        else MessageBox.Show(this, message, Text, MessageBoxButtons.OK, MessageBoxIcon.Error);
        Close();
    }

    protected override void OnFormClosed(FormClosedEventArgs e)
    {
        stopping = true;
        previews.Dispose();
        if (engine is not null)
        {
            if (!engine.HasExited)
            {
                try { engine.StandardInput.Close(); }
                catch (IOException) when (engine.HasExited) { }
                if (!engine.WaitForExit(1800)) engine.Kill(entireProcessTree: true);
            }
            engine.Dispose();
        }
        base.OnFormClosed(e);
    }
}
