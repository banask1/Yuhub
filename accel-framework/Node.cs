namespace YuhubAccel;

/// <summary>单个域名的一次节点探测结果</summary>
internal sealed class Node
{
    public string Host { get; set; } = "";
    public string Ip { get; set; } = "";
    public int Ms { get; set; }
    public int Code { get; set; }
    /// <summary>GOOD(2xx-3xx) / WEAK(403/404) / BAD(其他状态) / FAIL(连接或TLS失败) / --(未测)</summary>
    public string State { get; set; } = "--";
    public string Note { get; set; } = "";

    public Node() { }

    public Node(string host, string ip)
    {
        Host = host;
        Ip = ip;
        State = "--";
    }

    public bool Healthy => State == "GOOD";
    public bool Usable => State == "GOOD" || State == "WEAK";
    public bool Acceptable => Config.IsStrict(Host) ? Healthy : Usable;
}
