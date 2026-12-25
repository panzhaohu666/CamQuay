using System.Diagnostics;
using System.Globalization;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.Json.Serialization;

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

internal sealed record Adapter(
    [property: JsonPropertyName("name")] string Name,
    [property: JsonPropertyName("ip")] string Ip,
    [property: JsonPropertyName("prefix")] int Prefix)
{
    private bool Usable()
    {
        if (Prefix is < 1 or > 30 || !IPAddress.TryParse(Ip, out var address) ||
            address.AddressFamily != AddressFamily.InterNetwork || address.ToString() != Ip)
            return false;
        var bytes = address.GetAddressBytes();
        if (bytes[0] is 0 or 127 or >= 224) return false;
        var hostMask = uint.MaxValue >> Prefix;
        var host = System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(bytes) & hostMask;
        return host != 0 && host != hostMask;
    }

    internal static Adapter[] Eligible(IEnumerable<Adapter> candidates) =>
        candidates.Where(n => n.Usable())
            .OrderBy(n => n.Name, StringComparer.OrdinalIgnoreCase)
            .ThenBy(n => n.Ip, StringComparer.Ordinal)
            .DistinctBy(n => n.Ip).ToArray();

    internal static Adapter[] List(bool demo)
    {
        if (demo) return [
            new("园区有线（演示）", "192.0.2.1", 24),
            new("运维无线（演示）", "198.51.100.1", 24)
        ];
        try
        {
            return Eligible(
                from nic in NetworkInterface.GetAllNetworkInterfaces()
                where nic.OperationalStatus == OperationalStatus.Up && nic.SupportsMulticast &&
                      nic.NetworkInterfaceType != NetworkInterfaceType.Loopback &&
                      nic.Supports(NetworkInterfaceComponent.IPv4)
                from binding in nic.GetIPProperties().UnicastAddresses
                where binding.Address.AddressFamily == AddressFamily.InterNetwork &&
                      (!OperatingSystem.IsWindows() ||
                       binding.DuplicateAddressDetectionState == DuplicateAddressDetectionState.Preferred)
                select new Adapter(nic.Name, binding.Address.ToString(), binding.PrefixLength));
        }
        catch (NetworkInformationException ex)
        {
            throw new InvalidDataException("无法读取本机网卡，请检查网络连接并重新加载。", ex);
        }
    }
}

internal sealed record PreviewTarget(long Project, long Device, string Ip, int Port);

internal sealed class SnapshotTemplate(string name, Func<int, string> format)
{
    private static readonly SnapshotTemplate Hikvision = new("海康威视",
        channel => $"/ISAPI/Streaming/channels/{channel}01/picture");
    private static readonly SnapshotTemplate Dahua = new("大华",
        channel => $"/cgi-bin/snapshot.cgi?channel={channel}");
    private static readonly SnapshotTemplate Uniview = new("宇视",
        channel => $"/LAPI/V1.0/Channels/{channel}/Media/Video/Streams/0/Snapshot");

    internal static SnapshotTemplate? FromKey(string? key) => key switch
    {
        "hikvision" => Hikvision,
        "dahua" => Dahua,
        "uniview" => Uniview,
        _ => null
    };

    internal string Name => name;
    internal string? ForEmptyField(int channel, string current) =>
        current.Length == 0 && channel is >= 1 and <= 64 ? format(channel) : null;
}

// Only an engine snapshot can establish the inventory allowed for HTTPS preview and configuration.
internal sealed class PreviewInventory
{
    private readonly Dictionary<PreviewTarget, SnapshotTemplate?> targets = [];

    internal void Update(JsonElement snapshot)
    {
        targets.Clear();
        if (snapshot.GetProperty("demo").GetBoolean()) return;
        var project = snapshot.GetProperty("project").GetInt64();
        foreach (var row in snapshot.GetProperty("devices").EnumerateArray())
        {
            if (!row.GetProperty("https").GetBoolean()) continue;
            var target = new PreviewTarget(project, row.GetProperty("id").GetInt64(),
                row.GetProperty("ip").GetString()!, row.GetProperty("port").GetInt32());
            targets[target] = row.TryGetProperty("adapter", out var key) && key.ValueKind == JsonValueKind.String
                ? SnapshotTemplate.FromKey(key.GetString()) : null;
        }
    }

    internal bool Contains(PreviewTarget target) => targets.ContainsKey(target);
    internal SnapshotTemplate? Template(PreviewTarget target) => targets.GetValueOrDefault(target);

