using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace CamQuay;

internal sealed record DiagnosticCheck(
    [property: JsonPropertyName("key")] string Key,
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("ok")] bool Ok,
    [property: JsonPropertyName("detail")] string Detail,
    [property: JsonPropertyName("advice")] string Advice = "");

internal sealed record DiagnosticReport(
    [property: JsonPropertyName("version")] string Version,
    [property: JsonPropertyName("checks")] DiagnosticCheck[] Checks)
{
    internal string Text()
    {
        var text = new StringBuilder($"CamQuay 镜港 v{Version} · 运行自检\r\n");
        text.AppendLine("仅检查本机运行环境，未读取正式台账或连接现场设备。");
        foreach (var item in Checks)
        {
            text.AppendLine().AppendLine($"[{(item.Ok ? "通过" : "需处理")}] {item.Name} · {item.Detail}");
            if (item.Advice != "") text.AppendLine(item.Advice);
        }
        return text.ToString();
    }

    internal void Save(string path)
    {
        if (!Path.GetExtension(path).Equals(".txt", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("请选择新的 .txt 文件。");
        using var file = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None);
        using var writer = new StreamWriter(file, new UTF8Encoding(true));
        writer.Write(Text());
    }
}

internal static class Diagnostics
{
    internal const string FileName = "CamQuay-diagnostics.txt";
    internal static readonly TimeSpan Timeout = TimeSpan.FromSeconds(15);

    internal static async Task<DiagnosticReport> Run(string root, DiagnosticCheck web)
    {
        var arch = RuntimeInformation.ProcessArchitecture;
        bool supported = OperatingSystem.IsWindowsVersionAtLeast(10) && arch == Architecture.X64;
        var version = typeof(Diagnostics).Assembly.GetName().Version!.ToString(3);
        return new(version, [
            new("system", "操作系统", supported, $"Windows {Environment.OSVersion.Version.ToString(3)} · {arch}",
                supported ? "" : "请使用 Windows 10 或更高版本的 x64 系统。"),
            new("runtime", ".NET 桌面运行时", true, $".NET {Environment.Version} · 已加载"),
            Frontend(root),
            web,
            await CheckEngine(root)
        ]);
    }

    // Check the two local entry assets referenced by the production Vite build.
    internal static DiagnosticCheck Frontend(string root)
    {
        const string advice = "请将完整发布包解压到新目录，或核对安装文件。";
        try
        {
            var web = Path.Combine(root, "web");
            var index = Path.Combine(web, "index.html");
            if (new FileInfo(index).Length is > 0 and < 65536)
            {
                var html = File.ReadAllText(index);
                bool Asset(string attribute, string ext)
                {
                    var match = Regex.Match(html, attribute + "=\"\\./assets/([a-zA-Z0-9_-]+\\." + ext + ")\"");
                    return match.Success && new FileInfo(Path.Combine(web, "assets", match.Groups[1].Value)).Length > 0;
                }
                if (Asset("src", "js") && Asset("href", "css"))
                    return new("frontend", "界面资源", true, "入口页面、脚本与样式文件均存在");
            }
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            return new("frontend", "界面资源", false, "无法读取页面、脚本或样式文件", advice);
        }
        return new("frontend", "界面资源", false, "入口页面或资源引用异常", advice);
    }

    private static string WebVersion(string version) =>
        Version.TryParse(version.Split(' ')[0], out var number) ? $"{number} · " : "";

    internal static DiagnosticCheck WebReady(string version, bool loaded) =>
        new("webview", "WebView2", true, WebVersion(version) + (loaded ? "界面已加载" : "空白控制器创建成功"));

    internal static DiagnosticCheck WebError(int code, string version = "") =>
        new("webview", "WebView2", false, WebVersion(version) + $"初始化未完成 · 0x{code:X8}",
            code == unchecked((int)0x8000FFFF)
                ? "请在普通 Windows 桌面复测，核对 WebView2 运行时与当前用户的目录权限。"
                : "请核对 WebView2 运行时是否已安装，检查临时目录权限并在普通桌面复测。");

    private static async Task<DiagnosticCheck> CheckEngine(string root)
    {
        const string advice = "请检查是否完整解压、程序能否运行，并核对系统拦截记录。";
        static DiagnosticCheck Fail(string detail) => new("engine", "本地引擎", false, detail, advice);
        try
        {
            // An independent in-memory demo. Never pass the actual project directory.
            var folder = Path.Combine(Path.GetTempPath(), $"CamQuay-Probe-{Guid.NewGuid():N}");
            using var engine = Engine.Start(root, folder, demo: true);
            using var limit = new CancellationTokenSource(Timeout);
            try
            {
                const string message = """{"id":1,"action":"group","payload":{"ids":[1],"group":"SELF-CHECK"}}""";
                await engine.StandardInput.WriteLineAsync(message.AsMemory(), limit.Token);
                engine.StandardInput.Close();
                var line = await engine.StandardOutput.ReadLineAsync(limit.Token);
                await engine.WaitForExitAsync(limit.Token);
                if (engine.ExitCode != 0 || line == null)
                    return Fail("引擎未正常响应");
                using var reply = JsonDocument.Parse(line);
                var result = reply.RootElement;
                var data = result.GetProperty("data");
                var devices = data.GetProperty("devices");
                if (result.GetProperty("id").GetInt32() != 1 || !result.GetProperty("ok").GetBoolean() ||
                    !data.GetProperty("demo").GetBoolean() || devices.GetArrayLength() != 100 ||
                    devices[0].GetProperty("group").GetString() != "SELF-CHECK")
                    return Fail("引擎演示数据回读不一致");
                return new("engine", "本地引擎", true, "100 台模拟设备 · 独立引擎读写正常");
            }
            finally
            {
                if (!engine.HasExited) engine.Kill(entireProcessTree: true);
            }
        }
        catch (OperationCanceledException) { return Fail("引擎在 15 秒内未响应"); }
        catch (FileNotFoundException) { return Fail("找不到引擎程序"); }
        catch (Exception ex) when (ex is Win32Exception or IOException or UnauthorizedAccessException)
        {
            return Fail($"引擎启动或通信失败 · 0x{ex.HResult:X8}");
        }
        catch (Exception ex) when (ex is JsonException or InvalidOperationException or KeyNotFoundException or FormatException)
        {
            return Fail("未收到有效的演示响应");
        }
    }
}
