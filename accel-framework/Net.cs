using System.Diagnostics;
using System.Net;
using System.Net.Http;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Text;
using System.Text.RegularExpressions;

namespace YuhubAccel;

internal static class Net
{
    private static readonly HttpClient Http = CreateHttp();

    private static HttpClient CreateHttp()
    {
        var handler = new SocketsHttpHandler
        {
            UseProxy = false,
            AutomaticDecompression = DecompressionMethods.GZip | DecompressionMethods.Deflate,
            ConnectTimeout = TimeSpan.FromSeconds(1.5),
        };
        return new HttpClient(handler) { Timeout = TimeSpan.FromSeconds(2) };
    }

    private static string Short(string? s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        string one = s!.Replace("\r", " ").Replace("\n", " ").Trim();
        return one.Length > 72 ? one.Substring(0, 72) + "…" : one;
    }

    /// <summary>阿里 / 腾讯 DoH 解析 A 记录（并发、不读系统 DNS，避开污染）</summary>
    public static async Task<List<string>> DohAsync(string host, CancellationToken ct = default)
    {
        string[] urls =
        {
            "https://dns.alidns.com/resolve?name=" + host + "&type=A",
            "https://doh.pub/dns-query?name=" + host + "&type=A",
        };

        async Task<string[]> OneAsync(string url)
        {
            try
            {
                using var req = new HttpRequestMessage(HttpMethod.Get, url);
                req.Headers.TryAddWithoutValidation("Accept", "application/dns-json");
                req.Headers.TryAddWithoutValidation("User-Agent", Config.UA);
                using var resp = await Http.SendAsync(req, HttpCompletionOption.ResponseContentRead, ct)
                    .ConfigureAwait(false);
                if (!resp.IsSuccessStatusCode) return Array.Empty<string>();
                string body = await resp.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
                var list = new List<string>();
                foreach (Match m in Regex.Matches(body,
                             "\"data\"\\s*:\\s*\"([0-9]{1,3}(?:\\.[0-9]{1,3}){3})\""))
                {
                    string ip = m.Groups[1].Value;
                    if (IPAddress.TryParse(ip, out _)) list.Add(ip);
                }
                return list.ToArray();
            }
            catch { return Array.Empty<string>(); }
        }

        var all = await Task.WhenAll(OneAsync(urls[0]), OneAsync(urls[1])).ConfigureAwait(false);
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var outList = new List<string>();
        foreach (var arr in all)
            foreach (var ip in arr)
                if (seen.Add(ip)) outList.Add(ip);
        return outList;
    }

    /// <summary>TCP 443 连接耗时（毫秒）；失败/超时返回 -1</summary>
    public static async Task<int> TcpDelayAsync(string ip, int port, int timeoutMs, CancellationToken ct)
    {
        if (!IPAddress.TryParse(ip, out var addr)) return -1;
        var sw = Stopwatch.StartNew();
        using var tcp = new TcpClient(AddressFamily.InterNetwork);
        tcp.NoDelay = true;
        try
        {
            using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            cts.CancelAfter(timeoutMs);
            await tcp.ConnectAsync(addr, port).WaitAsync(cts.Token).ConfigureAwait(false);
            return (int)sw.ElapsedMilliseconds;
        }
        catch { return -1; }
    }

