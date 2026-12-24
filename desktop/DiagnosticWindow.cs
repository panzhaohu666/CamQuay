using System.Runtime.InteropServices;
using Microsoft.Web.WebView2.Core;

namespace CamQuay;

// A native window stays usable even when the web controller cannot be created.
internal sealed class DiagnosticWindow : Form
{
    private readonly TextBox output = new()
    {
        Multiline = true, ReadOnly = true, Dock = DockStyle.Fill, ScrollBars = ScrollBars.Vertical,
        BackColor = Color.White, BorderStyle = BorderStyle.None, AccessibleName = "运行自检结果",
        Text = "正在检查本地引擎与 WebView2，请稍候…"
    };
    private readonly Button save = new() { Text = "导出报告", AutoSize = true, Enabled = false };
    private readonly bool saveOnly;
    private DiagnosticReport? report;
    internal int ExitCode { get; private set; } = 1;

    internal DiagnosticWindow(bool saveOnly)
    {
        this.saveOnly = saveOnly;
        if (saveOnly)
        {
            ShowInTaskbar = false;
            Opacity = 0;
        }
        Text = "CamQuay 镜港 · 运行自检";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition = FormStartPosition.CenterScreen;
        BackColor = Color.White;
        Font = new Font("Microsoft YaHei UI", 10);
        ClientSize = new Size(640, 480);
        MinimumSize = new Size(420, 320);
        Padding = new Padding(22);
        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Bottom, FlowDirection = FlowDirection.RightToLeft, AutoSize = true
        };
        var close = new Button { Text = "关闭", AutoSize = true };
        close.Click += (_, _) => Close();
        CancelButton = close;
        save.Click += (_, _) =>
        {
            try { Export(this, report!, false); }
            catch (InvalidDataException ex) { MessageBox.Show(this, ex.Message, Text); }
        };
        buttons.Controls.AddRange([close, save]);
        Controls.AddRange([output, buttons]);
        Shown += Check;
    }

    private async void Check(object? sender, EventArgs args)
    {
        var web = await ProbeWebView();
        if (IsDisposed) return;
        report = await Diagnostics.Run(AppContext.BaseDirectory, web);
        if (IsDisposed) return;
        ExitCode = report.Checks.All(c => c.Ok) ? 0 : 1;
        if (saveOnly)
        {
            try { Export(this, report, true); }
            catch (InvalidDataException) { ExitCode = 2; }
            Close();
            return;
        }
        output.Text = report.Text();
        save.Enabled = true;
    }

    private async Task<DiagnosticCheck> ProbeWebView()
    {
        var version = "";
        try
        {
            // Test controller creation, not just runtime discovery. Do not navigate.
            var folder = Directory.CreateTempSubdirectory("CamQuay-WebCheck-").FullName;
            var env = await CoreWebView2Environment.CreateAsync(userDataFolder: folder)
                .WaitAsync(Diagnostics.Timeout);
            if (IsDisposed) return Diagnostics.WebError(unchecked((int)0x80004004));
            version = env.BrowserVersionString;
            var controller = await env.CreateCoreWebView2ControllerAsync(Handle).WaitAsync(Diagnostics.Timeout);
            controller.Close();
            return Diagnostics.WebReady(version, false);
        }
        catch (Exception ex) when (ex is WebView2RuntimeNotFoundException or COMException or IOException or
            UnauthorizedAccessException or DllNotFoundException or InvalidOperationException or TimeoutException or
            BadImageFormatException or ArgumentException or NotSupportedException)
        {
            return Diagnostics.WebError(ex.HResult, version);
        }
    }

    internal static bool? Export(Form owner, DiagnosticReport result, bool unattended)
    {
        string path = Diagnostics.FileName;
        if (!unattended)
        {
            using var dialog = new SaveFileDialog
            {
                Title = "将运行自检另存为新文件", FileName = $"CamQuay-自检-{DateTime.Now:yyyyMMdd-HHmmss}",
                Filter = "纯文本 (*.txt)|*.txt", RestoreDirectory = true, OverwritePrompt = false
            };
            if (dialog.ShowDialog(owner) != DialogResult.OK) return null;
            path = dialog.FileName;
        }
        try { result.Save(path); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or NotSupportedException)
        {
            throw new InvalidDataException("自检报告未保存。请使用新文件名，并检查目录写入权限。");
        }
        return true;
    }
}
