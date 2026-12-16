# -*- coding: utf-8 -*-
"""跨网络转发层（relay）：经"朋友电脑"把消息/成员公告转发到别的网段。

模型（去中心化，像 EasyTier 的思路）：
- 每个开着 Yuhub 的节点都监听 UDP RELAY_PORT，并周期广播"成员公告"；
- 发出的包带 **id（去重）+ ttl（跳数，默认 3）+ src（原始发送者 IP）**；
- 收到没见过 id 的包 → 交给上层（on_msg），并把 ttl-1 后**继续广播**
  （同时往 255.255.255.255、本网段 x.y.z.255、127.0.0.1 以及虚拟网广播）；
- 于是 A（朋友局域网里的人）的公告经朋友 → 异地联机虚拟网 → 我，
  我这边显示为"他人局域网"；聊天同理可跨网到 A。

边界：
- 屏幕共享**不走这里**（必须直连）；
- 云盘跨网需要 HTTP 代理（朋友开一个转发端口），这一层只转小巧的
  UDP 消息（聊天 / 成员公告）。
"""
import json
import socket
import threading
import time
import uuid

RELAY_PORT = 45892
TTL_DEFAULT = 3
SEEN_TTL = 20.0


class Relay(object):
    def __init__(self, my_ip="", nick="", on_msg=None, on_log=None):
        self.my_ip = my_ip or ""
        self.nick = nick or ""
        self.on_msg = on_msg or (lambda kind, src, data: None)
        self.on_log = on_log or (lambda m: None)
        self._seen = {}                 # id -> ts
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._sock = None
        self._threads = []
        self._extra_bcasts = set()      # 追加的广播目标（如虚拟网 10.126.126.255）

    # ------------------------------------------------------------ 生命周期
    def start(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:                              # noqa: BLE001
            pass
        try:
            sock.bind(("0.0.0.0", RELAY_PORT))
        except OSError as exc:
            self.on_log("relay 监听失败：%s" % exc)
            return False
        sock.settimeout(0.5)
        self._sock = sock
        t = threading.Thread(target=self._recv_loop, daemon=True)
        t.start()
        self._threads.append(t)
        t2 = threading.Thread(target=self._announce_loop, daemon=True)
        t2.start()
        self._threads.append(t2)
        return True

    def stop(self):
        self._stop.set()
        try:
            if self._sock is not None:
                self._sock.close()
        except Exception:                              # noqa: BLE001
            pass
        self._sock = None

    # ------------------------------------------------------------ 发送
    def _targets(self):
        out = {"255.255.255.255", "127.0.0.1"}
        if self.my_ip.count(".") == 3 and not self.my_ip.startswith("127."):
            out.add(self.my_ip.rsplit(".", 1)[0] + ".255")
        for b in self._extra_bcasts:
            out.add(b)
        return tuple(out)

    def _send_pkg(self, kind, data, ttl=TTL_DEFAULT, src=None):
        pkg = {"r": 1, "id": uuid.uuid4().hex[:12], "ttl": int(ttl),
               "kind": kind, "src": src or self.my_ip, "data": data}
        raw = json.dumps(pkg, ensure_ascii=False).encode("utf-8")
        with self._lock:
            self._seen[pkg["id"]] = time.monotonic()
        sock = self._sock
        if sock is None:
            return
        for dst in self._targets():
            try:
                sock.sendto(raw, (dst, RELAY_PORT))
            except Exception:                          # noqa: BLE001
                pass

    def send_raw(self, kind, data, ttl=TTL_DEFAULT, src=None):
        """通用发送（跨网/同网广播，带 TTL 与去重）。"""
        self._send_pkg(kind, data, ttl=ttl, src=src)

    def send_chat(self, nick, text, src=None, ttl=TTL_DEFAULT):
        self._send_pkg("chat", {"nick": nick, "text": text}, ttl=ttl, src=src)

    def announce_member(self, name, ip, extra=None, ttl=TTL_DEFAULT, src=None):
        d = {"name": name, "ip": ip}
        if extra:
            d.update(extra)
        self._send_pkg("member", d, ttl=ttl, src=src)

    def add_broadcast(self, addr):
        if addr:
            self._extra_bcasts.add(str(addr))

    # ------------------------------------------------------------ 接收 + 转发
    def _recv_loop(self):
        sock = self._sock
        while not self._stop.is_set() and sock is not None:
            try:
                raw, addr = sock.recvfrom(4096)
            except socket.timeout:
                self._prune()
                continue
            except OSError:
                break
            try:
                pkg = json.loads(raw.decode("utf-8", "ignore"))
            except Exception:                          # noqa: BLE001
                continue
            if not isinstance(pkg, dict) or pkg.get("r") != 1:
                continue
            pid = str(pkg.get("id") or "")
            now = time.monotonic()
            with self._lock:
                if pid in self._seen and now - self._seen[pid] < SEEN_TTL:
                    continue
                self._seen[pid] = now
            kind = str(pkg.get("kind") or "")
            src = str(pkg.get("src") or addr[0])
            data = pkg.get("data") or {}
            try:
                self.on_msg(kind, src, data)
            except Exception:                          # noqa: BLE001
                pass
            # 继续转发（TTL 递减；src 保持原始发送者，用于上层判断"他人局域网"）
            try:
                ttl = int(pkg.get("ttl") or 0)
            except Exception:                          # noqa: BLE001
                ttl = 0
            if ttl > 1:
                _fwd = {"r": 1, "id": pid, "ttl": ttl - 1,
                        "kind": kind, "src": src, "data": data,
                        "via": addr[0]}
                raw2 = json.dumps(_fwd, ensure_ascii=False).encode("utf-8")
                for dst in self._targets():
                    try:
                        sock.sendto(raw2, (dst, RELAY_PORT))
                    except Exception:                  # noqa: BLE001
                        pass

    def _announce_loop(self):
        while not self._stop.is_set():
            try:
                if self.nick:
                    self.announce_member(self.nick, self.my_ip)
            except Exception:                          # noqa: BLE001
                pass
            self._stop.wait(3.0)

    def _prune(self):
        now = time.monotonic()
        with self._lock:
            for k in [k for k, v in self._seen.items() if now - v > SEEN_TTL]:
                self._seen.pop(k, None)
