// YuhubAccel · 离线自检（hosts 读写/冲突恢复/备份/状态转义/配置）
using System.Text;

namespace YuhubAccel;

internal static class SelfTest
{
    public static int Run()
    {
        int pass = 0, fail = 0;
        void Check(string name, bool ok, string detail = "")
        {
            if (ok) { pass++; Console.WriteLine("[OK]   " + name); }
            else { fail++; Console.WriteLine("[FAIL] " + name + (detail.Length > 0 ? "  --  " + detail : "")); }
        }

        string box = Path.Combine(Path.GetTempPath(), "yuhub_accel_selftest_" + Environment.ProcessId);
        string hosts = Path.Combine(box, "hosts");
        string stateDir = Path.Combine(box, "state");
        string? oldHostsEnv = Environment.GetEnvironmentVariable("YUHUB_ACCEL_HOSTS");
        string? oldDirEnv = Environment.GetEnvironmentVariable("YUHUB_ACCEL_DIR");
        try
        {
            Directory.CreateDirectory(box);
            Environment.SetEnvironmentVariable("YUHUB_ACCEL_HOSTS", hosts);
            Environment.SetEnvironmentVariable("YUHUB_ACCEL_DIR", stateDir);

            string original =
                "127.0.0.1 localhost\r\n" +
                "# user comment\r\n" +
                "140.82.112.3 github.com\r\n" +
                "1.2.3.4 api.steampowered.com\r\n" +
                "1.2.3.4 example.com\r\n";
            File.WriteAllText(hosts, original, new UTF8Encoding(false));

            var map = new Dictionary<string, string>
            {
                ["github.com"] = "20.27.177.113",
                ["api.github.com"] = "20.205.243.168",
                ["raw.githubusercontent.com"] = "185.199.108.133",
            };
            var r1 = Hosts.Apply(map);
            Check("Hosts.Apply 成功", r1.ok && r1.conflicts == 1, $"{r1.ok} conflicts={r1.conflicts} {r1.msg}");
            string after = File.ReadAllText(hosts);
            Check("写入自有标记块与映射",
                after.Contains(Config.MarkBegin) && after.Contains("20.27.177.113\tgithub.com"));
            Check("冲突行被临时注释",
                after.Contains(Config.ConflictPrefix + "140.82.112.3 github.com"));
            Check("未写入域名的既有 hosts 行保持不动（不误伤 Steam++/其它加速器）",
                after.Contains("\r\n1.2.3.4 api.steampowered.com\r\n") &&
                !after.Contains(Config.ConflictPrefix + "1.2.3.4 api.steampowered.com"));
            Check("无关行保持不变",
                after.Contains("1.2.3.4 example.com") && after.Contains("# user comment"));
            Check("BlockMatches 识别当前块", Hosts.BlockMatches(map));
            Check("首次备份保存原文",
                File.Exists(Hosts.BackupPath) && File.ReadAllText(Hosts.BackupPath) == original);

            var map2 = new Dictionary<string, string>(map) { ["github.com"] = "20.27.177.115" };
            var r2 = Hosts.Apply(map2);
            string after2 = File.ReadAllText(hosts);
            Check("重写块替换旧映射",
                r2.ok && after2.Contains("20.27.177.115\tgithub.com") && !after2.Contains("20.27.177.113\tgithub.com"));
            Check("重写不覆盖首次备份", File.ReadAllText(Hosts.BackupPath) == original);
            Check("旧映射不能匹配新 map", !Hosts.BlockMatches(map) && Hosts.BlockMatches(map2));

            var rc = Hosts.Clean();
            string cleaned = File.ReadAllText(hosts);
            Check("Clean 移除标记块并恢复冲突行",
                rc.ok && !cleaned.Contains(Config.MarkBegin) &&
                !cleaned.Contains(Config.ConflictPrefix) &&
                cleaned.Contains("140.82.112.3 github.com") &&
                cleaned.Contains("1.2.3.4 api.steampowered.com") &&
                cleaned.Contains("1.2.3.4 example.com"));
            Check("Clean 幂等", Hosts.Clean().ok && Hosts.Clean().ok);

            // 外部删除块/新增冲突 → BlockMatches 返回 false（触发自愈）
            Hosts.Apply(map);
            File.WriteAllText(hosts, "1.1.1.1 github.com\r\n", new UTF8Encoding(false));
            Check("hosts 被外部改写后能识别失配", !Hosts.BlockMatches(map));

            Check("域名表完整",
                Config.Domains.Length == 43 &&
                Config.Domains.Contains("github.com") &&
                Config.Domains.Contains("raw.githubusercontent.com") &&
                Config.Domains.Contains("store.steampowered.com") &&
                Config.Domains.Contains("steamcommunity.com") &&
                Config.Domains.Contains("api.steampowered.com") &&
                Config.Domains.Contains("cdn.akamai.steamstatic.com") &&
                Config.Domains.Contains("store.akamai.steamstatic.com") &&
                Config.Domains.Contains("avatars.akamai.steamstatic.com") &&
                Config.Domains.Contains("media.steampowered.com") &&
                Config.Domains.Contains("steamcdn-a.akamaihd.net"));
            Check("网页型域名严格判定",
                Config.IsStrict("github.com") && Config.IsStrict("api.github.com") &&
                !Config.IsStrict("raw.githubusercontent.com") &&
                Config.IsStrict("store.steampowered.com") &&
                Config.IsStrict("steamcommunity.com") &&
                !Config.IsStrict("api.steampowered.com") &&
                !Config.IsStrict("cdn.akamai.steamstatic.com"));
            Check("Steam/非 GitHub 域名不误用 GitHub 内置 IP 池",
                Config.Pool("cdn.akamai.steamstatic.com").Length == 0 &&
                Config.Pool("store.steampowered.com").Length == 0 &&
                Config.Pool("raw.githubusercontent.com").Contains("185.199.108.133"));
            Check("Steam WEAK 资源域可接受、严格网页域拒绝 WEAK",
                new Node("api.steampowered.com", "1.1.1.1") { State = "WEAK" }.Acceptable &&
                !new Node("store.steampowered.com", "1.1.1.1") { State = "WEAK" }.Acceptable);
            Check("复验路径 github.com=/login",
                Config.ProbePath("github.com") == "/login" &&
                Config.ProbePath("api.github.com") == "/");

            var doc = new StatusDoc
            {
                State = "active",
                Message = "测试\"引号\"\n换行",
                Pid = 123,
                Domains = new List<Node>
                {
                    new Node("github.com", "20.27.177.113")
                    { Ms = 88, Code = 200, State = "GOOD", Note = "" },
                },
            };
            StatusStore.Save(doc);
            string raw = StatusStore.ReadRaw();
            Check("status.json 原子写入与转义",
                raw.Contains("\"state\":\"active\"") && raw.Contains("20.27.177.113") &&
                raw.Contains("\\\"引号\\\"") && raw.Contains("\\n换行"));
            Check("status 目录使用隔离路径", raw.Length > 0 && File.Exists(Path.Combine(stateDir, "status.json")));

            Config.ConfigureTargets(true, false);
            Check("目标筛选：仅 GitHub 21 域 / 核心 5",
                Config.ActiveDomains.Length == 21 &&
                Config.ActiveDomains.Contains("github.com") &&
                !Config.ActiveDomains.Contains("store.steampowered.com") &&
                Config.ActiveCoreDomains.Length == 5);
            Config.ConfigureTargets(false, true);
            Check("目标筛选：仅 Steam 22 域 / 核心 4",
                Config.ActiveDomains.Length == 22 &&
                Config.ActiveDomains.Contains("store.steampowered.com") &&
                !Config.ActiveDomains.Contains("github.com") &&
                Config.ActiveCoreDomains.Length == 4);
            Config.ConfigureTargets(false, false);
            Check("目标筛选：都不选为空（无法加速）",
                Config.ActiveDomains.Length == 0 && Config.ActiveCoreDomains.Length == 0);
            Config.ConfigureTargets(true, true);
            Check("目标筛选：两者同时=43 域 / 核心 9",
                Config.ActiveDomains.Length == 43 && Config.ActiveCoreDomains.Length == 9);
        }
        catch (Exception ex)
        {
            Check("自检异常", false, ex.GetType().Name + ": " + ex.Message);
        }
        finally
        {
            Environment.SetEnvironmentVariable("YUHUB_ACCEL_HOSTS", oldHostsEnv);
            Environment.SetEnvironmentVariable("YUHUB_ACCEL_DIR", oldDirEnv);
            try { Directory.Delete(box, true); } catch { }
        }

        Console.WriteLine($"selftest: {pass} passed, {fail} failed");
        return fail == 0 ? 0 : 1;
    }
}
