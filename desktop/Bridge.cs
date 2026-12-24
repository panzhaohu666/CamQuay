using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace CamQuay;

internal static class Engine
{
    // 同一用户的所有会话共享设备库，进程退出后系统自动释放最后一个句柄。
    internal static Mutex? SingleInstance(string key)
    {
        var scope = new NamedWaitHandleOptions { CurrentUserOnly = true, CurrentSessionOnly = false };
        var handle = new Mutex(false, key, scope, out var created);
        if (created) return handle;
        handle.Dispose();
        return null;
    }

    internal static Process Start(string root, string folder, bool demo)
    {
        var directory = Path.Combine(root, "engine");
        var file = Path.Combine(directory, "CamQuayCore.exe");
        if (!File.Exists(file)) throw new FileNotFoundException("缺少 engine/CamQuayCore.exe，请完整解压应用。");
        var start = new ProcessStartInfo(file)
        {
            WorkingDirectory = directory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true,
            StandardInputEncoding = new UTF8Encoding(false),
            StandardOutputEncoding = Encoding.UTF8
        };
        start.ArgumentList.Add("--db");
        start.ArgumentList.Add(Path.Combine(folder, "data.sqlite3"));
        if (demo) start.ArgumentList.Add("--demo");
        return Process.Start(start) ?? throw new InvalidOperationException("设备引擎未能启动。");
    }
}

internal sealed record Request(long Id, string Action, JsonObject Payload)
{
    internal const string Host = "camquay.local";
    internal const string Entry = "https://" + Host + "/index.html";

    internal static bool IsLocal(string url) =>
        Uri.TryCreate(url, UriKind.Absolute, out var uri) && uri.Scheme == Uri.UriSchemeHttps &&
        uri.Host == Host && uri.IsDefaultPort && uri.UserInfo.Length == 0;

    internal static Request Parse(string json)
    {
        try
        {
            var options = new JsonDocumentOptions { AllowDuplicateProperties = false, MaxDepth = 24 };
            if (JsonNode.Parse(json, documentOptions: options) is JsonObject obj &&
                obj["id"] is JsonValue number && number.TryGetValue<long>(out var id) &&
                obj["action"] is JsonValue verb && verb.TryGetValue<string>(out var action) &&
                action is "state" or "project" or "save" or "remove" or "group" or "plan" or "check"
                    or "export" or "import" or "template" or "listen" or "history" or "demo" &&
                obj["payload"] is JsonObject payload)
                return new Request(id, action, payload);
        }
        catch (JsonException ex)
        {
            throw new InvalidDataException("界面请求格式无效。", ex);
        }
        throw new InvalidDataException("不支持的界面请求。");
    }

    internal string? Prepare(Func<string, string, string?> chooseFile)
    {
        // 文件路径完全由系统对话框决定，不接收页面传入的路径。
        Payload.Remove("path");
        if (Action is "import" or "export" or "template")
        {
            var format = Payload["format"]?.ToString() == "csv" ? "csv" : "xlsx";
            var path = chooseFile(Action, format);
            if (path is null) return null;
            var extension = Path.GetExtension(path).ToLowerInvariant();
            if (extension is not (".xlsx" or ".csv"))
                throw new InvalidDataException("请选择 xlsx 或 csv 格式的文件。");
            Payload["path"] = path;
            Payload["format"] = extension[1..];
        }
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
    }
}
