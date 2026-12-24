using System.Text.Json;
using System.Text.Json.Nodes;
using CamQuay;

internal static class ConfigTests
{
    private const string Ticket = "0123456789abcdef0123456789abcdef";

    private static JsonObject Message(bool apply, bool demo = false)
    {
        var message = JsonSerializer.SerializeToNode(new
        {
            id = 58, action = apply ? "configApply" : "configInspect",
            payload = new
            {
                project = 3, device = 5, ip = "192.0.2.5", port = 443, https = !demo,
                demo, confirmed = true, kind = "name", value = "门厅 & 大堂"
            }
        })!.AsObject();
        if (apply) message["payload"]!["ticket"] = Ticket;
        return message;
    }

    private static void Refused(Action action)
    {
        try { action(); }
        catch (InvalidDataException) { return; }
        throw new Exception("应拒绝未经核对的配置操作");
    }

    internal static void Run()
    {
        var inventory = new PreviewInventory();
        var known = JsonSerializer.SerializeToElement(new
        {
            project = 3, demo = false,
            devices = new[] { new { id = 5, ip = "192.0.2.5", port = 443, https = true } }
        });
        static (string, string)? NoPrompt(PreviewTarget _, string kind, string value, bool apply) =>
            throw new Exception("演示或无效请求不应打开授权窗口");
        void Reject(JsonObject message, bool demo = false) =>
            Refused(() => Request.Parse(message.ToJsonString()).PrepareConfig(inventory, demo, NoPrompt));

        foreach (var apply in new[] { false, true })
        {
            var request = Request.Parse(Message(apply).ToJsonString());
            if (!request.IsConfig) throw new Exception("配置请求未正确分流");
            Refused(() => request.Prepare((_, _) => null));
            var extra = Message(apply);
            extra["password"] = "unexpected";
            Refused(() => Request.Parse(extra.ToJsonString()));

            var simulated = Message(apply, true);
            var message = Request.Parse(simulated.ToJsonString()).PrepareConfig(inventory, true, NoPrompt);
            if (!JsonNode.DeepEquals(JsonNode.Parse(message!), simulated))
                throw new Exception("演示模式不应修改配置消息");
            Reject(simulated);
            Reject(Message(apply), true);
            Reject(Message(apply));
            inventory.Update(known);
            if (request.PrepareConfig(inventory, false, (_, _, _, _) => null) != null)
                throw new Exception("取消不应发送配置消息");
            Refused(() => request.PrepareConfig(inventory, false, (_, _, _, _) => ("test", "")));
            var spaced = Message(apply);
            spaced["payload"]!["kind"] = "osd";
            spaced["payload"]!["value"] = "  门厅 & 大堂  ";
            var normalized = Request.Parse(spaced.ToJsonString()).PrepareConfig(inventory, false, (_, _, text, _) =>
            {
                if (text != "门厅 & 大堂") throw new Exception("授权窗口未显示规范化参数");
                return ("test", "mock");
            });
            if (JsonNode.Parse(normalized!)!["payload"]!["value"]!.GetValue<string>() != "门厅 & 大堂")
                throw new Exception("授权窗口与引擎收到的参数不同");
            foreach (var (kind, value) in new[] {
                ("name", new string('北', 79) + "𠮷"), ("osd", new string('南', 63) + "𠮷"),
                ("time", "utc"), ("bitrate", "64"), ("bitrate", "65536")
            })
            {
                var source = Message(apply);
                source["payload"]!["kind"] = kind;
                source["payload"]!["value"] = value;
                var current = Request.Parse(source.ToJsonString());
                var prompts = 0;
                var line = current.PrepareConfig(inventory, false, (target, k, v, write) =>
                {
                    if (target != new PreviewTarget(3, 5, "192.0.2.5", 443) ||
                        k != kind || v != value || write != apply)
                        throw new Exception("实际授权的设备、操作或参数与请求不一致");
                    prompts++;
                    return ("授权测试", " 仅供模拟 ");
                });
                if (prompts != 1 || !JsonNode.DeepEquals(current.Payload, source["payload"]))
                    throw new Exception("应逐台提示且不把凭据写回界面请求");
                source["payload"]!["username"] = "授权测试";
                source["payload"]!["password"] = " 仅供模拟 ";
                if (!JsonNode.DeepEquals(JsonNode.Parse(line!), source))
                    throw new Exception("配置动作、票据或授权信息未完整送往引擎");
            }
            foreach (var (key, value) in new (string, JsonNode?)[] {
                ("project", 4), ("device", 6), ("ip", "192.0.2.6"), ("port", 444), ("https", false),
                ("demo", 0), ("confirmed", false), ("confirmed", 1), ("username", "x"), ("password", "x"),
                ("path", "/"), ("kind", "reset"), ("value", 1), ("value", "北\n门"), ("value", " "),
                ("value", "北\u202e门"), ("value", "北\u2028门"), ("value", new string('门', 81)),
                ("ticket", Ticket.ToUpperInvariant()), ("ticket", "abc"),
                ("ticket", null), ("ticket", new string('g', 32))
            })
            {
                var bad = Message(apply);
                bad["payload"]![key] = value;
                Reject(bad);
            }
            foreach (var (kind, value) in new[] {
                ("time", "local"), ("bitrate", "063"), ("bitrate", "63"), ("bitrate", "65537"),
                ("bitrate", "0064"), ("bitrate", "+64"), ("osd", new string('南', 65)), ("name", "")
            })
            {
                var bad = Message(apply, true);
                bad["payload"]!["kind"] = kind;
                bad["payload"]!["value"] = value;
                Reject(bad, true);
            }
            var wrongTicket = Message(!apply);
            wrongTicket["action"] = request.Action;
            Reject(wrongTicket);
            Refused(() => request.PrepareConfig(inventory, false, (_, _, _, _) =>
            {
                inventory.Update(JsonSerializer.SerializeToElement(new { demo = true }));
                return ("test", "mock");
            }));
        }
        Console.WriteLine("Configuration scope checks passed.");
    }
}
