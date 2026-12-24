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
    private readonly bool demo;
    private readonly bool smoke;
    private Process? engine;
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
            Failure("未找到 Microsoft Edge WebView2 运行时，请安装后再试。");
        }
        catch (Exception ex)
        {
            Failure(smoke ? ex.ToString() : $"启动失败。{ex.Message}");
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
        core.NavigationStarting += (_, e) => e.Cancel = e.Uri != Request.Entry;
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
            var line = request.Prepare(ChooseFile, PromptLogin);
            if (line is null)
            {
                Reply(new { id = request.Id, ok = true, data = (object?)null });
                return;
            }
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
        catch (Exception ex)
        {
            Failure(request?.Action == "login" ? "授权读取中断，请重新启动 CamQuay。" : $"请求失败。{ex.Message}");
        }
    }

    private void Reply(object reply)
    {
        if (!stopping) view.CoreWebView2.PostWebMessageAsJson(JsonSerializer.Serialize(reply));
    }

    private string? ChooseFile(string action, string format)
    {
        using FileDialog dialog = action == "import"
            ? new OpenFileDialog { Title = "导入设备清单", CheckFileExists = true }
            : new SaveFileDialog
            {
                Title = action == "template" ? "保存导入模板" : "导出交付报告",
                FileName = action == "template" ? "CamQuay-设备模板" : $"交付报告-{DateTime.Now:yyyyMMdd-HHmm}",
                OverwritePrompt = true
            };
        dialog.Filter = "Excel 工作簿 (*.xlsx)|*.xlsx|CSV 文件 (*.csv)|*.csv";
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
            while (timer.Elapsed.TotalSeconds < 45);
            throw new TimeoutException($"等待{description}超时。");
        }

        async Task Capture(string file)
        {
            await Task.Delay(350);
            using var png = File.Open(file, FileMode.CreateNew, FileAccess.Write);
            await view.CoreWebView2.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, png);
        }

        await WaitFor("""!!document.querySelector('[data-ready="true"] button[data-login]')""", "演示台账");
        await Capture("CamQuay-inventory.png");
        await view.CoreWebView2.ExecuteScriptAsync("document.querySelector('button[data-login]').click()");
        await WaitFor("!!document.querySelector('dialog[open] [data-login-dialog]')", "演示登录预览");
        await Capture("CamQuay-preview.png");
        // 只点击明确标记为模拟操作的按钮，不调用原生账号窗口。
        await view.CoreWebView2.ExecuteScriptAsync(
            "document.querySelector('dialog[open] button[data-login-confirm][data-simulate]')?.click()");
        await WaitFor("""!!document.querySelector('dialog[open] [data-login-result][data-status="online"]')""",
            "演示登录读取成功");
        File.WriteAllText("smoke.txt", "OK: demo inventory, login preview and simulated read");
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
