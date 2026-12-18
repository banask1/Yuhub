# -*- coding: utf-8 -*-
"""Yuhub 主入口（1.2.0 新版前端）。

流程：启动加载界面（光球动画）→ 收尾光球 → 主界面环形导航。
"""
import sys

# 单实例互斥体句柄必须全局持有：一旦被 GC 关闭，第二个实例就能再次进入。
_SINGLE_MUTEX = None


def _acquire_single_instance():
    """Windows 命名互斥体：同一会话只允许一个 Yuhub。

    ⚠️ 用 Local\\ 命名空间（当前会话可见，普通/提权进程都能建）；Global\\
    需要 SeCreateGlobalPrivilege，标准用户会创建失败。互斥体随进程退出自动
    释放，不存在"上次崩溃留下锁"的问题。API 本身失败时一律放行——绝不能
    因为检查机制出错就把用户挡在门外。
    """
    global _SINGLE_MUTEX
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        k32.CreateMutexW.restype = ctypes.c_void_p
        # Win32 约定：函数成功时 LastError 未定义（也不会自动清零）。
        # 调用前必须显式清零，否则残留的 183 会把首个实例误判成"已运行"而秒退。
        ctypes.set_last_error(0)
        h = k32.CreateMutexW(None, 1, "Local\\Yuhub.SingleInstance")
        err = ctypes.get_last_error()
        if not h:
            return True
        if h and err == 183:                # ERROR_ALREADY_EXISTS
            k32.CloseHandle(h)
            return False
        _SINGLE_MUTEX = h
        return True
    except Exception:                       # noqa: BLE001
        return True


def _focus_existing_window():
    """重复启动时把已运行的那个窗口拉到前台，而不是静默什么都不做。"""
    try:
        import ctypes
        u32 = ctypes.windll.user32
        hwnd = u32.FindWindowW(None, "Yuhub")
        if hwnd:
            if not u32.IsWindowVisible(hwnd):
                u32.ShowWindow(hwnd, 5)      # SW_SHOW：从托盘隐藏状态恢复
            u32.ShowWindow(hwnd, 9)          # SW_RESTORE
            u32.SetForegroundWindow(hwnd)
            u32.FlashWindow(hwnd, True)
    except Exception:                       # noqa: BLE001
        pass


def _run_watchdog(argv):
    """--watchdog <base64>：提权端看门狗——启动 easytier-core 并守到主进程退出。"""
    import base64
    import json
    import os
    import subprocess
    import time

    try:
        b64 = next((a for a in argv if a != "--watchdog" and len(a) > 20), "")
        payload = json.loads(base64.b64decode(b64).decode("utf-8"))
    except Exception:                                  # noqa: BLE001
        return
    core = payload.get("core", "")
    args = list(payload.get("args") or [])
    stop = payload.get("stop", "")
    workdir = payload.get("workdir", "") or os.path.dirname(core)
    parent_pid = int(payload.get("parent_pid") or 0)
    # 诊断日志：watchdog 自己的每一步 + core 的真实输出都落盘
    try:
        import os as _os
        logdir = _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"), "Yuhub", "etier")
        _os.makedirs(logdir, exist_ok=True)
        out = open(_os.path.join(logdir, "watchdog.log"), "a", encoding="utf-8")
    except Exception:                                  # noqa: BLE001
        out = None

    def _w(msg):
        if out:
            try:
                out.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
                out.flush()
            except Exception:                          # noqa: BLE001
                pass

    _w("watchdog 启动 core=%s args=%d" % (core, len(args)))
    if not core or not os.path.isfile(core):
        _w("core 不存在，退出")
        return
    CREATE_NO_WINDOW = 0x08000000
    try:
        proc = subprocess.Popen([core] + args, cwd=workdir or None,
                                creationflags=CREATE_NO_WINDOW,
                                stdout=out or subprocess.DEVNULL,
                                stderr=subprocess.STDOUT)
        _w("core 已启动 pid=%s" % proc.pid)
    except Exception as exc:                           # noqa: BLE001
        _w("core 启动失败：%s" % exc)
        return
    while True:
        time.sleep(0.5)
        if stop and os.path.isfile(stop):
            break
        if parent_pid:
            try:
                import ctypes
                k32 = ctypes.windll.kernel32
                h = k32.OpenProcess(0x1000, False, parent_pid)
                if not h:
                    break
                k32.CloseHandle(h)
            except Exception:                          # noqa: BLE001
                pass
        if proc.poll() is not None:
            break
    try:
        proc.terminate()
    except Exception:                                  # noqa: BLE001
        pass


def _setup_fonts(app):
    """打包/无头环境下补装系统雅黑（Qt 字体库可能为空）。"""
    try:
        from PySide6.QtGui import QFontDatabase
        for p in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"):
            try:
                QFontDatabase.addApplicationFont(p)
            except Exception:                          # noqa: BLE001
                pass
    except Exception:                                  # noqa: BLE001
        pass


