using CamQuay;
using System.Text.Json.Nodes;

internal static class DeliveryTests
{
    internal static void Run()
    {
        static string? Prepare(string action, JsonObject data, bool demo = false, string? file = null)
        {
            var message = new JsonObject { ["id"] = 7, ["action"] = action, ["payload"] = data.DeepClone() };
            return Request.Parse(message.ToJsonString()).Prepare((op, ext) =>
            {
                if (op != action || ext != (op == "storageExport" ? "xlsx" : "sqlite3"))
                    throw new Exception("文件类型错误");
                return file;
            }, null, demo);
        }
        static void Reject(Action action)
        {
            try { action(); }
            catch (InvalidDataException) { return; }
            throw new Exception("非法的备份或容量请求");
        }
        foreach (var action in new[] { "backup", "verifyBackup", "storageExport" })
        {
            bool backup = action != "storageExport";
            string path = backup ? @"C:\测试\数据.sqlite3" : @"C:\测试\容量.xlsx";
            var payload = new JsonObject { ["project"] = 2, ["demo"] = false };
            if (backup) payload["confirmed"] = true;
            else payload["token"] = new string('a',32);
            if (Prepare(action, payload) != null) throw new Exception("取消必须中止");
            var sent = JsonNode.Parse(Prepare(action, payload, file: path)!)!["payload"]!;
            if (sent["path"]!.GetValue<string>() != path || payload.ContainsKey("path"))
                throw new Exception("路径必须来自本机对话框");
            Reject(() => Prepare(action, payload, file: "不可用.csv"));
            Reject(() => Prepare(action, payload, true, path));
            payload["path"] = path;
            Reject(() => Prepare(action, payload, file: path));
            payload.Remove("path");
            if (backup)
            {
                payload["demo"] = true;
                Reject(() => Prepare(action, payload, true, path));
                payload["demo"] = false;
                payload["confirmed"] = false;
            }
            else payload["token"] = "123";
            Reject(() => Prepare(action, payload, file: path));
        }
        var valid = JsonNode.Parse("""
            {"demo":true,"project":2,"ids":[1,3],"days":30,"margin":10,"diskTB":12,
             "groups":[{"group":"A","count":2,"channels":1,"hours":24,"kbps":4096}]}
            """)!.AsObject();
        if (Prepare("storage", valid, true) == null) throw new Exception("预览不得弹框");
        foreach (var (key,value) in new (string, JsonNode?)[] {
            ("demo",0),("project",true),("ids",new JsonArray(1,1)),("days",366),("margin",51),
            ("diskTB","1"),("groups",new JsonArray()),("path","test.xlsx"),("disks",81)
        })
        {
            var bad = valid.DeepClone().AsObject();
            bad[key] = value;
            Reject(() => Prepare("storage", bad, true));
        }
        foreach (var (key,value) in new (string, JsonNode?)[] {
            ("group",null),("hours",0),("count",1),("channels",65),("kbps",true),("secret","X")
        })
        {
            var bad = valid.DeepClone().AsObject();
            bad["groups"]![0]![key] = value;
            Reject(() => Prepare("storage", bad, true));
        }
        Console.WriteLine("Storage and backup scope checks passed.");
    }
}
