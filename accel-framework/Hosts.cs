// YuhubAccel · hosts 读写（标记块 + 冲突规避 + 首次备份）
using System.Text;

namespace YuhubAccel;

internal static class Hosts
{
    public static string Path => Paths.HostsPath;
    public static string BackupPath => Path + ".yuhubaccel.bak";

    private static string Decode(byte[] bytes)
    {
        try { return new UTF8Encoding(false, true).GetString(bytes); }
        catch { return Encoding.Default.GetString(bytes); }
    }

    private static List<string> SplitLines(string text)
    {
        return text.Replace("\r\n", "\n").Replace('\r', '\n').Split('\n').ToList();
    }

    private static List<string> StripBlock(List<string> lines)
    {
        var outLines = new List<string>(lines.Count);
        bool inside = false;
        foreach (var line in lines)
        {
            string t = line.Trim();
            if (t == Config.MarkBegin) { inside = true; continue; }
            if (t == Config.MarkEnd) { if (inside) inside = false; continue; }
            if (!inside) outLines.Add(line);
        }
        return outLines;
    }

    private static List<string> RestoreConflicted(List<string> lines)
    {
        var outLines = new List<string>(lines.Count);
        foreach (var line in lines)
        {
            if (line.StartsWith(Config.ConflictPrefix, StringComparison.Ordinal))
                outLines.Add(line.Substring(Config.ConflictPrefix.Length));
            else
                outLines.Add(line);
        }
        return outLines;
    }

