using System.Buffers.Binary;
using System.Globalization;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Text;

namespace CamQuay;

internal sealed class JpegFeed : IDisposable
{
    private const int MaxFrame = 4 * 1024 * 1024;
    private const int MaxHeaders = 8192;
    private readonly Uri target;
    private readonly HttpClient client;
    private readonly CancellationTokenSource lifetime = new();
    private readonly CancellationToken closed;
    private HttpResponseMessage? response;
    private Multipart? multipart;
    private long nextSnapshot;
    private int reading;
    private int disposed;

    internal static Uri Endpoint(string ip, int port, string path)
    {
        const string invalid = "请核对设备的 IPv4 地址、HTTPS 端口和以 / 开头的预览路径，请勿在路径中填写凭据。";
        if (port is < 1 or > 65535 || !IPAddress.TryParse(ip, out var address) ||
            address.AddressFamily != AddressFamily.InterNetwork || address.ToString() != ip ||
            address.GetAddressBytes()[0] is 0 or 127 or >= 224 ||
            string.IsNullOrEmpty(path) || path.Length > 2048 || !path.StartsWith('/') ||
            path.Any(char.IsWhiteSpace))
            throw new InvalidDataException(invalid);
        var decoded = Uri.UnescapeDataString(path);
        if (decoded.StartsWith("//", StringComparison.Ordinal) || decoded.IndexOfAny(['#', '\\', '@']) >= 0 ||
            decoded.Any(char.IsControl) ||
            !Uri.TryCreate($"https://{ip}:{port}{path}", UriKind.Absolute, out var uri) ||
            uri.Host != ip || uri.Port != port || uri.UserInfo.Length != 0 || uri.Fragment.Length != 0)
            throw new InvalidDataException(invalid);
        foreach (var item in Uri.UnescapeDataString(uri.Query).Split(['?', '&', ';']))
        {
            var name = item.Split('=', 2)[0].Trim().ToLowerInvariant();
            if (name is "username" or "user" or "password" or "passwd" or "pass" or "pwd" or
                "token" or "auth" or "authorization" or "access_token" or "apikey" or "api_key")
                throw new InvalidDataException(invalid);
        }
        return uri;
    }

    internal JpegFeed(string ip, int port, string path, NetworkCredential? credential)
        : this(Endpoint(ip, port, path), CreateHandler(ip, port, credential)) { }

    private static HttpMessageHandler CreateHandler(string ip, int port, NetworkCredential? credential)
    {
        var origin = new Uri($"https://{ip}:{port}/");
        return new HttpClientHandler
        {
            AllowAutoRedirect = false,
            UseProxy = false,
            UseCookies = false,
            MaxResponseHeadersLength = 32,
            Credentials = credential is null ? null : new CredentialCache
            {
                { origin, "Basic", credential },
                { origin, "Digest", credential }
            }
        };
    }

    internal JpegFeed(Uri endpoint, HttpMessageHandler transport)
    {
        target = endpoint;
        closed = lifetime.Token;
        client = new HttpClient(transport) { Timeout = Timeout.InfiniteTimeSpan };
        client.DefaultRequestHeaders.CacheControl = new CacheControlHeaderValue { NoCache = true, NoStore = true };
    }

