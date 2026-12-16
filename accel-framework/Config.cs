// YuhubAccel · 直连 hosts 加速配置（GitHub + Steam）
//
// 规则/域名/IP 池与验证流程参考 FastGithub（https://github.com/Yoolk233/FastGithub，
// MIT License，Copyright (c) Yoolk233；思路亦参考 dotnetcore/FastGithub）。
// 本文件为 Yuhub 非商用内部实现，按其许可保留来源说明。

namespace YuhubAccel;

internal static class Config
{
    public const string Version = "2.0.0";
    public const string Engine = "github-hosts-direct";

    /// <summary>hosts 加速块标记（与旧版 YuhubAccel 兼容，便于清理历史残留）</summary>
    public const string MarkBegin = "# >>> YuhubAccel v1 >>>";
    public const string MarkEnd = "# <<< YuhubAccel <<<";

    /// <summary>与其它软件冲突行临时注释掉的专属前缀</summary>
    public const string ConflictPrefix = "#YHA# ";

    public const string UA =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) " +
        "Chrome/131.0.0.0 Safari/537.36";

    /// <summary>GitHub 直连加速域名（21 个）</summary>
    public static readonly string[] GithubDomains =
    {
        "github.com",
        "api.github.com",
        "raw.githubusercontent.com",
        "gist.github.com",
        "gist.githubusercontent.com",
        "codeload.github.com",
        "objects.githubusercontent.com",
        "avatars.githubusercontent.com",
        "avatars0.githubusercontent.com",
        "avatars1.githubusercontent.com",
        "camo.githubusercontent.com",
        "user-images.githubusercontent.com",
        "private-user-images.githubusercontent.com",
        "cloud.githubusercontent.com",
        "media.githubusercontent.com",
        "raw.github.com",
        "github.githubassets.com",
        "github.io",
        "pages.github.com",
        "education.github.com",
        "uploads.github.com",
    };

    /// <summary>Steam 直连加速域名（22 个，只走 hosts）</summary>
    public static readonly string[] SteamDomains =
    {
        "store.steampowered.com",
        "steamcommunity.com",
        "login.steampowered.com",
        "help.steampowered.com",
        "checkout.steampowered.com",
        "api.steampowered.com",
        "steam-chat.com",
        "www.steamcommunity.com",
        "steamuserimages-a.akamaihd.net",
        "steamusercontent-a.akamaihd.net",
        "steamcdn-a.akamaihd.net",
        "media.steampowered.com",
        "cdn.akamai.steamstatic.com",
        "cdn.cloudflare.steamstatic.com",
        "community.akamai.steamstatic.com",
        "community.steamstatic.com",
        "store.akamai.steamstatic.com",
        "store.cloudflare.steamstatic.com",
        "shared.akamai.steamstatic.com",
        "shared.cloudflare.steamstatic.com",
        "avatars.akamai.steamstatic.com",
        "avatars.steamstatic.com",
    };

    /// <summary>全部域名（自检 / 默认目标）</summary>
    public static readonly string[] Domains =
        GithubDomains.Concat(SteamDomains).ToArray();

    /// <summary>核心巡检域名（45 秒一轮）：GitHub 原有 5 个 + Steam 4 个关键域</summary>
    public static readonly string[] CoreGithubDomains =
    {
        "github.com",
        "api.github.com",
        "codeload.github.com",
        "raw.githubusercontent.com",
        "github.githubassets.com",
    };

    public static readonly string[] CoreSteamDomains =
    {
        "store.steampowered.com",
        "login.steampowered.com",
        "api.steampowered.com",
        "store.akamai.steamstatic.com",
    };

    public static readonly string[] CoreDomains =
        CoreGithubDomains.Concat(CoreSteamDomains).ToArray();

    /// <summary>本次运行实际启用的域名 / 核心巡检集（由 --targets 设置）</summary>
    public static string[] ActiveDomains { get; private set; } = Domains;
    public static string[] ActiveCoreDomains { get; private set; } = CoreDomains;

    /// <summary>按 UI 选择设置本次加速目标；两个都 false 时 ActiveDomains 为空（调用方应拒绝启动）</summary>
    public static void ConfigureTargets(bool github, bool steam)
    {
        var list = new List<string>();
        if (github) list.AddRange(GithubDomains);
        if (steam) list.AddRange(SteamDomains);
        ActiveDomains = list.ToArray();
        var core = new List<string>();
        if (github) core.AddRange(CoreGithubDomains);
        if (steam) core.AddRange(CoreSteamDomains);
        ActiveCoreDomains = core.ToArray();
    }

    /// <summary>
    /// 网页型域名：hosts 里写错一个 IP 浏览器就是整站 404 / 打不开，
    /// 只有复验出 2xx~3xx 才允许写入；资源类域名可接受 403/404（WEAK）。
    /// </summary>
    public static bool IsStrict(string host)
    {
        return host == "github.com"
            || host == "api.github.com"
            || host == "gist.github.com"
            || host == "github.io"
            // Steam 网页型域名：只接受 2xx~3xx，避免被劫持/错误页写进 hosts
            || host == "store.steampowered.com"
            || host == "steamcommunity.com"
            || host == "www.steamcommunity.com"
            || host == "login.steampowered.com"
            || host == "help.steampowered.com"
            || host == "checkout.steampowered.com";
    }

    /// <summary>复验路径：github.com 用真实登录页，其余用根路径</summary>
    public static string ProbePath(string host)
        => host == "github.com" ? "/login" : "/";

    /// <summary>每个域名的内置候选 IP 池（会再与 DoH 结果合并）</summary>
    public static string[] Pool(string host)
    {
        switch (host)
        {
            case "github.com":
                return new[]
                {
                    "20.27.177.113", "20.27.177.115", "20.27.177.116", "20.233.83.145",
                    "140.82.112.3", "140.82.113.3", "140.82.114.3", "4.237.22.38",
                    "20.200.245.247", "20.207.73.82", "20.26.156.215",
                };
            case "api.github.com":
                return new[]
                {
                    "20.205.243.168", "20.27.177.116", "140.82.112.6", "140.82.113.6",
                    "140.82.114.6", "140.82.116.6",
                };
            case "codeload.github.com":
                return new[]
                {
                    "20.205.243.165", "20.27.177.115", "140.82.112.9", "140.82.113.9",
                    "140.82.114.9",
                };
            case "gist.github.com":
                return new[]
                {
                    "20.205.243.166", "20.205.243.167", "20.27.177.113", "140.82.112.3",
                    "140.82.113.3", "140.82.114.3", "20.200.245.247",
                };
            case "education.github.com":
                return new[] { "140.82.114.22", "140.82.113.21" };
            case "uploads.github.com":
                return new[] { "20.205.243.161" };
            case "github.githubassets.com":
                return new[]
                {
                    "185.199.108.215", "185.199.109.215", "185.199.110.215",
                    "185.199.111.215",
                };
            case "github.io":
            case "pages.github.com":
                return new[]
                {
                    "185.199.108.153", "185.199.109.153", "185.199.110.153",
                    "185.199.111.153",
                };
            default:
                // GitHub 资源域沿用原内置池；Steam 等其它域名不塞 GitHub IP，
                // 完全交给 DoH + 内置池（Steam 不硬编码跨区 CDN IP，避免过期误伤）
                if (host.EndsWith("githubusercontent.com", StringComparison.OrdinalIgnoreCase)
                    || host.EndsWith("github.com", StringComparison.OrdinalIgnoreCase)
                    || host.EndsWith("githubassets.com", StringComparison.OrdinalIgnoreCase)
                    || host == "github.io")
                {
                    return new[]
                    {
                        "185.199.108.133", "185.199.109.133", "185.199.110.133",
                        "185.199.111.133",
                    };
                }
                return Array.Empty<string>();
        }
    }

    public const int TcpTimeoutMs = 1200;
    public const int VerifyTimeoutMs = 4000;
    public const int TopVerifyCount = 6;
    public const int HealthIntervalMs = 45000;
    public const int SelfHealIntervalMs = 5000;
    public const int RetryNoNodesMs = 45000;
}
