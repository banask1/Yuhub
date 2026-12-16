# -*- coding: utf-8 -*-
"""单实例实例间通知：第二次启动 Yuhub.exe 时通知已运行实例恢复主界面。

为什么不直接 ShowWindow：后台模式隐藏时窗口的最后一帧是退出动画的「光球」，
外部强行 SHOW 会露出残帧/半截画面。改成给已运行实例发命名事件，让它自己走
「托盘水滴 → 光球 → 展开菜单」的恢复动画。
"""
import ctypes
import os
from ctypes import wintypes

# 允许测试用环境变量改名，避免干扰真实正在运行的 Yuhub
SHOW_EVENT = os.environ.get("YUHUB_SHOW_EVENT") or "Local\\Yuhub.ShowRequest"


def _k32():
    return ctypes.WinDLL("kernel32", use_last_error=True)


def signal_existing_show():
    """向已运行实例发送「显示主界面」信号。返回是否成功送达。"""
    try:
        k = _k32()
        k.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        k.OpenEventW.restype = wintypes.HANDLE
        k.SetEvent.argtypes = [wintypes.HANDLE]
        k.SetEvent.restype = wintypes.BOOL
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.CloseHandle.restype = wintypes.BOOL
        h = k.OpenEventW(0x0002, False, SHOW_EVENT)   # EVENT_MODIFY_STATE
        if not h:
            return False
        ok = bool(k.SetEvent(h))
        k.CloseHandle(h)
        return ok
    except Exception:                                  # noqa: BLE001
        return False


def start_show_listener(callback):
    """启动守护线程等待显示请求；收到后在后台线程里调用 callback()。

    返回事件句柄（需在进程生命周期内保留）；Windows API 不可用时返回 None。
    callback 若直接碰 Qt 控件必须自行切回主线程（如 Signal.emit + QueuedConnection）。
    """
    try:
        import threading
        k = _k32()
        k.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL,
                                   wintypes.BOOL, wintypes.LPCWSTR]
        k.CreateEventW.restype = wintypes.HANDLE
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        k.WaitForSingleObject.restype = wintypes.DWORD
        h = k.CreateEventW(None, False, False, SHOW_EVENT)
        if not h:
            return None

        def loop():
            INFINITE = 0xFFFFFFFF
            try:
                while True:
                    r = k.WaitForSingleObject(h, INFINITE)
                    if r == 0:
                        try:
                            callback()
                        except Exception:              # noqa: BLE001
                            pass
                    elif r in (0x80, 0x102):           # WAIT_ABANDONED / WAIT_FAILED
                        break
            except Exception:                          # noqa: BLE001
                pass

        t = threading.Thread(target=loop, name="YuhubShowListener", daemon=True)
        t.start()
        return h
    except Exception:                                  # noqa: BLE001
        return None
