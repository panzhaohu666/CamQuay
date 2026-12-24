using System.Text.Json;
using System.Text.Json.Nodes;
using CamQuay;

internal static class PreviewTests
{
    internal static void Run()
    {
        var inventory = new PreviewInventory();
        var target = new { project = 3, demo = false, device = 5, ip = "192.0.2.5", port = 443, https = true, confirmed = true };
        var request = JsonSerializer.SerializeToNode(target)!.AsObject();
        var snapshot = new { project = 3, demo = false, devices = new[] { new { id = 5, target.ip, target.port, target.https } } };
        void Refused(JsonObject candidate)
        {
            try { inventory.Confirm(candidate); }
            catch (InvalidDataException) { return; }
            throw new Exception("预览接受了未核对的目标");
        }
        Refused(request);
        inventory.Update(JsonSerializer.SerializeToElement(snapshot));
        var opened = inventory.Confirm(request);
        if (opened.Ip != target.ip || opened.Port != target.port) throw new Exception("预览目标丢失");
        foreach (var (field, change) in new (string, JsonNode?)[] {
            ("project", 1), ("demo", true), ("device", 1), ("ip", "192.0.2.6"), ("port", 444),
            ("https", false), ("confirmed", 1), ("confirmed", false), ("ip", null), ("path", "/other"),
            ("username", "unexpected"), ("password", "unexpected")
        })
        {
            var bad = request.DeepClone().AsObject();
            bad[field] = change;
            Refused(bad);
        }
        inventory.Update(JsonSerializer.SerializeToElement(new { project = 3, demo = true, snapshot.devices }));
        Refused(request);
        if (inventory.Contains(opened)) throw new Exception("模式变更后仍在预览");
        inventory.Update(JsonSerializer.SerializeToElement(new { project = 3, demo = false, devices = new[] {
            new { id = 5, target.ip, port = 8443, https = true } } }));
        if (inventory.Contains(opened)) throw new Exception("端口变更后仍在预览");
        Refused(request);
        foreach (var action in new[] { "previewOpen", "previewFrame", "previewClose", "captureFrame" })
        {
            var operation = Request.Parse(JsonSerializer.Serialize(new { id = 52, action, payload = new { } }));
            try { operation.Prepare((_, _) => null); }
            catch (InvalidDataException) { continue; }
            throw new Exception("预览操作发往了 Python 引擎");
        }
        Console.WriteLine("Preview scope checks passed.");
    }
}