def _flash_top(widget, ms=400):
    """显示瞬间置顶（TOPMOST），ms 毫秒后自动取消 —— 只压一下，不常驻。"""
    try:
        import ctypes
        from PySide6.QtCore import QTimer
        hwnd = int(widget.winId())
        u32 = ctypes.windll.user32
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0010
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        # 64 位必须声明 argtypes，否则 HWND 被截成 32 位 → 调用静默失败
        u32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                     ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_uint]
        u32.SetWindowPos.restype = ctypes.c_int

        def _on_top():
            try:
                u32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1),
                                 0, 0, 0, 0, flags)     # HWND_TOPMOST
            except Exception:                          # noqa: BLE001
                pass

        def _un_top():
            try:
                u32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-2),
                                 0, 0, 0, 0, flags)     # HWND_NOTOPMOST
            except Exception:                          # noqa: BLE001
                pass

        # 连续压几次（0/120/240ms），避免被刚激活的文件夹窗口抢回前台
        for d in (0, 120, 240):
            QTimer.singleShot(d, _on_top)
        QTimer.singleShot(ms, _un_top)
    except Exception:                                  # noqa: BLE001
        pass


def main():
    # 单实例检查放在 Qt 初始化之前：重复启动时只把已有窗口拉到前台。
    # --watchdog 分支在模块末尾提前 sys.exit，不会走到这里（看门狗是独立进程）。
    if not _acquire_single_instance():
        # 优先发实例间事件：已运行实例（尤其后台隐藏在托盘时）会自己播
        # 「托盘水滴 → 光球 → 展开菜单」恢复动画，避免外部 ShowWindow 露出残帧光球。
        signaled = False
        try:
            import single_events
            signaled = single_events.signal_existing_show()
        except Exception:                              # noqa: BLE001
            signaled = False
        if not signaled:
            _focus_existing_window()
        return 0

    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QTimer

    app = QApplication(sys.argv)
    app.setApplicationName("Yuhub")
    _setup_fonts(app)
    # 全局窗口/任务栏图标（新前端以前完全没设，任务栏一直是默认 Qt 图标）
    try:
        import os as _os
        from PySide6.QtGui import QIcon
        _base = getattr(sys, "_MEIPASS", _os.path.dirname(_os.path.abspath(__file__)))
        _ico = _os.path.join(_base, "resources", "app.ico")
        if _os.path.isfile(_ico):
            app.setWindowIcon(QIcon(_ico))
    except Exception:                                  # noqa: BLE001
        pass

    # 加载动画期间后台预热：节点延迟 / C盘清理体积 / 软件列表
    try:
        import warmup
        warmup.start()
    except Exception:                                  # noqa: BLE001
        pass

    from loading_screen import LoadingScreen
    from main_ring import MainRing

    # 托盘常驻：窗口隐藏/关闭到托盘时不能因为「最后一个窗口关闭」就退出，
    # 真正的退出由托盘菜单或退出动画里的 closeEvent 显式 quit。
    app.setQuitOnLastWindowClosed(False)

    minimized_start = "--minimized" in sys.argv
    holder = {}

    if minimized_start:
        # 开机自启 --minimized：跳过加载动画，直接驻留系统托盘
        try:
            ring = MainRing()
            holder["ring"] = ring
            if not ring.start_in_background():
                ring.show()
                ring.raise_()
                ring.activateWindow()
                _flash_top(ring, 400)
        except Exception:                              # noqa: BLE001
            import traceback
            traceback.print_exc()
            app.quit()
        return app.exec()

    splash = LoadingScreen(total_ms=3000)
    splash.show()

    def go():
        try:
            ring = MainRing()
            holder["ring"] = ring
            ring.show()
            # 加载完瞬间置顶（400ms 后自动取消）+ 抢焦点，避免被已打开的文件夹挡住
            ring.raise_()
            ring.activateWindow()
            _flash_top(ring, 400)
        except Exception:                              # noqa: BLE001
            import traceback
            traceback.print_exc()
            app.quit()
        finally:
            splash.close()

    QTimer.singleShot(3100, go)
    return app.exec()


# 替换器早返回模式放在最前面（任何 Qt / 单例初始化之前）：
# 自动更新主进程把当前 exe 拷一份到临时目录，用 --apply-update <base64-json>
# 拉起它；替换器等旧 PID 退出 → 两步改名替换 → 启动新版 → 必要时回滚。
if "--apply-update" in sys.argv:
    _idx = sys.argv.index("--apply-update")
    _rest = sys.argv[_idx + 1:]
    if len(_rest) != 1:
        sys.exit(2)
    try:
        import updater
        sys.exit(updater.apply_update_main(_rest[0]))
    except Exception:
        sys.exit(5)


# 屏幕共享内置 H.264 组件自检（无窗口）：验证随包 DLL 能加载并完成编码→解码往返。
# 用法： Yuhub.exe --codec-selftest <结果json路径>
if "--codec-selftest" in sys.argv:
    _idx = sys.argv.index("--codec-selftest")
    _rest = sys.argv[_idx + 1:]
    if len(_rest) != 1:
        sys.exit(2)
    try:
        import codec_selftest
        sys.exit(codec_selftest.run(_rest[0]))
    except Exception:
        sys.exit(5)


# 自动更新自检模式（无窗口）：本地假更新源跑 检查→下载→校验→替换→回滚 全流程。
# 用法： Yuhub.exe --update-selftest <结果json路径>
if "--update-selftest" in sys.argv:
    _idx = sys.argv.index("--update-selftest")
    _rest = sys.argv[_idx + 1:]
    if len(_rest) != 1:
        sys.exit(2)
    try:
        import update_selftest
        sys.exit(update_selftest.run(_rest[0]))
    except Exception:
        sys.exit(5)


# watchdog 判定放在模块末尾（函数已定义），双击/被 CreateProcess 拉起都会先经过这里
if "--watchdog" in sys.argv:
    _run_watchdog(sys.argv)
    sys.exit(0)


if __name__ == "__main__":
    sys.exit(main())