    /// <summary>
    /// TLS 握手 + HTTP GET 复验（SNI=host，系统证书正常校验）。
    /// GOOD=2xx~3xx；WEAK=403/404；BAD=其他状态或 github.com 内容指纹不符；
    /// FAIL=TCP/TLS/读写失败。
    /// 注意：node.Ms 记录的是 TCP 连接延迟（真实延迟），不是整段 TLS+GET 耗时；
    /// 非 github.com 域名读到响应头即停止（不读大页面 body），测速更快也不易超时。
    /// </summary>
    public static async Task<Node> VerifyAsync(string host, string ip, string path,
        int timeoutMs, CancellationToken ct = default)
    {
        var node = new Node(host, ip);
        if (!IPAddress.TryParse(ip, out var addr))
        {
            node.State = "FAIL";
            node.Note = "无效 IP";
            return node;
        }

        var sw = Stopwatch.StartNew();
        using var cts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        cts.CancelAfter(timeoutMs);
        var token = cts.Token;
        int tcpMs = 0;

        try
        {
            using var tcp = new TcpClient(AddressFamily.InterNetwork);
            tcp.NoDelay = true;
            try
            {
                await tcp.ConnectAsync(addr, 443).WaitAsync(token).ConfigureAwait(false);
            }
            catch (Exception ex)
            {
                node.State = "FAIL";
                node.Ms = (int)sw.ElapsedMilliseconds;
                node.Note = "TCP " + (token.IsCancellationRequested ? "超时" : Short(ex.Message));
                return node;
            }

            tcpMs = Math.Max(1, (int)sw.ElapsedMilliseconds);
            using var ssl = new SslStream(tcp.GetStream(), false);
            try
            {
                await ssl.AuthenticateAsClientAsync(new SslClientAuthenticationOptions
                {
                    TargetHost = host,
                    EnabledSslProtocols = SslProtocols.Tls12 | SslProtocols.Tls13,
                }, token).ConfigureAwait(false);
            }
            catch (Exception ex)
            {
                node.State = "FAIL";
                node.Ms = tcpMs;
                node.Note = "TLS " + (token.IsCancellationRequested ? "超时" : Short(ex.Message));
                return node;
            }

            string p = string.IsNullOrEmpty(path) ? "/" : path;
            string req = "GET " + p + " HTTP/1.1\r\n" +
                         "Host: " + host + "\r\n" +
                         "User-Agent: " + Config.UA + "\r\n" +
                         "Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8\r\n" +
                         "Accept-Language: zh-CN,zh;q=0.9,en;q=0.8\r\n" +
                         "Connection: close\r\n\r\n";
            try
            {
                byte[] bytes = Encoding.ASCII.GetBytes(req);
                await ssl.WriteAsync(bytes, token).ConfigureAwait(false);
                await ssl.FlushAsync(token).ConfigureAwait(false);
            }
            catch (Exception ex)
            {
                node.State = "FAIL";
                node.Ms = tcpMs;
                node.Note = "发送 " + (token.IsCancellationRequested ? "超时" : Short(ex.Message));
                return node;
            }

            var ms = new MemoryStream();
            var buf = new byte[4096];
            bool needBody = host == "github.com";   // 仅 github.com 需要读 body 做内容指纹
            try
            {
                while (ms.Length < 16384)
                {
                    int n = await ssl.ReadAsync(buf.AsMemory(0, buf.Length), token).ConfigureAwait(false);
                    if (n <= 0) break;
                    ms.Write(buf, 0, n);
                    if (!needBody)
                    {
                        // 非 GitHub 域名只需要状态码：响应头一到就停，不下载页面 body
                        string sofar = Encoding.ASCII.GetString(ms.ToArray());
                        if (sofar.IndexOf("\r\n\r\n", StringComparison.Ordinal) >= 0) break;
                    }
                }
            }
            catch (Exception ex)
            {
                if (ms.Length == 0)
                {
                    node.State = "FAIL";
                    node.Ms = tcpMs;
                    node.Note = "读取 " + (token.IsCancellationRequested ? "超时" : Short(ex.Message));
                    return node;
                }
                // 已读到部分响应（常见：响应体读完但连接未及时关闭）— 继续按已有内容判定
            }

            node.Ms = tcpMs;
            string text = Encoding.UTF8.GetString(ms.ToArray());
            int sep = text.IndexOf("\r\n\r\n", StringComparison.Ordinal);
            string head = sep >= 0 ? text.Substring(0, sep) : text;
            string body = sep >= 0 ? text.Substring(sep + 4) : "";
            int nl = head.IndexOf("\r\n", StringComparison.Ordinal);
            string firstLine = nl >= 0 ? head.Substring(0, nl) : head;
            int code = 0;
            var parts = firstLine.Split(' ', StringSplitOptions.RemoveEmptyEntries);
            if (parts.Length >= 2) int.TryParse(parts[1], out code);
            node.Code = code;

            if (code >= 200 && code < 400) node.State = "GOOD";
            else if (code == 403 || code == 404) node.State = "WEAK";
            else node.State = "BAD";

            // github.com 是网页型域名：2xx 也要确认内容确实是 GitHub，不是劫持页/广告页
            if (node.State == "GOOD" && host == "github.com")
            {
                string lower = body.ToLowerInvariant();
                if (!lower.Contains("github") && !lower.Contains("octocat"))
                {
                    node.State = "BAD";
                    node.Note = "HTTP " + code + "，内容非 GitHub 页面";
                    return node;
                }
            }

            if (node.State == "WEAK") node.Note = "HTTP " + code +
                (Config.IsStrict(host) ? "（网页型域名不接受）" : "（资源域名可接受）");
            else if (node.State == "BAD") node.Note = "HTTP " + code;
            return node;
        }
        catch (Exception ex)
        {
            node.State = "FAIL";
            node.Ms = tcpMs > 0 ? tcpMs : (int)sw.ElapsedMilliseconds;
            node.Note = token.IsCancellationRequested ? "超时" : Short(ex.Message);
            return node;
        }
    }
}
