using System.Text.Json;
using System.Text.Json.Nodes;
using CamQuay;

internal static class AdapterTests
{
    private static JsonObject RequestFor(bool demo, string? key = null, bool enabled = true)
    {
        var payload = new JsonObject { ["project"] = 7, ["demo"] = demo };
        if (key != null)
        {
            payload["key"] = key;
            payload["enabled"] = enabled;
        }
        return new JsonObject
        {
            ["id"] = 88, ["action"] = key == null ? "adapters" : "setAdapter", ["payload"] = payload
        };
    }

    private static string? Prepare(JsonObject message, bool? currentDemo) =>
        Request.Parse(message.ToJsonString()).Prepare(
            (_, _) => throw new Exception("切换品牌适配不得打开文件对话框"),
            (_, _) => throw new Exception("切换品牌适配不得要求登录"), currentDemo);

    private static void Reject(JsonObject message, bool? currentDemo = false)
    {
        try { Prepare(message, currentDemo); }
        catch (InvalidDataException) { return; }
        throw new Exception($"错误地接受了品牌适配请求 {message}");
    }

    internal static void Run()
    {
        foreach (var demo in new[] { true, false })
        foreach (var key in new[] { null, "hikvision", "dahua", "uniview" })
        foreach (var enabled in new[] { true, false })
        {
            var message = RequestFor(demo, key, enabled);
            if (!JsonNode.DeepEquals(JsonNode.Parse(Prepare(message, demo)!), message))
                throw new Exception("品牌适配请求丢失项目、模式或开关参数");
            Reject(message, !demo);
            Reject(message, null);
            message["extra"] = "unexpected";
            Reject(message, demo);
        }
        foreach (var key in new[] { "", "generic", "HIKVISION", "uniview ", "unknown" })
            Reject(RequestFor(false, key));
        foreach (var action in new[] { "adapters", "setAdapter" })
        foreach (var (field, value) in new (string, JsonNode?)[] {
            ("project", 0), ("project", -1), ("project", 1.5), ("project", "7"), ("project", true),
            ("demo", null), ("demo", 0), ("enabled", "true"), ("enabled", 1), ("enabled", null),
            ("key", true), ("path", "/custom.jpg"), ("url", "https://example.invalid/"), ("device", 9)
        })
        {
            var bad = RequestFor(false, action == "adapters" ? null : "dahua");
            bad["payload"]![field] = value?.DeepClone();
            Reject(bad);
        }
        var missing = RequestFor(false, "dahua");
        missing["payload"]!.AsObject().Remove("enabled");
        Reject(missing);
        CheckTemplates();
        Console.WriteLine("Brand adapter checks passed.");
    }

    private static void CheckTemplates()
    {
        var inventory = new PreviewInventory();
        var target = new PreviewTarget(7, 5, "192.0.2.10", 8443);
        void Update(string? adapter, long project = 7, bool demo = false, bool https = true) =>
            inventory.Update(JsonSerializer.SerializeToElement(new
            {
                project, demo, devices = new[] { new { id = 5, ip = target.Ip, port = target.Port, https, adapter } }
            }));
        foreach (var (adapter, first, last) in new[] {
            ("hikvision", "/ISAPI/Streaming/channels/101/picture", "/ISAPI/Streaming/channels/6401/picture"),
            ("dahua", "/cgi-bin/snapshot.cgi?channel=1", "/cgi-bin/snapshot.cgi?channel=64"),
            ("uniview", "/LAPI/V1.0/Channels/1/Media/Video/Streams/0/Snapshot",
                "/LAPI/V1.0/Channels/64/Media/Video/Streams/0/Snapshot")
        })
        {
            Update(adapter);
            var template = inventory.Template(target) ?? throw new Exception($"未提供 {adapter} 参考路径");
            if (template.ForEmptyField(1, "") != first || template.ForEmptyField(64, "") != last)
                throw new Exception("快照参考路径通道错误");
            for (int channel = 1; channel <= 64; channel++)
            {
                var path = template.ForEmptyField(channel, "")!;
                var uri = JpegFeed.Endpoint(target.Ip, target.Port, path);
                if (uri.Scheme != "https" || uri.Host != target.Ip || uri.Port != target.Port ||
                    uri.UserInfo != "" || uri.PathAndQuery != path)
                    throw new Exception("快照路径改变了授权的 HTTPS 地址");
            }
            if (template.ForEmptyField(0, "") != null || template.ForEmptyField(65, "") != null ||
                template.ForEmptyField(1, "/manual.jpg") != null || template.ForEmptyField(1, " ") != null)
                throw new Exception("仅允许向空输入框填入 1 至 64 的有效通道");
            if (inventory.Template(target with { Port = 443 }) != null ||
                inventory.Template(target with { Device = 2 }) != null ||
                inventory.Template(target with { Ip = "192.0.2.11" }) != null)
                throw new Exception("不可将参考路径应用至另一端点");
        }
        foreach (var key in new[] { null, "generic", "unknown", "/custom.jpg" })
        {
            Update("uniview");
            Update(key);
            if (!inventory.Contains(target) || inventory.Template(target) != null)
                throw new Exception("无可用品牌适配时应保留手动预览，移除模板");
        }
        Update("dahua");
        Update("dahua", project: 8);
        if (inventory.Template(target) != null) throw new Exception("项目切换后旧模板仍可用");
        Update("hikvision", demo: true);
        if (inventory.Template(target) != null) throw new Exception("演示模式不应出现真实连接模板");
        Update("hikvision", https: false);
        if (inventory.Template(target) != null) throw new Exception("HTTP 设备不应出现快照模板");
        Update("dahua");
        inventory.Update(JsonSerializer.SerializeToElement(new { demo = false, project = 7, devices = Array.Empty<int>() }));
        if (inventory.Template(target) != null) throw new Exception("未清除已移除设备的快照模板");
    }
}
