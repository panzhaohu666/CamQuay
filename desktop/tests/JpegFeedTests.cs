using System.Net;
using System.Net.Http.Headers;

namespace CamQuay;

internal static class JpegFeedTests
{
    private const string Ip = "192.0.2.21";
    private const string Path = "/preview.mjpeg?channel=2";
    private const string Mime = "multipart/x-mixed-replace; boundary=\"cam\"";
    // 2 × 2 灰度 JPEG。第二张的应用标记数据内有一对 FF D9 字节。
    private static readonly byte[] One = Convert.FromBase64String(
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIs" +
        "IxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAACAAIBAREA/8QAFAABAAAAAAAAAAAAAAAAAAAABP/EABQQAQA" +
        "AAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AY//Z");
    private static readonly byte[] Two = [0xff, 0xd8, 0xff, 0xe1, 0, 4, 0xff, 0xd9, .. One[2..]];

    private static void Check(bool ok, string reason)
    {
        if (!ok) throw new Exception(reason);
    }

    // 仅替代 HTTP 传输。刻意把换行符、头字段和图像内容拆在多个读取块之间。
    private sealed class Pieces(byte[] data) : MemoryStream(data)
    {
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken token = default)
            => base.ReadAsync(buffer[..Math.Min(3, buffer.Length)], token);
    }

    private sealed class Transport(Func<CancellationToken, Task<HttpResponseMessage>> respond) : HttpMessageHandler
    {
        internal int Calls;
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
        {
            Check(request.Method == HttpMethod.Get && request.RequestUri?.AbsoluteUri ==
                "https://192.0.2.21:8443/preview.mjpeg?channel=2", "请求偏离确认的设备地址");
            Calls++;
            return respond(token);
        }
    }

    private static HttpResponseMessage Response(string type, byte[] bytes, HttpStatusCode code = HttpStatusCode.OK)
    {
        Stream body = bytes.Length <= 16384 ? new Pieces(bytes) : new MemoryStream(bytes);
        var result = new HttpResponseMessage(code) { Content = new StreamContent(body) };
        result.Content.Headers.ContentType = MediaTypeHeaderValue.Parse(type);
        return result;
    }

    private static async Task Fails(HttpResponseMessage response)
    {
        var handler = new Transport(_ => Task.FromResult(response));
        using var feed = new JpegFeed(JpegFeed.Endpoint(Ip, 8443, Path), handler);
        try { await feed.NextAsync(default); }
        catch (InvalidDataException ex)
        {
            Check(handler.Calls == 1 && !ex.Message.Contains(Ip) && !ex.Message.Contains("channel"),
                "错误请求被重试，或提示中泄漏地址");
            return;
        }
        throw new Exception("接受了无效的预览响应");
    }

    internal static async Task Run()
    {
        foreach (var (ip, port, path) in new[] {
            ("127.0.0.1", 443, "/"), ("192.0.2.1@host", 443, "/"), (Ip, 0, "/"),
            ("224.0.0.1", 443, "/"), (Ip, 65536, "/"), (Ip, 443, "https://other/"),
            (Ip, 443, "//other/"), (Ip, 443, "/\\host"), (Ip, 443, "/live#fragment"),
            (Ip, 443, "/\r\n"), (Ip, 443, "/%2fhost"), (Ip, 443, "/snapshot?password=private"),
            (Ip, 443, "/?user=someone"), (Ip, 443, "/user:pass@host")
        })
        {
            try { JpegFeed.Endpoint(ip, port, path); }
            catch (InvalidDataException) { continue; }
            throw new Exception("未拒绝不合法的预览地址");
        }
        var target = JpegFeed.Endpoint(Ip, 8443, Path);
        byte[] stream = [
            .. "--cam\r\nContent-Type: image/jpeg\r\nContent-Length: 159\r\n\r\n"u8, .. One,
            .. "\r\n--cam\r\nContent-Type: image/jpeg\r\n\r\n"u8, .. Two, .. "\r\n--cam--\r\n"u8
        ];
        var transport = new Transport(_ => Task.FromResult(Response(Mime, stream)));
        using (var feed = new JpegFeed(target, transport))
        {
            Check((await feed.NextAsync(default)).SequenceEqual(One), "定长帧错误");
            Check((await feed.NextAsync(default)).SequenceEqual(Two), "无长度帧被截断");
            Check(transport.Calls == 1, "读取连续帧时意外重连");
        }
        var count = 0;
        using (var feed = new JpegFeed(target, new Transport(_ =>
            Task.FromResult(Response("image/jpeg", ++count == 1 ? One : Two)))))
        {
            Check((await feed.NextAsync(default)).SequenceEqual(One), "首张 JPEG 快照错误");
            Check((await feed.NextAsync(default)).SequenceEqual(Two), "未重新请求 JPEG 快照");
        }
        // 大画面需跨越初始缓冲区，第二帧可能已被同一次网络读取提前取出。
        var full = new byte[4 * 1024 * 1024];
        One[..^2].CopyTo(full, 0);
        full[^2] = 0xff;
        full[^1] = 0xd9;
        byte[] large = [.. "--cam\n\n"u8, .. full, .. "\r\n--cam\nContent-Length: 159\n\n"u8, .. One];
        using (var feed = new JpegFeed(target, new Transport(_ => Task.FromResult(Response(Mime, large)))))
        {
            Check((await feed.NextAsync(default)).SequenceEqual(full), "4 MiB 临界画面被截断");
            Check((await feed.NextAsync(default)).SequenceEqual(One), "后续帧丢失");
        }
        await Fails(Response(Mime, [.. "--cam\n\n"u8, 0xff, .. full, .. "\r\n--cam--\r\n"u8]));
        await Fails(Response("image/jpeg", [0xff, .. full]));
        await Fails(Response("image/jpeg", [0xff, 0xd8, 0xff, 0xd9]));
        foreach (var (w, h) in new[] { (0, 200), (320, 9000), (4096, 4096) })
        {
            var image = One.ToArray();
            int offset = image.AsSpan().IndexOf((ReadOnlySpan<byte>)[0xff, 0xc0]) + 5;
            image[offset] = (byte)(h >> 8);
            image[offset + 1] = (byte)h;
            image[offset + 2] = (byte)(w >> 8);
            image[offset + 3] = (byte)w;
            await Fails(Response("image/jpeg", image));
        }
        var denial = new Transport(_ => Task.FromResult(Response("image/jpeg", One, HttpStatusCode.Unauthorized)));
        using (var feed = new JpegFeed(target, denial))
        {
            for (int i = 0; i < 2; i++)
            {
                try { await feed.NextAsync(default); }
                catch (InvalidDataException) { continue; }
                throw new Exception("授权失败后仍返回画面");
            }
            Check(denial.Calls == 1, "授权失败后不应再次请求设备");
        }
        foreach (var code in new[] { HttpStatusCode.Redirect, HttpStatusCode.Unauthorized, HttpStatusCode.Forbidden })
            await Fails(Response("image/jpeg", One, code));
        await Fails(Response("text/html", One));
        await Fails(Response("image/jpeg", One[..^1]));
        await Fails(Response(Mime, "--cam\r\nContent-Length: 4194305\r\n\r\n"u8.ToArray()));
        await Fails(Response(Mime, [.. "--cam\r\nContent-Length: 160\r\n\r\n"u8, .. One]));
        await Fails(Response(Mime, [.. "--cam\r\nX-Long: "u8, .. new byte[20000]]));
        await Fails(Response("multipart/x-mixed-replace", stream));
        static Transport Waiting() => new(async token =>
        {
            await Task.Delay(Timeout.Infinite, token);
            throw new Exception("取消后仍在读取");
        });
        foreach (bool dispose in new[] { false, true })
        {
            using var pending = new JpegFeed(target, Waiting());
            using var cancel = new CancellationTokenSource();
            var read = pending.NextAsync(cancel.Token);
            if (dispose) pending.Dispose();
            else cancel.Cancel();
            try { await read.WaitAsync(TimeSpan.FromSeconds(2)); }
            catch (OperationCanceledException) { continue; }
            throw new Exception("取消未生效");
        }
        Console.WriteLine("JPEG snapshot, MJPEG stream, endpoint, failure and cancellation checks passed.");
    }
}
