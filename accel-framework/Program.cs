// YuhubAccel · 命令行入口（GitHub + Steam 直连 hosts 加速引擎）
//
// 用法：
//   YuhubAccel serve [--no-hosts] [--once]   常驻：测速→写 hosts→45s 巡检/自动换节点→hosts 自愈
//   YuhubAccel apply [--no-hosts]            一次性：测速并写 hosts（自检/脚本用）
//   YuhubAccel probe                        只测速，输出 JSON（不改 hosts）
//   YuhubAccel hosts-clean                  移除加速块并恢复冲突行
//   YuhubAccel status                       打印 status.json
//   YuhubAccel selftest                     离线自检 hosts/状态/配置
//
// 参考 FastGithub (MIT) 的验证与自愈设计，独立重写为无代理、无 CA 的直连方案。

using System.Text;

namespace YuhubAccel;

internal static class Program
{
    private static int Main(string[] args)
    {
        try { Console.OutputEncoding = new UTF8Encoding(false); } catch { }
        string cmd = args.Length > 0 ? args[0].TrimStart('-').ToLowerInvariant() : "help";
        if (!TryApplyTargets(args, cmd))
        {
            return 2;
        }
        try
        {
            return cmd switch
            {
                "serve" => RunServeAsync(args).GetAwaiter().GetResult(),
                "apply" => RunApplyAsync(args).GetAwaiter().GetResult(),
                "probe" => RunProbeAsync().GetAwaiter().GetResult(),
                "hosts-clean" => RunHostsClean(),
                "status" => RunStatus(),
                "selftest" => SelfTest.Run(),
                "help" or "" => Help(),
                _ => Unknown(cmd),
            };
        }
        catch (Exception ex)
        {
            string msg = $"EXC {cmd}：{ex.GetType().Name}: {ex.Message}";
            try { Console.Error.WriteLine(msg); } catch { }
            try { Log.Write(msg); } catch { }
            if (cmd == "serve" || cmd == "apply")
            {
                try
                {
                    var (ok, m) = Hosts.Clean();
                    Log.Write(ok ? "异常退出：已还原 hosts" : "异常退出：hosts 还原失败：" + m);
                }
                catch { }
                try
                {
                    StatusStore.Save(new StatusDoc
                    {
                        State = "failed",
                        Message = msg,
                        Pid = Environment.ProcessId,
                    });
                }
                catch { }
            }
            return 8;
        }
    }

