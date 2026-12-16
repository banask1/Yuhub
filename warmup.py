# -*- coding: utf-8 -*-
"""启动预热：加载动画那几秒，后台并行算好
1) 每个中继节点的实测延迟；
2) C 盘清理各规则的真实体积；
3) 软件卸载列表。

主界面读 STATE 即可，读不到就走原来的按需路径（预热失败不影响功能）。
"""
import threading

STATE = {
    "nodes": {},          # key -> rtt_ms(float) | None
    "cleaner_bytes": None,  # 可清理总字节
    "clean_rules": None,    # 扫描后的规则（带真实 size）
    "apps": None,           # 软件列表
}
_lock = threading.Lock()


def start():
    """在加载动画前调用；三个任务各起一条后台线程。"""
    for fn in (_nodes, _cleaner, _apps):
        threading.Thread(target=fn, daemon=True).start()


def _nodes():
    out = {}
    try:
        from node_probe import probe
        from etier import NODE_CHOICES
    except Exception:                                  # noqa: BLE001
        STATE["nodes"] = out
        return

    def one(item):
        key, label, addr = item
        try:
            r = probe(key, label, addr)
            with _lock:
                out[key] = r
        except Exception:                              # noqa: BLE001
            pass

    ths = [threading.Thread(target=one, args=(it,), daemon=True)
           for it in NODE_CHOICES]
    for t in ths:
        t.start()
    for t in ths:
        t.join(timeout=6.0)
    with _lock:
        STATE["nodes"] = dict(out)


def _cleaner():
    try:
        import cleaner
        rules = cleaner.build_rules()
        total = 0
        for rule in rules:
            try:
                total += int(cleaner.scan_rule(rule) or 0)
            except Exception:                          # noqa: BLE001
                pass
        STATE["cleaner_bytes"] = total
        STATE["clean_rules"] = rules
    except Exception:                                  # noqa: BLE001
        pass


def _apps():
    try:
        from uninstaller import scan_apps
        STATE["apps"] = scan_apps()
    except Exception:                                  # noqa: BLE001
        pass
