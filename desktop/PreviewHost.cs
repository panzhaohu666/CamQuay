using System.Drawing.Imaging;
using System.Text.Json;

namespace CamQuay;

// Owned by the WinForms UI thread. A tile asks for its next frame only after painting.
internal sealed class PreviewHost : IDisposable
{
    private sealed class Channel(PreviewTarget target, PreviewOptions options) : IDisposable
    {
        internal PreviewTarget Target { get; } = target;
        private JpegFeed? feed;
        private bool secondary;
        private bool pending;
        private readonly CancellationTokenSource cancel = new();

        internal async Task<byte[]> Next(bool sub)
        {
            if (pending) throw new InvalidDataException("正在接收画面，请稍后重试。");
            var path = sub ? options.SubPath : options.MainPath;
            if (path is null) throw new InvalidDataException("未设置辅码流路径。");
            if (feed == null || secondary != sub)
            {
                feed?.Dispose();
                feed = new JpegFeed(Target.Ip, Target.Port, path, options.Credential);
                secondary = sub;
            }
            pending = true;
            try { return await feed.NextAsync(cancel.Token); }
            finally { pending = false; }
        }

        public void Dispose()
        {
            cancel.Cancel();
            feed?.Dispose();
            cancel.Dispose();
        }
    }

    private readonly PreviewInventory inventory = new();
    internal PreviewInventory Inventory => inventory;
    private readonly Dictionary<long, Channel> channels = [];
    private long serial;

    internal void Update(JsonElement snapshot)
    {
        inventory.Update(snapshot);
        foreach (var (id, channel) in channels.ToArray())
            if (!inventory.Contains(channel.Target)) Close(id);
    }

    internal async Task<object?> Handle(Request request, IWin32Window owner, bool demo, bool smoke)
    {
        const string invalid = "无效的预览请求，请重新选择设备。";
        var payload = request.Payload;
        if (request.Action == "captureFrame")
        {
            if (payload.Count != 1 || (smoke && !demo)) throw new InvalidDataException(invalid);
            return SaveCapture(request.Field<string>("jpeg", invalid), owner, smoke);
        }
        if (demo || smoke) throw new InvalidDataException("演示模式不连接现场设备。");
        if (request.Action == "previewOpen")
        {
            var target = inventory.Confirm(payload);
            if (channels.Count >= 4) throw new InvalidDataException("最多同时预览 4 路画面。");
            var template = inventory.Template(target);
            using var dialog = new PreviewDialog(target, template);
            var options = dialog.Prompt(owner);
            if (options == null) return null;
            if (!inventory.Contains(target) || inventory.Template(target) != template || channels.Count >= 4)
                throw new InvalidDataException(invalid);
            channels.Add(++serial, new Channel(target, options));
            return new { session = serial, hasSub = options.SubPath != null };
        }
        var id = request.Field<long>("session", invalid);
        if (request.Action == "previewClose" && payload.Count == 1)
        {
            Close(id);
            return true;
        }
        if (request.Action != "previewFrame" || payload.Count != 2 ||
            !channels.TryGetValue(id, out var current)) throw new InvalidDataException(invalid);
        try
        {
            var bytes = await current.Next(request.Field<bool>("sub", invalid));
            if (!channels.ContainsKey(id)) throw new InvalidDataException("预览已结束。");
            return bytes;
        }
        catch
        {
            Close(id);
            throw;
        }
    }

    private static bool SaveCapture(string encoded, IWin32Window owner, bool smoke)
    {
        const string invalid = "截图无效或过大，请重新截图。";
        if (encoded.Length is < 32 or > 6_000_000) throw new InvalidDataException(invalid);
        try
        {
            var content = Convert.FromBase64String(encoded);
            JpegFeed.ValidateFrame(content);
            using var bytes = new MemoryStream(content);
            using var frame = Image.FromStream(bytes, false, true);
            if (frame.RawFormat.Guid != ImageFormat.Jpeg.Guid || frame.Width > 1920 || frame.Height > 1920)
                throw new InvalidDataException(invalid);
            string path = "CamQuay-frame.jpg";
            if (!smoke)
            {
                using var dialog = new SaveFileDialog
                {
                    Title = "保存当前画面 · 请妥善保管现场截图", Filter = "JPEG 图像|*.jpg;*.jpeg",
                    FileName = $"CamQuay-{DateTime.Now:yyyyMMdd-HHmmss}.jpg", DefaultExt = "jpg",
                    OverwritePrompt = true, RestoreDirectory = true
                };
                if (dialog.ShowDialog(owner) != DialogResult.OK) return false;
                path = dialog.FileName;
                if (Path.GetExtension(path).ToLowerInvariant() is not (".jpg" or ".jpeg"))
                    throw new InvalidDataException("请选择 JPG 或 JPEG 文件。");
            }
            using var output = File.Open(path, smoke ? FileMode.CreateNew : FileMode.Create, FileAccess.Write);
            frame.Save(output, ImageFormat.Jpeg);
            return true;
        }
        catch (Exception ex) when (ex is FormatException or ArgumentException)
        {
            throw new InvalidDataException(invalid, ex);
        }
    }

    private void Close(long id)
    {
        if (channels.Remove(id, out var channel)) channel.Dispose();
    }

    public void Dispose()
    {
        foreach (var id in channels.Keys.ToArray()) Close(id);
    }
}