    private static bool IsConflictLine(string line, HashSet<string> managed)
    {
        string raw = line.Trim();
        if (raw.Length == 0 || raw.StartsWith("#")) return false;
        int hash = raw.IndexOf('#');
        if (hash >= 0) raw = raw.Substring(0, hash).Trim();
        if (raw.Length == 0) return false;
        var parts = raw.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length < 2) return false;
        for (int i = 1; i < parts.Length; i++)
        {
            string host = parts[i].Trim().TrimEnd('.').ToLowerInvariant();
            if (host.StartsWith("www.")) host = host.Substring(4);
            if (managed.Contains(host)) return true;
        }
        return false;
    }

    private static string FailMsg(Exception ex) =>
        ex is UnauthorizedAccessException || ex.Message.Contains("拒绝访问")
            ? "权限不足：写 hosts 需要管理员权限"
            : "hosts 写入失败：" + ex.Message;

    /// <summary>写入域名→IP 映射（替换旧块；其它软件占用的同域名行临时加 #YHA# 注释，Clean 时原样恢复）</summary>
    public static (bool ok, string msg, int conflicts) Apply(IReadOnlyDictionary<string, string> map)
    {
        if (map.Count == 0) return (false, "没有可写入的节点", 0);
        try
        {
            string text = File.Exists(Path) ? Decode(File.ReadAllBytes(Path)) : "";
            var lines = RestoreConflicted(StripBlock(SplitLines(text)));
            // 只临时注释「本次确实要写入」的域名：探测失败/跳过的域名如果已有
            // 其它加速器（如 Steam++）的 hosts 条目，必须原样保留，不能一起注释掉。
            var managed = new HashSet<string>(map.Keys, StringComparer.OrdinalIgnoreCase);
            int conflicts = 0;
            var outLines = new List<string>(lines.Count + map.Count + 5);
            foreach (var line in lines)
            {
                if (IsConflictLine(line, managed))
                {
                    outLines.Add(Config.ConflictPrefix + line);
                    conflicts++;
                }
                else
                {
                    outLines.Add(line);
                }
            }
            while (outLines.Count > 0 && outLines[^1].Trim().Length == 0)
                outLines.RemoveAt(outLines.Count - 1);
            if (outLines.Count > 0) outLines.Add("");
            outLines.Add(Config.MarkBegin);
            outLines.Add("# 由 YuhubAccel 维护的 GitHub / Steam 直连加速块（停止加速会自动移除；请勿手工编辑）");
            foreach (var host in Config.Domains)
                if (map.TryGetValue(host, out var ip) && !string.IsNullOrWhiteSpace(ip))
                    outLines.Add(ip + "\t" + host);
            outLines.Add(Config.MarkEnd);

            string result = string.Join("\r\n", outLines) + "\r\n";
            string? dir = System.IO.Path.GetDirectoryName(Path);
            if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
            try
            {
                if (File.Exists(Path) && !File.Exists(BackupPath))
                    File.Copy(Path, BackupPath, false);
            }
            catch { }
            File.WriteAllText(Path, result, new UTF8Encoding(false));
            return (true, $"已写入 {map.Count} 个域名" + (conflicts > 0 ? $"（临时规避冲突 {conflicts} 行）" : ""), conflicts);
        }
        catch (Exception ex)
        {
            return (false, FailMsg(ex), 0);
        }
    }

    /// <summary>移除本工具标记块 + 恢复被我们注释的冲突行（幂等）</summary>
    public static (bool ok, string msg) Clean()
    {
        try
        {
            if (!File.Exists(Path))
            {
                ClearDirty();
                return (true, "hosts 不存在，无需清理");
            }
            string text = Decode(File.ReadAllBytes(Path));
            var lines = RestoreConflicted(StripBlock(SplitLines(text)));
            while (lines.Count > 0 && lines[^1].Trim().Length == 0)
                lines.RemoveAt(lines.Count - 1);
            string result = lines.Count == 0 ? "" : string.Join("\r\n", lines) + "\r\n";
            File.WriteAllText(Path, result, new UTF8Encoding(false));
            ClearDirty();
            return (true, "已清除 hosts 中的加速记录");
        }
        catch (Exception ex)
        {
            return (false, FailMsg(ex));
        }
    }

    /// <summary>hosts 中是否存在与 map 完全一致的块、且没有新出现的活跃冲突行</summary>
    public static bool BlockMatches(IReadOnlyDictionary<string, string> map)
    {
        try
        {
            if (!File.Exists(Path) || map.Count == 0) return false;
            var lines = SplitLines(Decode(File.ReadAllBytes(Path)));
            // 只看本次写入域名的新增冲突；未写入域名的既有 hosts 行不归我们管
            var managed = new HashSet<string>(map.Keys, StringComparer.OrdinalIgnoreCase);
            bool inside = false, sawBegin = false, sawEnd = false;
            var entries = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var line in lines)
            {
                string t = line.Trim();
                if (t == Config.MarkBegin) { inside = true; sawBegin = true; continue; }
                if (t == Config.MarkEnd && inside) { inside = false; sawEnd = true; continue; }
                if (inside)
                {
                    if (t.Length == 0 || t.StartsWith("#")) continue;
                    var parts = t.Split(new[] { ' ', '\t' }, StringSplitOptions.RemoveEmptyEntries);
                    if (parts.Length >= 2) entries.Add(parts[0] + " " + parts[1].ToLowerInvariant());
                }
                else if (IsConflictLine(line, managed))
                {
                    return false;
                }
            }
            if (!sawBegin || !sawEnd) return false;
            var expected = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var host in Config.Domains)
                if (map.TryGetValue(host, out var ip) && !string.IsNullOrWhiteSpace(ip))
                    expected.Add(ip + " " + host.ToLowerInvariant());
            return entries.SetEquals(expected);
        }
        catch { return false; }
    }

    // ---- 脏标记：写 hosts 成功即落盘，Clean 成功才抹掉 ----
    public static void MarkDirty()
    {
        try
        {
            Paths.EnsureDir();
            File.WriteAllText(Paths.DirtyPath, Environment.ProcessId.ToString(), new UTF8Encoding(false));
        }
        catch { }
    }

    public static void ClearDirty()
    {
        try { if (File.Exists(Paths.DirtyPath)) File.Delete(Paths.DirtyPath); } catch { }
    }
}
