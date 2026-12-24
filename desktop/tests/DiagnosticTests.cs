using System.Text.Json;
using CamQuay;

internal static class DiagnosticTests
{
    private static void Check(bool condition, string message)
    {
        if (!condition) throw new Exception(message);
    }

    private static void Reject(Action action)
    {
        try { action(); }
        catch (InvalidDataException) { return; }
        throw new Exception("接受了不合规的自检请求");
    }

    internal static async Task Run(string? package)
    {
        foreach (var action in new[] { "diagnostics", "diagnosticsExport" })
        {
            string Message(string payload, string extra = "") =>
                $$$"""{"id":8,"action":"{{{action}}}","payload":{{{payload}}}{{{extra}}}}""";
            var valid = Request.Parse(Message("{}"));
            Reject(() => valid.Prepare((_, _) => throw new Exception("自检不得传给引擎")));
            Reject(() => Request.Parse(Message("{}", ""","extra":1""")));
            foreach (var payload in new[] { """{"path":"abc.txt"}""", """{"version":"x"}""",
                """{"checks":[]}""", """{"project":1}""", """{"username":"x"}""" })
                Reject(() => Request.Parse(Message(payload)));
        }

        var root = Directory.CreateTempSubdirectory("CamQuay-Checks-").FullName;
        var broken = await Diagnostics.Run(root, Diagnostics.WebError(unchecked((int)0x8000FFFF)));
        Check(broken.Checks.Select(c => c.Key).SequenceEqual(["system", "runtime", "frontend", "webview", "engine"]),
            "自检项顺序或数量不符");
        Check(broken.Checks.Skip(2).All(c => !c.Ok && c.Advice != ""), "缺少文件或 WebView2 初始化失败不应通过");
        Check(!broken.Text().Contains(root) && broken.Text().Contains("0x8000FFFF"), "自检消息泄漏路径或缺少错误码");
        Check(!Diagnostics.WebReady("123.0.456.0\n本机私密内容", false).Detail.Contains("私密内容"),
            "版本字段不能泄漏任意文本");
        string path = Path.Combine(root, "自检.txt");
        Reject(() => broken.Save(path + ".xlsx"));
        broken.Save(path);
        Check(File.ReadAllText(path) == broken.Text(), "导出的内容与当前自检不符");
        try { broken.Save(path); throw new Exception("静默覆盖了现有文件"); }
        catch (IOException) { }
        var web = Directory.CreateDirectory(Path.Combine(root, "web")).FullName;
        var assets = Directory.CreateDirectory(Path.Combine(web, "assets")).FullName;
        var index = Path.Combine(web, "index.html");
        const string page = """<script src="./assets/app.js"></script><link href="./assets/app.css">""";
        File.WriteAllText(index, page);
        File.WriteAllText(Path.Combine(assets, "app.js"), "test");
        Check(!Diagnostics.Frontend(root).Ok, "缺少 CSS 不应通过");
        File.WriteAllText(Path.Combine(assets, "app.css"), "test");
        Check(Diagnostics.Frontend(root).Ok, "完整的本机页面未通过");
        File.WriteAllText(index, page.Replace("app.js", "../app.js"));
        Check(!Diagnostics.Frontend(root).Ok, "不能使用越界的文件名");
        File.WriteAllText(index, "");
        Check(!Diagnostics.Frontend(root).Ok, "空页面不应通过");
        if (package != null)
        {
            var report = await Diagnostics.Run(package, Diagnostics.WebReady("143.0.1.2", true));
            Check(report.Checks.All(c => c.Ok), report.Text());
            Check(!report.Text().Contains("192.0.2.") && !report.Text().Contains("云岭") &&
                !report.Text().Contains("DEMO-") && !report.Text().Contains(package), "报告包含模拟台账或路径");
            using var json = JsonDocument.Parse(JsonSerializer.Serialize(report));
            Check(json.RootElement.GetProperty("checks")[4].GetProperty("ok").GetBoolean(), "自检响应格式错误");
        }
        Console.WriteLine("Diagnostic bridge, report, privacy and resource checks passed.");
    }
}
