using System.Text.Json;
using System.Text.Json.Nodes;
using CamQuay;

internal static class NetworkTests
{
    private const string Ticket = "0123456789abcdef0123456789abcdef";

    private static JsonObject Message(bool apply, bool demo = false)
    {
        var message = JsonSerializer.SerializeToNode(new
        {
            id = 62, action = apply ? "networkApply" : "networkInspect",
            payload = new
            {
                project = 3, device = 5, demo, ip = "192.0.2.5", port = 8443, https = !demo,
                confirmed = true, next = "192.0.2.6", prefix = 30
            }
        })!.AsObject();
        if (apply)
        {
            message["payload"]!["reserved"] = true;
            message["payload"]!["ticket"] = Ticket;
        }
        return message;
    }

    private static void Refused(Action action)
    {
        try { action(); }
        catch (InvalidDataException) { return; }
        throw new Exception("错误地接受了未经核对的网络配置");
    }

    internal static void Run()
    {
        static (string, string)? NoPrompt(PreviewTarget target, string next, int prefix, bool apply) =>
            throw new Exception("无效操作和演示操作不得打开原生授权窗口");
        var inventory = new PreviewInventory();
        void Reject(JsonObject message, bool demo = false) =>
            Refused(() => Request.Parse(message.ToJsonString()).PrepareNetwork(inventory, demo, NoPrompt));
        foreach (var apply in new[] { false, true })
        {
            var request = Request.Parse(Message(apply).ToJsonString());
            if (!request.IsNetwork || request.IsConfig) throw new Exception("网络操作未独立分流");
            Refused(() => request.Prepare((_, _) => null));
            var extra = Message(apply);
            extra["username"] = "unexpected";
            Refused(() => Request.Parse(extra.ToJsonString()));

            foreach (var (prefix, next) in new[] { (30, "192.0.2.6"), (8, "192.12.1.255"), (23, "192.0.3.0") })
            {
                var demo = Message(apply, true);
                demo["payload"]!["prefix"] = prefix;
                demo["payload"]!["next"] = next;
                var line = Request.Parse(demo.ToJsonString()).PrepareNetwork(inventory, true, NoPrompt);
                if (!JsonNode.DeepEquals(JsonNode.Parse(line!), demo))
                    throw new Exception("模拟操作转发内容有误");
            }
            Reject(Message(apply, true));
            Reject(Message(apply), true);
            Reject(Message(apply));
            inventory.Update(JsonSerializer.SerializeToElement(new
            {
                project = 3, demo = false,
                devices = new[] { new { id = 5, ip = "192.0.2.5", port = 8443, https = true } }
            }));
            if (request.PrepareNetwork(inventory, false, (_, _, _, _) => null) != null)
                throw new Exception("取消网络授权后不得继续");
            Refused(() => request.PrepareNetwork(inventory, false, (_, _, _, _) => ("test", "")));
            var count = 0;
            var sent = request.PrepareNetwork(inventory, false, (target, next, prefix, write) =>
            {
                count++;
                if (target != new PreviewTarget(3, 5, "192.0.2.5", 8443) || next != "192.0.2.6" ||
                    prefix != 30 || write != apply)
                    throw new Exception("网络授权目标与预检参数不一致");
                return ("模拟账号", "测试专用");
            });
            var expected = Message(apply);
            if (count != 1 || !JsonNode.DeepEquals(request.Payload, expected["payload"]))
                throw new Exception("必须逐台确认，不得将凭据回写界面");
            expected["payload"]!["username"] = "模拟账号";
            expected["payload"]!["password"] = "测试专用";
            if (!JsonNode.DeepEquals(JsonNode.Parse(sent!), expected))
                throw new Exception("网络消息内容错误");

            foreach (var (key, value) in new (string, JsonNode?)[] {
                ("project", 4), ("device", 6), ("ip", "192.0.2.6"), ("port", 443), ("https", false),
                ("demo", 0), ("confirmed", 1), ("confirmed", false), ("username", "x"), ("password", "x"),
                ("prefix", 7), ("prefix", 31), ("prefix", 24.5), ("prefix", "24"), ("prefix", null),
                ("next", "192.0.2.5"), ("next", "192.0.2.4"), ("next", "192.0.2.7"), ("next", "192.0.2.9"),
                ("next", "192.0.2.006"), ("next", "::ffff:192.0.2.6"), ("next", "192.0.2.6:443"),
                ("next", true), ("next", null), ("reserved", false), ("reserved", 1),
                ("ticket", Ticket.ToUpperInvariant()), ("ticket", "a"), ("ticket", new string('g', 32))
            })
            {
                var bad = Message(apply);
                bad["payload"]![key] = value;
                Reject(bad);
            }
            foreach (var (ip, next) in new[] {
                ("192.0.2.4", "192.0.2.5"), ("192.0.2.7", "192.0.2.6"),
                ("169.254.2.1", "169.254.2.2"), ("127.1.2.1", "127.1.2.2"),
                ("224.0.2.1", "224.0.2.2"), ("0.0.0.1", "0.0.0.2")
            })
            {
                var bad = Message(apply, true);
                bad["payload"]!["ip"] = ip;
                bad["payload"]!["next"] = next;
                Reject(bad, true);
            }
            var wrongScope = Message(!apply);
            wrongScope["action"] = request.Action;
            Reject(wrongScope);
            Refused(() => request.PrepareNetwork(inventory, false, (_, _, _, _) =>
            {
                inventory.Update(JsonSerializer.SerializeToElement(new { demo = true }));
                return ("test", "mock");
            }));
        }
        Console.WriteLine("Network configuration scope checks passed.");
    }
}
