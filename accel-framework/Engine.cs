using System.Text;

namespace YuhubAccel;

internal static class Engine
{
    private static int StateRank(string state) => state switch
    {
        "GOOD" => 0,
        "WEAK" => 1,
        "BAD" => 2,
        _ => 3,
    };

    /// <summary>单域名择优：内置 IP 池 + DoH → TCP 初筛 → 并发 TLS/HTTP 复验</summary>
    public static async Task<Node> ResolveOneAsync(string host, CancellationToken ct = default)
    {
        var candidates = new List<string>();
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var ip in Config.Pool(host))
            if (seen.Add(ip)) candidates.Add(ip);
        foreach (var ip in await Net.DohAsync(host, ct).ConfigureAwait(false))
            if (seen.Add(ip)) candidates.Add(ip);

        // github.com 上这两个 IP 实测已被黑洞，直接剔除（FastGithub 同款）
        if (host == "github.com")
        {
            candidates.Remove("20.205.243.166");
            candidates.Remove("20.205.243.167");
        }

        if (candidates.Count == 0)
            return new Node(host, "") { State = "FAIL", Note = "无候选 IP" };

        var tcpTasks = candidates.Select(async ip =>
            (ip, ms: await Net.TcpDelayAsync(ip, 443, Config.TcpTimeoutMs, ct).ConfigureAwait(false)));
        var reach = (await Task.WhenAll(tcpTasks).ConfigureAwait(false))
            .Where(x => x.ms >= 0)
            .OrderBy(x => x.ms)
            .ToList();
        if (reach.Count == 0)
            return new Node(host, "") { State = "FAIL", Note = "全部候选 TCP 不可达" };

        string path = Config.ProbePath(host);
        var verify = await Task.WhenAll(
            reach.Take(Config.TopVerifyCount).Select(x =>
                Net.VerifyAsync(host, x.ip, path, Config.VerifyTimeoutMs, ct))).ConfigureAwait(false);

        var accepted = verify
            .Where(n => n.Acceptable)
            .OrderByDescending(n => n.Healthy)
            .ThenBy(n => n.Ms)
            .ToList();
        if (accepted.Count > 0) return accepted[0];

        // 没有通过的：保留一个最接近的供界面诊断（不会被写进 hosts）
        var diag = verify.OrderBy(n => StateRank(n.State)).ThenBy(n => n.Ms).First();
        if (string.IsNullOrEmpty(diag.Note)) diag.Note = "未通过复验";
        return diag;
    }

    /// <summary>并发探测全部加速域名（GitHub + Steam）；onNode 每完成一个回调（用于实时刷新界面）</summary>
    public static async Task<List<Node>> ProbeAllAsync(Action<Node>? onNode, CancellationToken ct = default)
    {
        var results = new Node[Config.ActiveDomains.Length];
        // 域名变多（GitHub+Steam 43 个）：并发 10 兼顾速度与握手风暴
        using var sem = new SemaphoreSlim(10);
        var tasks = Config.ActiveDomains.Select(async (host, idx) =>
        {
            await sem.WaitAsync(ct).ConfigureAwait(false);
            try
            {
                Node n;
                try { n = await ResolveOneAsync(host, ct).ConfigureAwait(false); }
                catch (Exception ex)
                {
                    n = new Node(host, "") { State = "FAIL", Note = "探测异常:" + ex.Message };
                }
                results[idx] = n;
                try { onNode?.Invoke(n); } catch { }
            }
            finally { sem.Release(); }
        }).ToArray();
        await Task.WhenAll(tasks).ConfigureAwait(false);
        return results.ToList();
    }

    /// <summary>按当前节点表生成 host→ip 映射（只收 Acceptable 的）</summary>
    public static Dictionary<string, string> MapFromNodes(IEnumerable<Node> nodes)
    {
        var map = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (var n in nodes)
            if (n.Acceptable && !string.IsNullOrWhiteSpace(n.Ip))
                map[n.Host] = n.Ip;
        return map;
    }

    /// <summary>巡检核心域名当前写入的 IP 是否仍 Acceptable；返回失效域名列表</summary>
    public static async Task<List<string>> HealthCheckAsync(
        IReadOnlyDictionary<string, string> applied, CancellationToken ct = default)
    {
        var bad = new List<string>();
        var checks = Config.ActiveCoreDomains.Select(async host =>
        {
            if (!applied.TryGetValue(host, out var ip) || string.IsNullOrWhiteSpace(ip))
                return (host, false);
            var node = await Net.VerifyAsync(host, ip, Config.ProbePath(host), 3000, ct)
                .ConfigureAwait(false);
            return (host, node.Acceptable);
        }).ToArray();
        foreach (var (host, ok) in await Task.WhenAll(checks).ConfigureAwait(false))
            if (!ok) bad.Add(host);
        return bad;
    }

    /// <summary>对失效域名重新择优；返回 (成功替换数量, 每个域名的更新后结果)</summary>
    public static async Task<(int fixedCount, Dictionary<string, Node> updated)> RepairAsync(
        Dictionary<string, string> applied, IReadOnlyList<string> broken,
        CancellationToken ct = default)
    {
        int fixedCount = 0;
        var updated = new Dictionary<string, Node>(StringComparer.OrdinalIgnoreCase);
        foreach (var host in broken)
        {
            Node node;
            try { node = await ResolveOneAsync(host, ct).ConfigureAwait(false); }
            catch (Exception ex)
            {
                node = new Node(host, "") { State = "FAIL", Note = "探测异常:" + ex.Message };
            }
            if (node.Acceptable && !string.IsNullOrWhiteSpace(node.Ip))
            {
                applied[host] = node.Ip;
                fixedCount++;
            }
            updated[host] = node;
        }
        return (fixedCount, updated);
    }

    public static void SaveCache(IReadOnlyDictionary<string, string> map)
    {
        try
        {
            Paths.EnsureDir();
            var sb = new StringBuilder();
            foreach (var kv in map)
                sb.Append(kv.Key).Append('\t').Append(kv.Value).Append('\n');
            File.WriteAllText(Paths.CachePath, sb.ToString(), new UTF8Encoding(false));
        }
        catch { }
    }
}
