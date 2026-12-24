using System.Text.Json.Nodes;
using CamQuay;

void Check(bool condition, string message)
{
    if (!condition) throw new Exception(message);
}

var key = $"CamQuay-tests-{Guid.NewGuid():N}";
using (var one = Engine.SingleInstance(key))
using (var two = Engine.SingleInstance(key))
{
    Check(one != null && two == null, "同一用户不能同时启动两个实例");
}
using (var next = Engine.SingleInstance(key))
    Check(next != null, "退出后应允许再次启动");

Check(Request.IsLocal("https://camquay.local/assets/app.js"), "本地资源不可用");
foreach (var url in new[] {
    "https://camquay.local.invalid/a", "http://camquay.local/index.html",
    "https://camquay.local:4000/", "https://camquay.local@invalid.example/", "file:///a" })
    Check(!Request.IsLocal(url), $"不应信任 {url}");

foreach (var action in new[] { "import", "template", "export" })
{
    var request = Request.Parse($$$"""{"id":4,"action":"{{{action}}}","payload":{"path":"wrong.xlsx","format":"csv","project":5}}""");
    Check(request.Prepare((_, _) => null) == null, "取消后不得发送请求");
    var line = request.Prepare((operation, format) =>
        operation == action && format == "csv" ? @"C:\示例\清单.csv" : null);
    var result = JsonNode.Parse(line!)!;
    Check(result["payload"]!["path"]!.GetValue<string>() == @"C:\示例\清单.csv", "未采用原生选择路径");
    Check(result["payload"]!["project"]!.GetValue<int>() == 5, "项目编号丢失");
}

var save = Request.Parse("""{"id":1,"action":"save","payload":{"path":"bogus","name":"测试\n设备"}}""");
var output = save.Prepare((_, _) => throw new Exception("普通操作不应弹框"));
Check(!output!.Contains('\n') && !output.Contains("bogus"), "传入了多行记录或任意路径");
Check(JsonNode.Parse(output)!["payload"]!["name"]!.GetValue<string>() == "测试\n设备", "换行或中文损坏");
var rows = Enumerable.Range(1, 1000).Select(i => new { name = $"测试工程项目-{i}", group = new string('楼', 40) });
var bulk = Request.Parse(System.Text.Json.JsonSerializer.Serialize(new { id = 7, action = "save", payload = new { rows } }));
var data = JsonNode.Parse(bulk.Prepare((_, _) => null)!)!;
Check(data["payload"]!["rows"]![999]!["name"]!.GetValue<string>() == "测试工程项目-1000", "千行记录被截断");
foreach (var bad in new[] {
    """{"id":1,"action":"unknown","payload":{}}""",
    """{"id":1,"action":"save","payload":[]}""",
    """{"id":1,"action":"export","action":"state","payload":{}}""",
    """{"id":"a","action":"state","payload":{}}""" })
{
    try { Request.Parse(bad); }
    catch (InvalidDataException) { continue; }
    throw new Exception("接受了无效请求");
}
Console.WriteLine("Bridge checks passed.");

if (args.Length == 1)
{
    var root = Path.GetFullPath(args[0]);
    var temp = Directory.CreateTempSubdirectory("CamQuay-Pipe-");
    using var engine = Engine.Start(root, temp.FullName, demo: true);
    try
    {
        var get = Request.Parse("""{"id":8,"action":"state","payload":{}}""");
        await engine.StandardInput.WriteLineAsync(get.Prepare((_, _) => null));
        var line = await engine.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(15));
        var reply = JsonNode.Parse(line ?? throw new EndOfStreamException())!;
        Check(reply["id"]!.GetValue<int>() == 8 && reply["ok"]!.GetValue<bool>(), "消息管道未返回成功响应");
        Check(reply["data"]!["demo"]!.GetValue<bool>() && reply["data"]!["devices"]!.AsArray().Count == 100,
            "演示模式或设备数量错误");

        // 经真实管道导入千行，检查大于单个管道缓冲区的 UTF-8 数据是否完整。
        var batch = Enumerable.Range(0, 1000).Select(i => new
        {
            name = $"演示园区第{i + 1}台", ip = $"10.8.{i / 250}.{i % 250 + 1}", group = "地下车库"
        });
        var add = Request.Parse(System.Text.Json.JsonSerializer.Serialize(
            new { id = 9, action = "save", payload = new { rows = batch } }));
        await engine.StandardInput.WriteLineAsync(add.Prepare((_, _) => null)).WaitAsync(TimeSpan.FromSeconds(15));
        var updated = await engine.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(15));
        var state = JsonNode.Parse(updated ?? throw new EndOfStreamException())!;
        Check(state["id"]!.GetValue<int>() == 9 && state["ok"]!.GetValue<bool>(), "批量保存失败");
        var devices = state["data"]!["devices"]!.AsArray();
        Check(devices.Count == 1100 && devices.Any(row => row!["name"]!.GetValue<string>() == "演示园区第1000台"),
            "千行数据未能完整写入演示库");
        Check(!File.Exists(Path.Combine(temp.FullName, "data.sqlite3")), "演示模式意外打开本地数据库");
        engine.StandardInput.Close();
        Check(engine.WaitForExit(5000) && engine.ExitCode == 0, "引擎未在管道关闭后正常退出");
    }
    finally
    {
        if (!engine.HasExited) engine.Kill(entireProcessTree: true);
    }
    Console.WriteLine("Packaged engine pipe checks passed.");
}
