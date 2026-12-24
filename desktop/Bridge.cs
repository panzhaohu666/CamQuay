using System.Diagnostics;
using System.Net;
using System.Net.Sockets;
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
                    or "export" or "import" or "template" or "listen" or "history" or "demo" or "login" &&
                obj["payload"] is JsonObject payload && (action != "login" || obj.Count == 3))
                return new Request(id, action, payload);
        }
        catch (JsonException ex)
        {
            throw new InvalidDataException("界面请求格式无效。", ex);
        }
        throw new InvalidDataException("不支持的界面请求。");
    }

    internal string? Prepare(Func<string, string, string?> chooseFile,
        Func<string, int, (string Username, string Password)?>? requestLogin = null)
    {
        if (Action == "login") return PrepareLogin(requestLogin);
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

    internal static bool ValidInput(string username, string password) =>
        !string.IsNullOrWhiteSpace(username) && username.EnumerateRunes().Count() <= 128 &&
        !string.IsNullOrEmpty(password) && password.EnumerateRunes().Count() <= 256 &&
        !username.Any(char.IsControl) && !password.Any(char.IsControl);

    private string? PrepareLogin(Func<string, int, (string Username, string Password)?>? requestLogin)
    {
        const string invalid = "请重新选择一台设备并核对授权目标。";
        T Field<T>(string key) =>
            Payload[key] is JsonValue node && node.TryGetValue<T>(out var value) && value is not null
                ? value : throw new InvalidDataException(invalid);

        var ip = Field<string>("ip");
        var port = Field<int>("port");
        var demo = Field<bool>("demo");
        var https = Field<bool>("https");
        if (Payload.Count != 7 || !Field<bool>("confirmed") || Field<long>("project") < 1 ||
            Field<long>("device") < 1 || port is < 1 or > 65535 ||
            !IPAddress.TryParse(ip, out var address) || address.AddressFamily != AddressFamily.InterNetwork ||
            address.ToString() != ip || address.GetAddressBytes()[0] is 0 or 127 or >= 224)
            throw new InvalidDataException(invalid);

        if (demo) return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
        if (!https) throw new InvalidDataException("授权读取仅支持 HTTPS。");
        var credentials = requestLogin?.Invoke(ip, port);
        if (credentials is not { } login) return null;
        if (!ValidInput(login.Username, login.Password))
            throw new InvalidDataException("账号或密码为空、过长或包含控制字符。");

        // 只在发往引擎的单次消息内加入凭据，绝不修改 WebView 请求。
        var payload = Payload.DeepClone().AsObject();
        payload["username"] = login.Username;
        payload["password"] = login.Password;
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload });
    }
}