    /// <summary>解析 --targets github,steam（未给默认两者全开；显式空/全未知则拒绝启动）。</summary>
    private static bool TryApplyTargets(string[] args, string cmd)
    {
        string? spec = null;
        for (int i = 0; i < args.Length; i++)
        {
            if (string.Equals(args[i], "--targets", StringComparison.OrdinalIgnoreCase) && i + 1 < args.Length)
            {
                spec = args[i + 1];
                break;
            }
            if (args[i].StartsWith("--targets=", StringComparison.OrdinalIgnoreCase))
            {
                spec = args[i].Substring("--targets=".Length);
                break;
            }
        }
        bool gh = true, steam = true;
        if (spec != null)
        {
            var parts = spec.Split(',', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
            gh = parts.Any(p => string.Equals(p, "github", StringComparison.OrdinalIgnoreCase));
            steam = parts.Any(p => string.Equals(p, "steam", StringComparison.OrdinalIgnoreCase));
            if (!gh && !steam)
            {
                Console.WriteLine("未选择加速项目：--targets 至少包含 github 或 steam");
                return false;
            }
        }
        Config.ConfigureTargets(gh, steam);
        if (cmd == "serve" || cmd == "apply")
        {
            var picked = new List<string>();
            if (gh) picked.Add("github");
            if (steam) picked.Add("steam");
            try { Log.Write("目标：" + string.Join(",", picked) + " 域名数=" + Config.ActiveDomains.Length); } catch { }
        }
        return true;
    }

    private static bool HasFlag(string[] args, string flag)
        => args.Any(a => string.Equals(a, flag, StringComparison.OrdinalIgnoreCase));

    private static async Task<List<Node>> ProbeWithStatusAsync(StatusDoc doc, CancellationToken ct)
    {
        var gate = new object();
        var partial = new List<Node>();
        int done = 0;
        doc.State = "probing";
        doc.Message = $"正在测试加速节点… 0/{Config.ActiveDomains.Length}";
        doc.Domains = partial;
        StatusStore.Save(doc);

        var all = await Engine.ProbeAllAsync(n =>
        {
            lock (gate)
            {
                done++;
                partial.Add(n);
                doc.Domains = partial.ToList();
                doc.Message = $"正在测试加速节点… {done}/{Config.ActiveDomains.Length}";
                StatusStore.Save(doc);
            }
        }, ct).ConfigureAwait(false);

        lock (gate)
        {
            doc.Domains = all;
            doc.Message = $"节点测速完成，通过 {all.Count(n => n.Acceptable)}/{Config.ActiveDomains.Length}";
            StatusStore.Save(doc);
        }
        return all;
    }

    private static async Task<bool> ApplyNodesAsync(StatusDoc doc, List<Node> nodes,
        Dictionary<string, string> applied, bool hostsMode, CancellationToken ct)
    {
        var map = Engine.MapFromNodes(nodes);
        applied.Clear();

        if (!hostsMode)
        {
            doc.HostsApplied = 0;
            doc.CoreOk = 0;
            doc.State = map.Count > 0 ? "active" : "failed";
            doc.Message = $"仅测速模式：{map.Count}/{Config.ActiveDomains.Length} 个域名通过（未修改 hosts）";
            StatusStore.Save(doc);
            Log.Write(doc.Message);
            return map.Count > 0;
        }

        if (map.Count == 0)
        {
            doc.HostsApplied = 0;
            doc.CoreOk = 0;
            doc.State = "failed";
            doc.Message = "没有通过复验的可用节点（未修改 hosts）";
            StatusStore.Save(doc);
            Log.Write(doc.Message);
            return false;
        }

        var (ok, msg, conflicts) = Hosts.Apply(map);
        if (!ok)
        {
            doc.State = "failed";
            doc.Message = "写入 hosts 失败：" + msg;
            StatusStore.Save(doc);
            Log.Write(doc.Message);
            return false;
        }

        Hosts.MarkDirty();
        Dns.Flush();
        Engine.SaveCache(map);
        foreach (var kv in map) applied[kv.Key] = kv.Value;

        var broken = await Engine.HealthCheckAsync(applied, ct).ConfigureAwait(false);
        doc.HostsApplied = map.Count;
        doc.CoreOk = Config.ActiveCoreDomains.Length - broken.Count;
        doc.CoreTotal = Config.ActiveCoreDomains.Length;
        doc.State = broken.Count == 0 ? "active" : "degraded";
        doc.Message = $"已接管 {map.Count}/{Config.ActiveDomains.Length} 个域名" +
                      (conflicts > 0 ? $"（临时规避冲突 {conflicts} 行）" : "") +
                      (broken.Count == 0
                          ? "，核心域名复验通过"
                          : "；核心域名复验未通过：" + string.Join("、", broken));
        StatusStore.Save(doc);
        Log.Write(doc.Message);
        return true;
    }

    private static async Task<int> RunServeAsync(string[] args)
    {
        bool hostsMode = !HasFlag(args, "--no-hosts");
        bool once = HasFlag(args, "--once");

        using var cts = new CancellationTokenSource();
        try
        {
            Console.CancelKeyPress += (_, e) =>
            {
                e.Cancel = true;
                try { cts.Cancel(); } catch { }
            };
        }
        catch { }

        var doc = new StatusDoc
        {
            State = "starting",
            Message = "正在启动 hosts 直连加速…",
            Pid = Environment.ProcessId,
            Started = StatusStore.Now(),
            Domains = new List<Node>(),
        };
        StatusStore.Save(doc);
        Log.Write($"serve 启动 pid={Environment.ProcessId} hostsMode={hostsMode}");

        if (hostsMode)
        {
            var (cok, cmsg) = Hosts.Clean();
            if (!cok)
            {
                Log.Write("警告：启动前清理 hosts 失败：" + cmsg);
            }
            else
            {
                Log.Write("启动前清理旧加速块：" + cmsg);
            }
        }

        var applied = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var nodes = new List<Node>();

        try
        {
            nodes = await ProbeWithStatusAsync(doc, cts.Token).ConfigureAwait(false);
            await ApplyNodesAsync(doc, nodes, applied, hostsMode, cts.Token).ConfigureAwait(false);
            if (once) return 0;

            long lastHealth = Environment.TickCount64;
            long lastHeal = Environment.TickCount64;
            long lastNoNodeRetry = Environment.TickCount64;

            while (!cts.IsCancellationRequested)
            {
                try { await Task.Delay(1000, cts.Token).ConfigureAwait(false); }
                catch (OperationCanceledException) { break; }

                long now = Environment.TickCount64;

                // 没有任何可用节点（或根本没能写 hosts）时，按 45 秒节奏整轮重试
                if (hostsMode && applied.Count == 0 && now - lastNoNodeRetry >= Config.RetryNoNodesMs)
                {
                    lastNoNodeRetry = now;
                    Log.Write("上一轮没有可用节点，重新测试全部加速域名…");
                    nodes = await ProbeWithStatusAsync(doc, cts.Token).ConfigureAwait(false);
                    bool ok2 = await ApplyNodesAsync(doc, nodes, applied, hostsMode, cts.Token)
                        .ConfigureAwait(false);
                    if (ok2 && applied.Count > 0)
                    {
                        lastHealth = Environment.TickCount64;
                        lastHeal = lastHealth;
                    }
                    continue;
                }

                // 45 秒巡检核心域名；失效则重新择优并重写 hosts
                if (hostsMode && applied.Count > 0 &&
                    now - lastHealth >= Config.HealthIntervalMs)
                {
                    lastHealth = now;
                    doc.Round++;
                    var broken = await Engine.HealthCheckAsync(applied, cts.Token).ConfigureAwait(false);
                    if (broken.Count == 0)
                    {
                        doc.CoreOk = Config.ActiveCoreDomains.Length;
                        doc.State = "active";
                        doc.Message = $"已接管 {applied.Count}/{Config.ActiveDomains.Length} 个域名，核心域名巡检通过";
                        StatusStore.Save(doc);
                        Log.Write("巡检：核心域名全部正常");
                    }
                    else
                    {
                        doc.CoreOk = Config.ActiveCoreDomains.Length - broken.Count;
                        doc.State = "degraded";
                        doc.Message = "核心域名失效：" + string.Join("、", broken) + "，正在自动换节点…";
                        StatusStore.Save(doc);
                        Log.Write(doc.Message);

                        var (fixedCount, updates) =
                            await Engine.RepairAsync(applied, broken, cts.Token).ConfigureAwait(false);
                        foreach (var kv in updates)
                        {
                            int idx = nodes.FindIndex(x =>
                                string.Equals(x.Host, kv.Key, StringComparison.OrdinalIgnoreCase));
                            if (idx >= 0) nodes[idx] = kv.Value;
                            else nodes.Add(kv.Value);
                        }
                        doc.Domains = nodes;

                        if (fixedCount > 0)
                        {
                            var (ok, msg, _) = Hosts.Apply(applied);
                            if (ok)
                            {
                                Hosts.MarkDirty();
                                Dns.Flush();
                                Engine.SaveCache(applied);
                                doc.HostsApplied = applied.Count;
                                var broken2 = await Engine.HealthCheckAsync(applied, cts.Token)
                                    .ConfigureAwait(false);
                                doc.CoreOk = Config.ActiveCoreDomains.Length - broken2.Count;
                                doc.State = broken2.Count == 0 ? "active" : "degraded";
                                doc.Message = broken2.Count == 0
                                    ? $"已自动切换失效节点 {fixedCount} 个，核心域名恢复正常"
                                    : $"已切换 {fixedCount} 个，仍有核心域名不可用：" + string.Join("、", broken2);
                                StatusStore.Save(doc);
                                Log.Write(doc.Message);
                            }
                            else
                            {
                                doc.State = "failed";
                                doc.Message = "修复 hosts 失败：" + msg;
                                StatusStore.Save(doc);
                                Log.Write(doc.Message);
                            }
                        }
                        else
                        {
                            doc.Message = "节点失效且暂时没有可用替代，将继续重试：" + string.Join("、", broken);
                            StatusStore.Save(doc);
                            Log.Write(doc.Message);
                        }
                    }
                }

                // 每 5 秒检查 hosts 块是否被其它软件改写/移除；掉了就按当前映射补回
                if (hostsMode && applied.Count > 0 &&
                    now - lastHeal >= Config.SelfHealIntervalMs)
                {
                    lastHeal = now;
                    if (!Hosts.BlockMatches(applied))
                    {
                        var (ok, msg, _) = Hosts.Apply(applied);
                        if (ok)
                        {
                            Hosts.MarkDirty();
                            Dns.Flush();
                            doc.HostsApplied = applied.Count;
                            doc.Message = "检测到 hosts 被改写，已自动恢复加速块";
                            StatusStore.Save(doc);
                            Log.Write(doc.Message);
                        }
                    }
                }
            }
        }
        finally
        {
            if (hostsMode)
            {
                var (ok, msg) = Hosts.Clean();
                Log.Write(ok ? "退出：已还原 hosts" : "退出：hosts 还原失败（" + msg + "）");
            }
            doc.State = "stopped";
            doc.Message = "加速已停止";
            doc.HostsApplied = 0;
            StatusStore.Save(doc);
        }
        return 0;
    }

    private static async Task<int> RunApplyAsync(string[] args)
    {
        bool hostsMode = !HasFlag(args, "--no-hosts");
        var doc = new StatusDoc
        {
            State = "starting",
            Message = "正在测试加速节点…",
            Pid = Environment.ProcessId,
            Started = StatusStore.Now(),
        };
        StatusStore.Save(doc);
        if (hostsMode)
        {
            try { Hosts.Clean(); } catch { }
        }
        var nodes = await ProbeWithStatusAsync(doc, CancellationToken.None).ConfigureAwait(false);
        var applied = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        bool ok = await ApplyNodesAsync(doc, nodes, applied, hostsMode, CancellationToken.None)
            .ConfigureAwait(false);
        Log.Write("apply 完成：" + doc.Message);
        return ok ? 0 : 1;
    }

    private static async Task<int> RunProbeAsync()
    {
        var nodes = await Engine.ProbeAllAsync(null, CancellationToken.None).ConfigureAwait(false);
        var doc = new StatusDoc
        {
            State = nodes.Any(n => n.Acceptable) ? "tested" : "failed",
            Message = $"只测速：通过 {nodes.Count(n => n.Acceptable)}/{Config.ActiveDomains.Length}",
            Pid = Environment.ProcessId,
            Started = StatusStore.Now(),
            Domains = nodes,
        };
        Console.WriteLine(StatusStore.ToJson(doc));
        return 0;
    }

    private static int RunHostsClean()
    {
        var (ok, msg) = Hosts.Clean();
        try
        {
            StatusStore.Save(new StatusDoc
            {
                State = "stopped",
                Message = ok ? "加速已停止，hosts 已还原" : msg,
                Pid = 0,
                Domains = new List<Node>(),
            });
        }
        catch { }
        Console.WriteLine((ok ? "[OK] " : "[失败] ") + msg);
        return ok ? 0 : 1;
    }

    private static int RunStatus()
    {
        Console.WriteLine(StatusStore.ReadRaw());
        return 0;
    }

    private static int Help()
    {
        Console.WriteLine("YuhubAccel " + Config.Version + " · GitHub + Steam 直连 hosts 加速");
        Console.WriteLine("  serve [--targets github,steam] [--no-hosts] [--once]  常驻：测速→写 hosts→巡检/自愈");
        Console.WriteLine("  apply [--no-hosts]           一次性：测速并写 hosts");
        Console.WriteLine("  probe                        只测速并输出 JSON（不写 hosts）");
        Console.WriteLine("  hosts-clean                  移除加速块并恢复冲突行");
        Console.WriteLine("  status                       打印 status.json");
        Console.WriteLine("  selftest                     离线自检 hosts/状态/配置");
        return 0;
    }

    private static int Unknown(string cmd)
    {
        Console.WriteLine("未知命令：" + cmd);
        Help();
        return 2;
    }
}
