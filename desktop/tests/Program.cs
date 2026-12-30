using System.Text.Json.Nodes;
using CamQuay;

void Check(bool condition, string message)
{
    if (!condition) throw new Exception(message);
}

PreviewTests.Run();
ConfigTests.Run();
NetworkTests.Run();
AcceptanceTests.Run();
AdapterTests.Run();
DeliveryTests.Run();
await DiagnosticTests.Run(args.Length == 1 ? Path.GetFullPath(args[0]) : null);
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
    """{"id":1,"action":"demo","payload":{"enabled":true}}""",
    """{"id":1,"action":"demo","payload":{"enabled":false}}""",
    """{"id":1,"action":"unknown","payload":{}}""",
    """{"id":1,"action":"save","payload":[]}""",
    """{"id":1,"action":"export","action":"state","payload":{}}""",
    """{"id":"a","action":"state","payload":{}}""" })
{
    try { Request.Parse(bad); }
    catch (InvalidDataException) { continue; }
    throw new Exception("接受了无效请求");
}
string Login(bool demo, bool https) => System.Text.Json.JsonSerializer.Serialize(new {
    id = 11, action = "login",
    payload = new { project = 2, device = 1, ip = "192.0.2.11", port = 443, https, demo, confirmed = true }
});
var simulated = Request.Parse(Login(true, false));
var preview = JsonNode.Parse(simulated.Prepare((_, _) => throw new Exception("演示不应弹框"))!)!;
Check(preview["payload"]!.AsObject().Count == 7 && preview["payload"]!["demo"]!.GetValue<bool>(),
    "演示模式仅转发目标信息");
var live = Request.Parse(Login(false, true));
Check(live.Prepare((_, _) => null, (_, _) => null) == null, "取消授权后不应发送请求");
var transient = ("演示用户", " 单次测试#1 ");
var liveLine = live.Prepare((_, _) => null, (ip, port) =>
{
    Check(ip == "192.0.2.11" && port == 443, "原生授权窗口的目标与选定设备不匹配");
    return transient;
});
var submitted = JsonNode.Parse(liveLine!)!["payload"]!;
Check(!liveLine!.Contains('\n') && submitted["username"]!.GetValue<string>() == transient.Item1 &&
      submitted["password"]!.GetValue<string>() == transient.Item2, "一次性凭据必须原样发送至引擎");
Check(!live.Payload.ContainsKey("username") && !live.Payload.ContainsKey("password"),
    "不得把凭据写回界面请求");
foreach (var pair in new[] { ("", "abc"), (" ", "abc"), ("name", ""), ("abc\n", "abc"),
    ("name", "abc\t"), (new string('u',129), "abc"), ("name", new string('p',257)) })
{
    try { live.Prepare((_, _) => null, (_, _) => pair); }
    catch (InvalidDataException) { continue; }
    throw new Exception("接受了无效的授权输入");
}

foreach (var (field, value) in new (string, JsonNode?)[]
{
    ("username", "not-from-native"), ("password", "dummy"), ("ids", new JsonArray(1, 2)),
    ("path", "file.csv"), ("device", null), ("device", -1), ("device", true),
    ("project", 0), ("project", "2"), ("port", 0), ("port", 65536), ("port", "443"),
    ("https", false), ("confirmed", false), ("confirmed", 1), ("demo", "false"),
    ("ip", "0.0.0.0"), ("ip", "127.0.0.1"), ("ip", "224.0.0.1"), ("ip", "255.255.255.255"),
    ("ip", "127.1"), ("ip", "2001:db8::1"), ("ip", "192.0.2.1/path"), ("ip", "host.example")
})
{
    var bad = JsonNode.Parse(Login(false, true))!;
    bad["payload"]![field] = value;
    try
    {
        Request.Parse(bad.ToJsonString()).Prepare((_, _) => null,
            (_, _) => throw new Exception("无效请求不应显示原生窗口"));
    }
    catch (InvalidDataException) { continue; }
    throw new Exception($"错误地接受了授权字段 {field}");
}
foreach (var operation in new[] { "refresh", "regroup" })
{
    var request = Request.Parse($$$"""{"id":34,"action":"{{{operation}}}","payload":{"project":2}}""");
    var sent = JsonNode.Parse(request.Prepare((_, _) => throw new Exception("普通操作不应弹框"))!)!;
    Check(sent["action"]!.GetValue<string>() == operation && sent["payload"]!["project"]!.GetValue<int>() == 2,
        "后台操作或项目丢失");
}
string Discovery(string mode) => System.Text.Json.JsonSerializer.Serialize(new
{
    id = 36, action = "discover",
    payload = new { project = 2, demo = true, ip = "198.51.100.1", prefix = 24, mode, confirmed = true }
});