    internal PreviewTarget Confirm(JsonObject payload)
    {
        const string invalid = "请重新选择本项目已启用 HTTPS 的设备，核对地址并确认授权。";
        if (payload.Count != 7 || payload["confirmed"] is not JsonValue confirm ||
            !confirm.TryGetValue<bool>(out var yes) || !yes ||
            payload["demo"] is not JsonValue demo || !demo.TryGetValue<bool>(out var simulation) || simulation ||
            payload["https"] is not JsonValue https || !https.TryGetValue<bool>(out var tls) || !tls ||
            payload["project"] is not JsonValue p || !p.TryGetValue<long>(out var project) ||
            payload["device"] is not JsonValue d || !d.TryGetValue<long>(out var device) ||
            payload["ip"] is not JsonValue addr || !addr.TryGetValue<string>(out var ip) ||
            payload["port"] is not JsonValue number || !number.TryGetValue<int>(out var port))
            throw new InvalidDataException(invalid);
        var target = new PreviewTarget(project, device, ip, port);
        return Contains(target) ? target : throw new InvalidDataException(invalid);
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
                    or "regroup" or "refresh" or "interfaces" or "discover"
                    or "previewOpen" or "previewClose" or "previewFrame" or "captureFrame"
                    or "configInspect" or "configApply" or "networkInspect" or "networkApply"
                    or "acceptance" or "acceptanceExport" or "adapters" or "setAdapter"
                    or "diagnostics" or "diagnosticsExport"
                    or "storage" or "storageExport" or "backup" or "verifyBackup"
                    or "export" or "import" or "template" or "history" or "demo" or "login" &&
                obj["payload"] is JsonObject payload &&
                (action is not ("diagnostics" or "diagnosticsExport") || (obj.Count == 3 && payload.Count == 0)) &&
                (action is not ("login" or "configInspect" or "configApply" or "networkInspect" or "networkApply"
                    or "acceptance" or "acceptanceExport" or "adapters" or "setAdapter"
                    or "storage" or "storageExport" or "backup" or "verifyBackup")
                 || obj.Count == 3))
                return new Request(id, action, payload);
        }
        catch (JsonException ex)
        {
            throw new InvalidDataException("界面请求格式无效。", ex);
        }
        throw new InvalidDataException("不支持的界面请求。");
    }

    internal string? Prepare(Func<string, string, string?> chooseFile,
        Func<string, int, (string Username, string Password)?>? requestLogin = null,
        bool? currentDemo = null)
    {
        if (IsPreview) throw new InvalidDataException("视频预览仅由桌面端处理。");
        if (IsDiagnostic) throw new InvalidDataException("自检仅由桌面端处理。");
        if (IsConfig || IsNetwork) throw new InvalidDataException("配置操作需先核对设备并单独授权。");
        if (Action == "discover") return PrepareDiscovery(currentDemo);
        if (Action == "interfaces") throw new InvalidDataException("网卡列表只能在本机读取。");
        if (Action == "login") return PrepareLogin(requestLogin);
        if (Action is "adapters" or "setAdapter") return PrepareAdapters(currentDemo);
        if (Action is "backup" or "verifyBackup") return PrepareBackup(chooseFile, currentDemo);
        if (Action == "storage") return PrepareStorage(currentDemo);
        if (Action is "acceptance" or "acceptanceExport" or "storageExport") return PrepareAcceptance(chooseFile, currentDemo);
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

    internal bool IsPreview => Action is "previewOpen" or "previewClose" or "previewFrame" or "captureFrame";
    internal bool IsDiagnostic => Action is "diagnostics" or "diagnosticsExport";
    internal bool IsConfig => Action is "configInspect" or "configApply";
    internal bool IsNetwork => Action is "networkInspect" or "networkApply";

    internal T Field<T>(string key, string error) =>
        Payload[key] is JsonValue node && node.TryGetValue<T>(out var value) && value is not null
            ? value : throw new InvalidDataException(error);

    internal Adapter[] Interfaces(bool? currentDemo)
    {
        const string invalid = "运行模式已变更，请重新加载网卡。";
        if (Action != "interfaces" || Payload.Count != 1 || Field<bool>("demo", invalid) != currentDemo)
            throw new InvalidDataException(invalid);
        return Adapter.List(currentDemo.Value);
    }

    private string PrepareAdapters(bool? currentDemo)
    {
        const string invalid = "请重新核对项目、运行模式和品牌适配选项。";
        bool change = Action == "setAdapter";
        if (Payload.Count != (change ? 4 : 2) || Field<bool>("demo", invalid) != currentDemo ||
            Field<long>("project", invalid) < 1)
            throw new InvalidDataException(invalid);
        if (change)
        {
            if (SnapshotTemplate.FromKey(Field<string>("key", invalid)) == null)
                throw new InvalidDataException(invalid);
            _ = Field<bool>("enabled", invalid);
        }
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
    }

    private string? PrepareBackup(Func<string, string, string?> chooseFile, bool? currentDemo)
    {
        const string invalid = "请在正式项目中确认备份操作。";
        if (currentDemo != false || Payload.Count != 3 || Field<bool>("demo", invalid) ||
            Field<long>("project", invalid) < 1 || !Field<bool>("confirmed", invalid))
            throw new InvalidDataException(invalid);
        var path = chooseFile(Action, "sqlite3");
        if (path == null) return null;
        if (!Path.GetExtension(path).Equals(".sqlite3", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("请选择 .sqlite3 格式的独立备份文件。");
        var payload = Payload.DeepClone().AsObject();
        payload["path"] = path;
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload });
    }

    private string PrepareStorage(bool? currentDemo)
    {
        const string invalid = "请核对容量估算范围、分组和录像参数。";
        static int Number(JsonNode? node, int min, int max) =>
            node is JsonValue value && value.TryGetValue<int>(out var n) && n >= min && n <= max
                ? n : throw new InvalidDataException(invalid);
        if (Payload.Count != 7 || Field<bool>("demo", invalid) != currentDemo ||
            Field<long>("project", invalid) < 1 || Payload["ids"] is not JsonArray { Count: > 0 } ids ||
            Payload["groups"] is not JsonArray { Count: > 0 } groups || groups.Count > ids.Count)
            throw new InvalidDataException(invalid);
        Number(Payload["days"], 1, 365);
        Number(Payload["margin"], 0, 50);
        Number(Payload["diskTB"], 1, 100);
        var selected = new HashSet<long>();
        foreach (var item in ids)
            if (item is not JsonValue number || !number.TryGetValue<long>(out var id) ||
                id < 1 || !selected.Add(id)) throw new InvalidDataException(invalid);
        int left = ids.Count;
        var names = new HashSet<string>(StringComparer.Ordinal);
        foreach (var item in groups)
        {
            if (item is not JsonObject { Count: 5 } group || group["group"] is not JsonValue field ||
                !field.TryGetValue<string>(out var name) || !names.Add(name))
                throw new InvalidDataException(invalid);
            left -= Number(group["count"], 1, left);
            Number(group["hours"], 1, 24);
            Number(group["channels"], 1, 64);
            Number(group["kbps"], 64, 65536);
        }
        if (left != 0) throw new InvalidDataException(invalid);
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
    }

    private string? PrepareAcceptance(Func<string, string, string?> chooseFile, bool? currentDemo)
    {
        const string invalid = "请重新核对报告项目、设备名单和参数。";
        bool export = Action is "acceptanceExport" or "storageExport";
        if (Payload.Count != (export ? 3 : 4) || Field<bool>("demo", invalid) != currentDemo ||
            Field<long>("project", invalid) < 1)
            throw new InvalidDataException(invalid);
        if (export)
        {
            var token = Field<string>("token", invalid);
            if (token.Length != 32 || !token.All(char.IsAsciiHexDigitLower))
                throw new InvalidDataException("请重新生成验收结果后再导出。");
        }
        else
        {
            if (Payload["ids"] is not JsonArray { Count: > 0 } ids)
                throw new InvalidDataException(invalid);
            var selected = new HashSet<long>();
            foreach (var item in ids)
                if (item is not JsonValue number || !number.TryGetValue<long>(out var id) ||
                    id < 1 || !selected.Add(id))
                    throw new InvalidDataException(invalid);
            var baseline = Field<string>("baseline", invalid);
            if (baseline == "none" || (baseline == "demo" && currentDemo == true))
                return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
            if (baseline != "file") throw new InvalidDataException(invalid);
        }

        var path = chooseFile(Action, "xlsx");
        if (path is null) return null;
        var extension = Path.GetExtension(path).ToLowerInvariant();
        if (export && extension != ".xlsx")
            throw new InvalidDataException("报告仅支持 xlsx 格式。");
        if (extension is not (".xlsx" or ".csv"))
            throw new InvalidDataException("请选择 xlsx 或 csv 格式的验收基准。");
        var payload = Payload.DeepClone().AsObject();
        payload["path"] = path;
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload });
    }

    private string PrepareDiscovery(bool? currentDemo)
    {
        const string invalid = "请重新核对当前项目、网卡及发现方式，并确认已获授权。";
        bool custom = Payload.TryGetPropertyValue("ranges", out var ranges);
        if (Payload.Count != (custom ? 7 : 6) || Field<bool>("demo", invalid) != currentDemo ||
            !Field<bool>("confirmed", invalid) || Field<long>("project", invalid) < 1 ||
            Field<string>("mode", invalid) is not ("hello" or "probe"))
            throw new InvalidDataException(invalid);
        var ip = Field<string>("ip", invalid);
        var adapter = Adapter.List(currentDemo.Value).SingleOrDefault(n => n.Ip == ip)
            ?? throw new InvalidDataException("所选网卡已不可用，请重新加载并选择网卡。");
        if (Field<int>("prefix", invalid) != adapter.Prefix)
            throw new InvalidDataException("网卡的网络范围已改变，请重新加载并选择网卡。");
        if (custom) ValidateDiscoveryRanges(adapter, ranges);
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
    }

    private static void ValidateDiscoveryRanges(Adapter adapter, JsonNode? ranges)
    {
        const string invalid = "请在所选网卡的子网内填写 1 至 8 个有效 IP 段。";
        if (ranges is not JsonArray { Count: >= 1 and <= 8 } list)
            throw new InvalidDataException(invalid);
        var local = System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(IPAddress.Parse(adapter.Ip).GetAddressBytes());
        var hostMask = uint.MaxValue >> adapter.Prefix;
        var network = local & ~hostMask;
        var broadcast = local | hostMask;
        uint Endpoint(JsonNode? node)
        {
            if (node is not JsonValue value || !value.TryGetValue<string>(out var ip) ||
                !IPAddress.TryParse(ip, out var address) || address.AddressFamily != AddressFamily.InterNetwork ||
                address.ToString() != ip) throw new InvalidDataException(invalid);
            var bytes = address.GetAddressBytes();
            var bits = System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(bytes);
            if (bits < network || bits > broadcast ||
                (bits != network && bits != broadcast && bytes[0] is 0 or 127 or >= 224))
                throw new InvalidDataException(invalid);
            return bits;
        }
        foreach (var item in list)
        {
            if (item is not JsonObject { Count: 2 } range) throw new InvalidDataException(invalid);
            // 允许以网络、广播地址为边界，但每段至少包含一个本机以外的主机地址。
            var first = Math.Max(Endpoint(range["start"]), network + 1);
            var last = Math.Min(Endpoint(range["end"]), broadcast - 1);
            if (first > last || (first == last && first == local)) throw new InvalidDataException(invalid);
        }
    }

    internal static bool ValidInput(string username, string password) =>
        !string.IsNullOrWhiteSpace(username) && username.EnumerateRunes().Count() <= 128 &&
        !string.IsNullOrEmpty(password) && password.EnumerateRunes().Count() <= 256 &&
        !username.Any(char.IsControl) && !password.Any(char.IsControl);

    private PreviewTarget ConfirmTarget(int fieldCount)
    {
        const string invalid = "请重新选择一台设备并核对授权目标。";
        var ip = Field<string>("ip", invalid);
        var port = Field<int>("port", invalid);
        var project = Field<long>("project", invalid);
        var device = Field<long>("device", invalid);
        if (Payload.Count != fieldCount || !Field<bool>("confirmed", invalid) || project < 1 ||
            device < 1 || port is < 1 or > 65535 ||
            !IPAddress.TryParse(ip, out var address) || address.AddressFamily != AddressFamily.InterNetwork ||
            address.ToString() != ip || address.GetAddressBytes()[0] is 0 or 127 or >= 224)
            throw new InvalidDataException(invalid);
        return new PreviewTarget(project, device, ip, port);
    }

    private string? PrepareLogin(Func<string, int, (string Username, string Password)?>? requestLogin)
    {
        const string invalid = "请重新选择一台设备并核对授权目标。";
        var target = ConfirmTarget(7);
        var demo = Field<bool>("demo", invalid);
        var https = Field<bool>("https", invalid);

        if (demo) return JsonSerializer.Serialize(new { id = Id, action = Action, payload = Payload });
        if (!https) throw new InvalidDataException("授权读取仅支持 HTTPS。");
        var credentials = requestLogin?.Invoke(target.Ip, target.Port);
        return credentials is { } login ? WithLogin(Payload.DeepClone().AsObject(), login) : null;
    }

    internal string? PrepareConfig(PreviewInventory inventory, bool demo,
        Func<PreviewTarget, string, string, bool, (string Username, string Password)?> prompt)
    {
        const string invalid = "请重新核对配置目标、参数和预检结果。";
        if (!IsConfig || Field<bool>("demo", invalid) != demo) throw new InvalidDataException(invalid);
        bool apply = Action == "configApply";
        var target = ConfirmTarget(apply ? 10 : 9);
        var kind = Field<string>("kind", invalid);
        var value = Field<string>("value", invalid);
        if (kind is "name" or "osd")
        {
            if (value.EnumerateRunes().Any(r => Rune.GetUnicodeCategory(r) is UnicodeCategory.Control or
                UnicodeCategory.Format or UnicodeCategory.LineSeparator or UnicodeCategory.ParagraphSeparator))
                throw new InvalidDataException(invalid);
            value = value.Trim();
            if (value.Length == 0 || value.EnumerateRunes().Count() > (kind == "name" ? 80 : 64))
                throw new InvalidDataException(invalid);
        }
        else if (kind == "bitrate")
        {
            if (value.Length is < 2 or > 5 || value[0] == '0' || !value.All(char.IsAsciiDigit) ||
                !int.TryParse(value, out var rate) || rate is < 64 or > 65536)
                throw new InvalidDataException(invalid);
        }
        else if (kind != "time" || value != "utc") throw new InvalidDataException(invalid);
        var payload = Payload.DeepClone().AsObject();
        payload["value"] = value;
        return Authorize(inventory, demo, target, apply, payload, () => prompt(target, kind, value, apply));
    }

    internal string? PrepareNetwork(PreviewInventory inventory, bool demo,
        Func<PreviewTarget, string, int, bool, (string Username, string Password)?> prompt)
    {
        const string invalid = "请重新核对网络配置、预检结果和目标地址。";
        if (!IsNetwork || Field<bool>("demo", invalid) != demo) throw new InvalidDataException(invalid);
        bool apply = Action == "networkApply";
        var target = ConfirmTarget(apply ? 11 : 9);
        var next = Field<string>("next", invalid);
        var prefix = Field<int>("prefix", invalid);
        if (prefix is < 8 or > 30 || target.Ip == next ||
            NetworkOf(target.Ip, prefix) != NetworkOf(next, prefix) ||
            (apply && !Field<bool>("reserved", invalid)))
            throw new InvalidDataException(invalid);
        return Authorize(inventory, demo, target, apply, Payload.DeepClone().AsObject(),
            () => prompt(target, next, prefix, apply));
    }

    private static uint NetworkOf(string ip, int prefix)
    {
        const string invalid = "请使用同一子网内两个不同的有效 IPv4 主机地址。";
        if (!IPAddress.TryParse(ip, out var address) || address.AddressFamily != AddressFamily.InterNetwork ||
            address.ToString() != ip) throw new InvalidDataException(invalid);
        var bytes = address.GetAddressBytes();
        if (bytes[0] is 0 or 127 or >= 224 || (bytes[0] == 169 && bytes[1] == 254))
            throw new InvalidDataException(invalid);
        var bits = System.Buffers.Binary.BinaryPrimitives.ReadUInt32BigEndian(bytes);
        var hostMask = uint.MaxValue >> prefix;
        var host = bits & hostMask;
        if (host == 0 || host == hostMask) throw new InvalidDataException(invalid);
        return bits & ~hostMask;
    }

    private string? Authorize(PreviewInventory inventory, bool demo, PreviewTarget target, bool apply,
        JsonObject payload, Func<(string Username, string Password)?> prompt)
    {
        const string invalid = "请重新核对配置目标、参数和预检结果。";
        var https = Field<bool>("https", invalid);
        if (apply)
        {
            var ticket = Field<string>("ticket", invalid);
            if (ticket.Length != 32 || !ticket.All(char.IsAsciiHexDigitLower))
                throw new InvalidDataException(invalid);
        }

        if (demo) return JsonSerializer.Serialize(new { id = Id, action = Action, payload });
        if (!https) throw new InvalidDataException("配置设备仅支持 HTTPS。");
        var address = new JsonObject
        {
            ["project"] = target.Project, ["device"] = target.Device, ["ip"] = target.Ip,
            ["port"] = target.Port, ["https"] = https, ["demo"] = demo, ["confirmed"] = true
        };
        inventory.Confirm(address);
        var credentials = prompt();
        if (credentials is not { } login) return null;
        // The modal prompt can process engine replies while the operator checks the target.
        if (!inventory.Contains(target)) throw new InvalidDataException(invalid);
        return WithLogin(payload, login);
    }

    private string WithLogin(JsonObject payload, (string Username, string Password) login)
    {
        if (!ValidInput(login.Username, login.Password))
            throw new InvalidDataException("账号或密码为空、过长或包含控制字符。");

        // 只在发往引擎的单次消息内加入凭据，绝不修改 WebView 请求。
        payload["username"] = login.Username;
        payload["password"] = login.Password;
        return JsonSerializer.Serialize(new { id = Id, action = Action, payload });
    }
}
