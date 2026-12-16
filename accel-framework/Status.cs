using System.Text;

namespace YuhubAccel;

/// <summary>供 Yuhub 界面轮询的单行 JSON 状态文件</summary>
internal sealed class StatusDoc
{
    public string Engine { get; set; } = Config.Engine;
    public string State { get; set; } = "stopped";
    public string Message { get; set; } = "";
    public int Pid { get; set; }
    public long Updated { get; set; }
    public long Started { get; set; }
    public int Round { get; set; }
    public int HostsApplied { get; set; }
    public int CoreOk { get; set; }
    public int CoreTotal { get; set; } = Config.ActiveCoreDomains.Length;
    public List<Node> Domains { get; set; } = new();
}

internal static class StatusStore
{
    public static long Now() => DateTimeOffset.UtcNow.ToUnixTimeSeconds();

    public static string Esc(string? s)
    {
        if (string.IsNullOrEmpty(s)) return "";
        var sb = new StringBuilder(s!.Length + 8);
        foreach (char c in s)
        {
            switch (c)
            {
                case '\\': sb.Append("\\\\"); break;
                case '"': sb.Append("\\\""); break;
                case '\n': sb.Append("\\n"); break;
                case '\r': sb.Append("\\r"); break;
                case '\t': sb.Append("\\t"); break;
                default:
                    if (c < 0x20) sb.Append("\\u").Append(((int)c).ToString("x4"));
                    else sb.Append(c);
                    break;
            }
        }
        return sb.ToString();
    }

    private static void AppendNode(StringBuilder sb, Node n)
    {
        sb.Append('{');
        sb.Append("\"host\":\"").Append(Esc(n.Host)).Append("\",");
        sb.Append("\"ip\":\"").Append(Esc(n.Ip)).Append("\",");
        sb.Append("\"ms\":").Append(n.Ms).Append(',');
        sb.Append("\"code\":").Append(n.Code).Append(',');
        sb.Append("\"state\":\"").Append(Esc(n.State)).Append("\",");
        sb.Append("\"note\":\"").Append(Esc(n.Note)).Append("\"");
        sb.Append('}');
    }

    public static string ToJson(StatusDoc d)
    {
        var sb = new StringBuilder(4096);
        sb.Append('{');
        sb.Append("\"engine\":\"").Append(Esc(d.Engine)).Append("\",");
        sb.Append("\"state\":\"").Append(Esc(d.State)).Append("\",");
        sb.Append("\"message\":\"").Append(Esc(d.Message)).Append("\",");
        sb.Append("\"pid\":").Append(d.Pid).Append(',');
        sb.Append("\"updated\":").Append(d.Updated == 0 ? Now() : d.Updated).Append(',');
        sb.Append("\"started\":").Append(d.Started).Append(',');
        sb.Append("\"round\":").Append(d.Round).Append(',');
        sb.Append("\"hosts_applied\":").Append(d.HostsApplied).Append(',');
        sb.Append("\"core_ok\":").Append(d.CoreOk).Append(',');
        sb.Append("\"core_total\":").Append(d.CoreTotal).Append(',');
        sb.Append("\"domains\":[");
        for (int i = 0; i < d.Domains.Count; i++)
        {
            if (i > 0) sb.Append(',');
            AppendNode(sb, d.Domains[i]);
        }
        sb.Append("]}");
        return sb.ToString();
    }

    public static void Save(StatusDoc d)
    {
        try
        {
            Paths.EnsureDir();
            d.Updated = Now();
            string tmp = Paths.StatusPath + ".tmp";
            File.WriteAllText(tmp, ToJson(d), new UTF8Encoding(false));
            File.Move(tmp, Paths.StatusPath, true);
        }
        catch { }
    }

    public static string ReadRaw()
    {
        try
        {
            if (File.Exists(Paths.StatusPath))
                return File.ReadAllText(Paths.StatusPath, Encoding.UTF8);
        }
        catch { }
        return "{\"engine\":\"github-hosts-direct\",\"state\":\"stopped\",\"message\":\"\",\"domains\":[]}";
    }
}
