# -*- coding: utf-8 -*-
"""局域网成员发现（同 Wi-Fi/网段）。

和异地联机的区别：
- 异地联机成员来自 EasyTier 虚拟网（MemberTracker snapshot）；
- 这里的"局域网成员"是**同一物理局域网（192.168.x）里同样开着 Yuhub 的人**，
  UDP 广播发现（不需要联机、不需要虚拟网）。

只广播最小信息：昵称 + 本机 IP + 屏幕共享端口（ss，0=没在共享）。
每次 announce 2 秒；收到的记录 6 秒内算在线。

注意：屏幕共享**只能直连**（局域网/异地联机）成员，本模块只提供"谁在局域网、
谁正在共享（ss>0）"，点击观看走直连，不做任何转发。
"""
import json
import socket
import threading
import time

PORT = 45891
INTERVAL = 2.0
ALIVE = 6.0


class LanPeers(object):
    def __init__(self, my_ip="", nick="", ss_port=0, on_change=None, token=""):
        self.my_ip = my_ip
        self.nick = nick
        self.ss_port = int(ss_port or 0)
        self.share_port = 0            # 云盘（lan_share）服务端口
        self.token = token or ""
        self.on_change = on_change or (lambda: None)
        self.peers = {}            # ip -> {"name","ip","ss","ts"}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._socks = []
        self._threads = []

    def start(self, local_ip=""):
        self.my_ip = local_ip or self.my_ip or ""
        for fn in (self._recv_loop, self._send_loop):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self._threads.append(t)
        return True

    def stop(self):
        self._stop.set()
        for s in self._socks:
            try:
                s.close()
            except Exception:                          # noqa: BLE001
                pass
        self._socks = []

    # ------------------------------------------------------------ 发送
    @staticmethod
    def _targets():
        """广播目标：受限广播 + 本网段定向广播（/24 → x.y.z.255）+ 本机回环。
        很多路由器/防火墙丢 255.255.255.255，定向广播才收得到。"""
        out = ["255.255.255.255"]
        try:
            ip = socket.gethostbyname(socket.gethostname())
            if ip and ip.count(".") == 3 and not ip.startswith("127."):
                out.append(ip.rsplit(".", 1)[0] + ".255")
        except Exception:                              # noqa: BLE001
            pass
        out.append("127.0.0.1")
        return tuple(dict.fromkeys(out))

    def _send_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        self._socks.append(sock)
        while not self._stop.is_set():
            try:
                msg = json.dumps({"y": "yuhub-lan", "name": self.nick,
                                  "ip": self.my_ip, "ss": self.ss_port,
                                  "sh": self.share_port, "tk": self.token},
                                 ensure_ascii=False).encode("utf-8")
                for dst in self._targets():
                    try:
                        sock.sendto(msg, (dst, PORT))
                    except Exception:                  # noqa: BLE001
                        pass
            except Exception:                          # noqa: BLE001
                pass
            self._stop.wait(INTERVAL)

    # ------------------------------------------------------------ 接收
    def _recv_loop(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except Exception:                              # noqa: BLE001
            pass
        try:
            sock.bind(("0.0.0.0", PORT))
        except OSError:
            return
        sock.settimeout(1.0)
        self._socks.append(sock)
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                self._prune()
                continue
            except OSError:
                break
            try:
                obj = json.loads(data.decode("utf-8", "ignore"))
            except Exception:                          # noqa: BLE001
                continue
            if not isinstance(obj, dict) or obj.get("y") != "yuhub-lan":
                continue
            ip = str(obj.get("ip") or addr[0])
            if self.my_ip and ip == self.my_ip:
                continue
            name = str(obj.get("name") or "").strip() or ("局域网用户 %s" % ip)
            with self._lock:
                self.peers[ip] = {"name": name, "ip": ip,
                                  "ss": int(obj.get("ss") or 0),
                                  "share": int(obj.get("sh") or 0),
                                  "tk": str(obj.get("tk") or ""),
                                  "ts": time.monotonic()}
            try:
                self.on_change()
            except Exception:                          # noqa: BLE001
                pass

    def _prune(self):
        now = time.monotonic()
        changed = False
        with self._lock:
            for ip in list(self.peers):
                if now - self.peers[ip].get("ts", 0) > ALIVE:
                    self.peers.pop(ip, None)
                    changed = True
        if changed:
            try:
                self.on_change()
            except Exception:                          # noqa: BLE001
                pass

    def snapshot(self):
        with self._lock:
            return [dict(v) for v in self.peers.values()]
