using System.Text.Json;
using System.Text.Json.Nodes;
using CamQuay;

internal static class AcceptanceTests
{
    private const string Token = "0123456789abcdef0123456789abcdef";

    private static JsonObject Export(bool demo = false) =>
        JsonSerializer.SerializeToNode(new
        {
            id = 72, action = "acceptanceExport", payload = new { project = 3, demo, token = Token }
        })!.AsObject();

    private static JsonObject Report(string baseline, bool demo = false) =>
        JsonSerializer.SerializeToNode(new
        {
            id = 71, action = "acceptance", payload = new { project = 3, demo, ids = new[] { 5, 2 }, baseline }
        })!.AsObject();

    private static string NoFile(string action, string format) =>
        throw new Exception("无效请求或未使用文件时不得打开文件对话框");

    private static void Reject(JsonObject message, bool? demo = false)
    {
        try { Request.Parse(message.ToJsonString()).Prepare(NoFile, currentDemo: demo); }
        catch (InvalidDataException) { return; }
        throw new Exception($"错误地接受了验收请求 {message}");
    }

    private static void CheckFile(JsonObject message, bool demo, string path)
    {
        var request = Request.Parse(message.ToJsonString());
        if (request.Prepare((_, _) => null, currentDemo: demo) != null)
            throw new Exception("取消选择文件时不得继续验收或导出");
        var count = 0;
        var line = request.Prepare((action, format) =>
        {
            count++;
            if (action != message["action"]!.GetValue<string>() || format != "xlsx")
                throw new Exception("验收文件对话框类型有误");
            return path;
        }, currentDemo: demo);
        if (count != 1 || !JsonNode.DeepEquals(request.Payload, message["payload"]))
            throw new Exception("原生路径不得回写到页面请求");
        message["payload"]!["path"] = path;
        if (!JsonNode.DeepEquals(JsonNode.Parse(line!), message))
            throw new Exception("验收消息仅应附加原生选定的文件路径");
    }

    private static void RejectFile(JsonObject message, string path)
    {
        var request = Request.Parse(message.ToJsonString());
        try { request.Prepare((_, _) => path, currentDemo: false); }
        catch (InvalidDataException) { return; }
        throw new Exception("错误地接受了无效验收文件格式");
    }

    internal static void Run()
    {
        foreach (var (baseline, demo) in new[] { ("none", false), ("none", true), ("demo", true) })
        {
            var message = Report(baseline, demo);
            var line = Request.Parse(message.ToJsonString()).Prepare(NoFile, currentDemo: demo);
            if (!JsonNode.DeepEquals(JsonNode.Parse(line!), message))
                throw new Exception("验收项目、设备顺序或基准选择丢失");
        }

        Reject(Report("demo"));
        Reject(Report("none", true));
        Reject(Report("none"), true);
        Reject(Report("none"), null);
        var extra = Report("none");
        extra["path"] = "wrong.xlsx";
        Reject(extra);
        foreach (var (key, value) in new (string, JsonNode?)[] {
            ("project", 0), ("project", -1), ("project", "3"), ("project", true), ("demo", 0),
            ("baseline", "unknown"), ("baseline", null), ("baseline", true),
            ("ids", null), ("ids", 2), ("ids", new JsonArray()), ("ids", new JsonArray(5, 2, 5)),
            ("ids", new JsonArray(-1)), ("ids", new JsonArray(1, 0)), ("ids", new JsonArray("2")),
            ("ids", new JsonArray(1, 2.5)), ("ids", new JsonArray(2, null)), ("ids", new JsonArray(true)),
            ("path", "wrong.xlsx"), ("format", "csv"), ("token", "extra")
        })
        {
            var bad = Report("file");
            bad["payload"]![key] = value;
            Reject(bad);
        }

        foreach (var demo in new[] { false, true })
        {
            CheckFile(Report("file", demo), demo, @"C:\验收\设备清单.CSV");
            CheckFile(Report("file", demo), demo, @"C:\验收\清单.xlsx");
            CheckFile(Export(demo), demo, @"C:\验收\验收报告.XLSX");
        }
        RejectFile(Report("file"), "清单.xls");
        RejectFile(Report("file"), "清单.xlsx.txt");
        RejectFile(Export(), "报告.csv");
        RejectFile(Export(), "报告.xlsm");

        Reject(Export(true));
        Reject(Export(), true);
        Reject(Export(), null);
        var attached = Export();
        attached["data"] = "extra";
        Reject(attached);
        foreach (var (key, value) in new (string, JsonNode?)[] {
            ("project", 0), ("project", -1), ("project", "3"), ("demo", 1),
            ("token", null), ("token", true), ("token", Token.ToUpperInvariant()),
            ("token", Token[1..]), ("token", Token + "0"), ("token", new string('g', 32)),
            ("path", "wrong.xlsx"), ("format", "xlsx"), ("ids", new JsonArray(1)),
            ("baseline", "file"), ("data", null)
        })
        {
            var bad = Export();
            bad["payload"]![key] = value;
            Reject(bad);
        }
        Console.WriteLine("Acceptance checks passed.");
    }
}