foreach (var mode in new[] { "hello", "probe" })
{
    var request = Request.Parse(Discovery(mode));
    var line = request.Prepare((_, _) => throw new Exception("发现设备不应弹框"), currentDemo: true);
    var sent = JsonNode.Parse(line!)!["payload"]!;
    Check(sent["prefix"]!.GetValue<int>() == 24 && sent["ip"]!.GetValue<string>() == "198.51.100.1" &&
          sent["mode"]!.GetValue<string>() == mode && sent.AsObject().Count == 6, "转发的网卡范围或发现方式有误");
    var ranges = new JsonArray(IpRange(0, 12), IpRange(10, 255), IpRange(150, 150));
    request.Payload["ranges"] = ranges;
    var custom = request.Prepare((_, _) => null, currentDemo: true);
    Check(JsonNode.DeepEquals(JsonNode.Parse(custom!)!["payload"]!["ranges"], ranges), "自定义 IP 段未原样转发");
}
JsonObject IpRange(int start, int end) => new()
{
    ["start"] = $"198.51.100.{start}", ["end"] = $"198.51.100.{end}"
};
var eight = Request.Parse(Discovery("hello"));
eight.Payload["ranges"] = new JsonArray(Enumerable.Range(2, 8).Select(i => IpRange(i, i)).ToArray());
Check(eight.Prepare((_, _) => null, currentDemo: true) != null, "应支持八个 IP 段");
foreach (var (field, value) in new (string, JsonNode?)[]
{
    ("demo", false), ("demo", 1), ("project", -1), ("confirmed", false), ("confirmed", 1),
    ("ip", "192.0.2.99"), ("prefix", 3), ("mode", "unknown"), ("ip", null), ("project", "2"),
    ("other", new JsonArray(IpRange(2, 3))), ("ranges", null), ("ranges", new JsonArray()),
    ("ranges", IpRange(2, 3)), ("ranges", new JsonArray(IpRange(2, 3), null)),
    ("ranges", new JsonArray(Enumerable.Range(2, 9).Select(i => IpRange(i, i)).ToArray())),
    ("ranges", new JsonArray(IpRange(5, 3))), ("ranges", new JsonArray(IpRange(1, 1))),
    ("ranges", new JsonArray(IpRange(0, 1))), ("ranges", new JsonArray(IpRange(255, 255))),
    ("ranges", new JsonArray(IpRange(2, 256))),
    ("ranges", JsonNode.Parse("""[{"start":"198.51.100.02","end":"198.51.100.10"}]""")),
    ("ranges", JsonNode.Parse("""[{"start":"192.0.2.2","end":"198.51.100.10"}]""")),
    ("ranges", JsonNode.Parse("""[{"start":"198.51.100.2","end":"198.51.101.10"}]""")),
    ("ranges", JsonNode.Parse("""[{"start":"198.51.100.2","end":"198.51.100.10","extra":1}]""")),
    ("ranges", JsonNode.Parse("""[{"start":2,"end":"198.51.100.10"}]"""))
})
{
    var bad = JsonNode.Parse(Discovery("probe"))!;
    bad["payload"]![field] = value;
    try { Request.Parse(bad.ToJsonString()).Prepare((_, _) => null, currentDemo: true); }
    catch (InvalidDataException) { continue; }
    throw new Exception($"错误地接受了发现参数 {field}");
}
bool legacyRejected = false;
try { Request.Parse("""{"id":35,"action":"listen","payload":{"confirmed":true}}"""); }
catch (InvalidDataException) { legacyRejected = true; }
Check(legacyRejected, "已停用的默认网卡入口仍然可用");
var interfaces = Request.Parse("""{"id":35,"action":"interfaces","payload":{"demo":true}}""");
var list = System.Text.Json.JsonSerializer.SerializeToNode(interfaces.Interfaces(true))!.AsArray();
Check(list.Count == 2 && list[0]!["ip"]!.GetValue<string>() == "192.0.2.1" &&
      list[1]!["ip"]!.GetValue<string>() == "198.51.100.1" &&
      list.All(a => a!["prefix"]!.GetValue<int>() == 24 && a["name"]!.GetValue<string>().Length > 0),
    "演示网卡数据不正确");
foreach (var payload in new[] { "{}", """{"demo":false}""", """{"demo":true,"ip":"192.0.2.1"}""" })
{
    try { Request.Parse($$$"""{"id":35,"action":"interfaces","payload":{{{payload}}}}""").Interfaces(true); }
    catch (InvalidDataException) { continue; }
    throw new Exception("错误地接受了无效或跨模式网卡请求");
}
var eligible = Adapter.Eligible([
    new("B", "192.0.2.2", 28), new("A", "192.0.2.1", 24), new("C", "192.0.2.1", 24),
    new("D", "127.0.0.1", 8), new("E", "0.0.0.0", 8), new("F", "224.0.0.1", 24),
    new("G", "192.0.2.4", 31), new("H", "192.0.2.5", 0), new("I", "::1", 24),
    new("J", "192.0.2.255", 24), new("K", "192.0.2.16", 28)
]);
Check(eligible.Length == 2 && eligible[0].Ip == "192.0.2.1" && eligible[1].Ip == "192.0.2.2",
    "应排除无效地址、按名称排序并去重");
Console.WriteLine("Bridge checks passed.");
await JpegFeedTests.Run();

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

        var initial = reply["data"]!["devices"]![0]!;
        var demoLogin = Request.Parse(System.Text.Json.JsonSerializer.Serialize(new
        {
            id = 11, action = "login",
            payload = new {
                project = reply["data"]!["project"], device = initial["id"], ip = initial["ip"],
                port = initial["port"], https = initial["https"], demo = true, confirmed = true
            }
        }));
        await engine.StandardInput.WriteLineAsync(demoLogin.Prepare((_, _) => null));
        var checkedDevice = await engine.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(15));
        var observed = JsonNode.Parse(checkedDevice ?? throw new EndOfStreamException())!;
        Check(observed["id"]!.GetValue<int>() == 11 && observed["ok"]!.GetValue<bool>(),
            "模拟登录读取失败");
        var first = observed["data"]!["devices"]![0]!;
        Check(first["status"]!.GetValue<string>() == "online" &&
              first["detail"]!.GetValue<string>() != initial["detail"]!.GetValue<string>(),
            "模拟登录读取未更新首台设备");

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
    await JpegFeedTests.CheckHttps();
}