    internal async Task<byte[]> NextAsync(CancellationToken token)
    {
        if (Interlocked.Exchange(ref reading, 1) != 0)
            throw new InvalidDataException("正在读取上一帧，请稍候。");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token, closed);
        timeout.CancelAfter(TimeSpan.FromSeconds(10));
        bool success = false;
        try
        {
            if (closed.IsCancellationRequested) throw new InvalidDataException("预览已停止，请重新打开。");
            timeout.Token.ThrowIfCancellationRequested();
            var bytes = multipart is null
                ? await OpenAsync(timeout.Token).ConfigureAwait(false)
                : await multipart.NextAsync(timeout.Token).ConfigureAwait(false);
            ValidateFrame(bytes);
            timeout.Token.ThrowIfCancellationRequested();
            success = true;
            return bytes;
        }
        catch (OperationCanceledException) when (!token.IsCancellationRequested && !closed.IsCancellationRequested)
        {
            throw new InvalidDataException("等待画面超时，请核对设备和网络。");
        }
        catch (HttpRequestException ex) when (ex.HttpRequestError == HttpRequestError.SecureConnectionError)
        {
            throw new InvalidDataException("建立 HTTPS 连接失败，请核对设备证书、有效期和 IP 地址。");
        }
        catch (Exception ex) when (ex is HttpRequestException or IOException or ObjectDisposedException)
        {
            timeout.Token.ThrowIfCancellationRequested();
            throw new InvalidDataException("预览连接中断，请核对设备和网络。");
        }
        finally
        {
            // 出错后关闭当前连接，尤其不能对已拒绝的授权再次发起请求。
            if (!success) Dispose();
            Volatile.Write(ref reading, 0);
        }
    }

    // 解码前先检查 JPEG 的 SOF 宽高，避免仅限制压缩大小时解码出过大的位图。
    internal static void ValidateFrame(byte[] bytes)
    {
        const string invalid = "未收到完整且受支持的 JPEG 画面。";
        if (bytes.Length > MaxFrame) throw TooLarge();
        if (bytes.Length < 4 || bytes[0] != 0xff || bytes[1] != 0xd8 ||
            bytes[^2] != 0xff || bytes[^1] != 0xd9) throw new InvalidDataException(invalid);
        bool sized = false;
        for (int i = 2; i < bytes.Length - 2;)
        {
            if (bytes[i] != 0xff) break;
            while (i < bytes.Length && bytes[i] == 0xff) i++;
            if (i + 3 > bytes.Length - 2) break;
            byte marker = bytes[i++];
            int length = BinaryPrimitives.ReadUInt16BigEndian(bytes.AsSpan(i));
            if (length < 2 || i + length > bytes.Length - 2) break;
            if (marker == 0xda)
            {
                if (sized && length >= 8) return;
                break;
            }
            if (marker is >= 0xc0 and <= 0xcf and not (0xc4 or 0xc8 or 0xcc))
            {
                if (sized || length < 11) break;
                int height = BinaryPrimitives.ReadUInt16BigEndian(bytes.AsSpan(i + 3));
                int width = BinaryPrimitives.ReadUInt16BigEndian(bytes.AsSpan(i + 5));
                if (width is < 1 or > 8192 || height is < 1 or > 8192 || width * height > 12_000_000)
                    throw new InvalidDataException("画面尺寸无效，单边最多 8192 像素，总计最多 1200 万像素。");
                sized = true;
            }
            i += length;
        }
        throw new InvalidDataException(invalid);
    }

    private async Task<byte[]> OpenAsync(CancellationToken token)
    {
        var wait = nextSnapshot - Environment.TickCount64;
        if (wait > 0) await Task.Delay(TimeSpan.FromMilliseconds(wait), token).ConfigureAwait(false);
        response = await client.GetAsync(target, HttpCompletionOption.ResponseHeadersRead, token).ConfigureAwait(false);
        if (response.StatusCode != HttpStatusCode.OK)
        {
            var status = (int)response.StatusCode;
            throw new InvalidDataException(status switch
            {
                401 or 403 => "设备未授权预览，请核对账号、权限和认证方式。",
                >= 300 and < 400 => "设备要求跳转，请直接填写当前设备的预览路径。",
                _ => $"设备返回 HTTP {status}，请核对预览路径和设备状态。"
            });
        }
        var content = response.Content;
        var type = content.Headers.ContentType;
        var stream = await content.ReadAsStreamAsync(token).ConfigureAwait(false);
        if (type?.MediaType?.Equals("image/jpeg", StringComparison.OrdinalIgnoreCase) == true)
        {
            using (response)
            {
                if (content.Headers.ContentLength > MaxFrame) throw TooLarge();
                using var frame = new MemoryStream();
                var buffer = new byte[16384];
                int n;
                while ((n = await stream.ReadAsync(buffer, token).ConfigureAwait(false)) > 0)
                {
                    if (frame.Length + n > MaxFrame) throw TooLarge();
                    frame.Write(buffer, 0, n);
                }
                nextSnapshot = Environment.TickCount64 + 1000;
                return frame.ToArray();
            }
        }
        if (type?.MediaType?.Equals("multipart/x-mixed-replace", StringComparison.OrdinalIgnoreCase) != true)
            throw new InvalidDataException("设备未提供 MJPEG 视频或 JPEG 快照，请核对预览路径。");
        var boundary = type.Parameters.FirstOrDefault(p =>
            p.Name.Equals("boundary", StringComparison.OrdinalIgnoreCase))?.Value?.Trim('"');
        if (string.IsNullOrEmpty(boundary) || boundary.Length > 128 || boundary.Any(c => c < 32 || c > 126))
            throw new InvalidDataException("视频流缺少有效的帧分隔符。");
        multipart = new Multipart(stream, boundary);
        return await multipart.NextAsync(token).ConfigureAwait(false);
    }

    private static InvalidDataException TooLarge() => new("单帧超过 4 MiB，请改用较低分辨率的码流。");

    public void Dispose()
    {
        if (Interlocked.Exchange(ref disposed, 1) != 0) return;
        lifetime.Cancel();
        response?.Dispose();
        client.Dispose();
        lifetime.Dispose();
    }

    // 在连续流中保留下次调用需要的字节。缺少长度时按 MIME 分隔符切帧，
    // 避免把 JPEG 内嵌缩略图的结束标记误认为整张图片的结尾。
    private sealed class Multipart(Stream stream, string boundary)
    {
        private byte[] buffer = new byte[16384];
        private int start, end;
        private string delimiter = "--" + boundary;
        private static readonly byte[] Newline = [(byte)'\n'];
        private static InvalidDataException Invalid() => new("设备返回的 MJPEG 帧格式无效或视频流已结束。");

        private async ValueTask FillAsync(CancellationToken token)
        {
            if (end == buffer.Length)
            {
                if (start > 0)
                {
                    Buffer.BlockCopy(buffer, start, buffer, 0, end - start);
                    end -= start;
                    start = 0;
                }
                else Array.Resize(ref buffer, Math.Min(MaxFrame + 1024, buffer.Length * 2));
            }
            int n = await stream.ReadAsync(buffer.AsMemory(end), token).ConfigureAwait(false);
            if (n == 0) throw Invalid();
            end += n;
        }

        private async ValueTask<int> FindAsync(byte[] marker, int limit, CancellationToken token)
        {
            int offset = 0;
            while (true)
            {
                int match = buffer.AsSpan(start + offset, end - start - offset).IndexOf(marker);
                if (match >= 0 && offset + match <= limit) return offset + match;
                offset = Math.Max(0, end - start - marker.Length + 1);
                if (offset > limit) throw limit > MaxHeaders ? TooLarge() : Invalid();
                await FillAsync(token).ConfigureAwait(false);
            }
        }

        internal async Task<byte[]> NextAsync(CancellationToken token)
        {
            int remaining = MaxHeaders;
            int? length = null;
            bool headers = false;
            while (true)
            {
                int n = await FindAsync(Newline, remaining, token).ConfigureAwait(false);
                var line = Encoding.ASCII.GetString(buffer, start, n).Trim();
                start += n + 1;
                remaining -= n + 1;
                if (remaining < 0) throw Invalid();
                if (!headers)
                {
                    if (line.Length == 0) continue;
                    // 部分摄像机把前导短横线也写进 boundary 参数。
                    if (line == boundary && boundary.StartsWith("--", StringComparison.Ordinal)) delimiter = line;
                    if (line != delimiter) throw Invalid();
                    headers = true;
                    continue;
                }
                if (line.Length == 0) break;
                var parts = line.Split(':', 2, StringSplitOptions.TrimEntries);
                if (parts.Length != 2) throw Invalid();
                if (parts[0].Equals("Content-Length", StringComparison.OrdinalIgnoreCase))
                {
                    if (length.HasValue || !int.TryParse(parts[1], NumberStyles.None, CultureInfo.InvariantCulture,
                            out var size) || size < 4) throw Invalid();
                    if (size > MaxFrame) throw TooLarge();
                    length = size;
                }
                if (parts[0].Equals("Content-Type", StringComparison.OrdinalIgnoreCase) &&
                    !parts[1].Split(';', 2)[0].Trim().Equals("image/jpeg", StringComparison.OrdinalIgnoreCase))
                    throw Invalid();
            }
            if (length is int count)
            {
                while (end - start < count) await FillAsync(token).ConfigureAwait(false);
                var result = buffer.AsSpan(start, count).ToArray();
                start += count;
                return result;
            }
            int body = await FindAsync(Encoding.ASCII.GetBytes("\n" + delimiter), MaxFrame + 1, token)
                .ConfigureAwait(false);
            int sizeWithoutCr = body > 0 && buffer[start + body - 1] == '\r' ? body - 1 : body;
            if (sizeWithoutCr > MaxFrame) throw TooLarge();
            var image = buffer.AsSpan(start, sizeWithoutCr).ToArray();
            start += body + 1;
            return image;
        }
    }
}
