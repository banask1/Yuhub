"""开机自启动：登记「任务计划程序」登录触发任务（最高权限，静默启动）。

为什么不是写 HKCU\\...\\Run
------------------------
Yuhub.exe 带 `requireAdministrator` 清单（清理 C 盘 / 改 hosts 需要管理员）。
Windows 登录时通过 Run 键拉起的启动项**不会自动提权**：需要管理员权限的 exe
会被静默跳过（不弹 UAC、不留错误），用户只觉得"自启开了但重启没反应"。

能静默提权的唯一可靠途径是任务计划程序（Task Scheduler）：
    LogonTrigger（当前用户登录时）
  + Principal RunLevel=HighestAvailable（使用最高权限运行，不弹 UAC）
  + LogonType=InteractiveToken（只在用户桌面上运行，不存密码）
  + ExecutionTimeLimit=PT0S（不限时，否则默认 72 小时后会被结束）

源码运行（pythonw + main.py，无提权要求）用 LeastPrivilege，避免普通开发
环境没管理员权限时建不了任务；打包后的 exe 用 HighestAvailable。

旧版本曾在 Run 键写过 `Yuhub`：is_enabled 仍把它算作已开启（兼容升级），
enable 成功后会删掉旧值，disable 两处一起清。

**路径整段加引号 / 参数分开**：任务 XML 的 <Command> 与 <Arguments> 分开写，
源码态命令行里的 main.py 必须用绝对路径（登录时工作目录不是项目目录）。
"""

import os
import sys
import xml.sax.saxutils as _sax

# 自启动时带上这个参数 → 启动后直接静默驻留托盘，不弹大窗口打扰用户
MINIMIZED_FLAG = "--minimized"

# HKCU 下的旧版自启项（升级迁移 / 清理用；不再作为新登记方式）
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "Yuhub"

# 任务计划程序里的任务名（任务计划程序 → 任务计划程序库 → 里可见）
TASK_NAME = "Yuhub"
TASK_DESC = "Yuhub 登录后自动启动并驻留系统托盘（开机自启）"

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# is_enabled 结果缓存：避免每次同步开关状态都起一个 schtasks 进程
_exists_cache = {"at": 0.0, "val": None}
_migrated = False


def _log(msg):
    """自启诊断日志：%LOCALAPPDATA%\\Yuhub\\autostart.log（失败不影响主流程）。"""
    try:
        import time
        d = os.path.join(os.path.expandvars("%LOCALAPPDATA%"), "Yuhub")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "autostart.log"), "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:                                  # noqa: BLE001
        pass


def is_supported():
    """当前系统能否设置开机自启（本实现只覆盖 Windows）。"""
    return os.name == "nt"


def _main_script():
    """源码运行时 main.py 的绝对路径（按本模块位置反推，不依赖工作目录）。"""
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")


def launch_parts(minimized=True):
    """返回 (Command, Arguments) 二元组——任务计划 XML 分开写这两个字段。"""
    if getattr(sys, "frozen", False):
        # PyInstaller 打包后：sys.executable 指向 exe 自身
        cmd = sys.executable
        args = MINIMIZED_FLAG if minimized else ""
        return cmd, args
    py = sys.executable or "python"
    # 源码运行时优先用 pythonw.exe：它不带控制台，不会闪一个黑框
    pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
    if os.path.exists(pyw):
        py = pyw
    args = '"%s"' % _main_script()
    if minimized:
        args += " " + MINIMIZED_FLAG
    return py, args


def launch_command(minimized=True):
    """开机自启要执行的命令行（展示/旧 Run 键兼容用）。"""
    cmd, args = launch_parts(minimized)
    return ('"%s" %s' % (cmd, args)).strip() if args else '"%s"' % cmd


def _current_user_sid():
    """当前登录用户的 SID 字符串（任务 XML 的 UserId 用 SID 最稳，不依赖域/账号写法）。"""
    try:
        import ctypes
        from ctypes import wintypes
        adv = ctypes.WinDLL("advapi32", use_last_error=True)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        adv.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                         ctypes.POINTER(wintypes.HANDLE)]
        adv.OpenProcessToken.restype = wintypes.BOOL
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        adv.GetTokenInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
        adv.GetTokenInformation.restype = wintypes.BOOL
        adv.ConvertSidToStringSidW.argtypes = [ctypes.c_void_p,
                                               ctypes.POINTER(ctypes.c_void_p)]
        adv.ConvertSidToStringSidW.restype = wintypes.BOOL
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        k32.LocalFree.restype = ctypes.c_void_p
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        k32.CloseHandle.restype = wintypes.BOOL

        h = wintypes.HANDLE()
        if not adv.OpenProcessToken(k32.GetCurrentProcess(), 0x0008, ctypes.byref(h)):
            return ""
        try:
            size = wintypes.DWORD(0)
            adv.GetTokenInformation(h, 1, None, 0, ctypes.byref(size))   # TokenUser = 1
            if not size.value:
                return ""
            buf = ctypes.create_string_buffer(size.value)
            if not adv.GetTokenInformation(h, 1, buf, size.value, ctypes.byref(size)):
                return ""
            # TOKEN_USER 首字段是 SID_AND_ATTRIBUTES.Sid（指针）
            psid = ctypes.cast(buf, ctypes.POINTER(ctypes.c_void_p)).contents.value
            s = ctypes.c_void_p()
            if not adv.ConvertSidToStringSidW(ctypes.c_void_p(psid), ctypes.byref(s)):
                return ""
            try:
                return ctypes.wstring_at(s.value) if s.value else ""
            finally:
                k32.LocalFree(s)
        finally:
            k32.CloseHandle(h)
    except Exception:                                  # noqa: BLE001
        return ""


def _run_level():
    """打包后的 exe 需要管理员权限 → 任务必须以最高权限运行；源码态普通权限即可。"""
    return "HighestAvailable" if getattr(sys, "frozen", False) else "LeastPrivilege"


def task_xml(command=None, arguments=None):
    """生成任务计划 XML（UTF-16 由调用方写盘）。"""
    if command is None or arguments is None:
        c, a = launch_parts(True)
        command = c if command is None else command
        arguments = a if arguments is None else arguments
    sid = _current_user_sid() or (os.environ.get("USERDOMAIN", "") + "\\" +
                                 os.environ.get("USERNAME", ""))
    user = _sax.escape(os.environ.get("USERNAME", "") or sid)
    esc_cmd = _sax.escape(command or "")
    esc_args = _sax.escape(arguments or "")
    esc_sid = _sax.escape(sid)
    return ('<?xml version="1.0" encoding="UTF-16"?>\r\n'
            '<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">\r\n'
            '  <RegistrationInfo>\r\n'
            '    <Author>%s</Author>\r\n'
            '    <Description>%s</Description>\r\n'
            '  </RegistrationInfo>\r\n'
            '  <Triggers>\r\n'
            '    <LogonTrigger>\r\n'
            '      <Enabled>true</Enabled>\r\n'
            '      <UserId>%s</UserId>\r\n'
            '      <Delay>PT8S</Delay>\r\n'
            '    </LogonTrigger>\r\n'
            '  </Triggers>\r\n'
            '  <Principals>\r\n'
            '    <Principal id="Author">\r\n'
            '      <UserId>%s</UserId>\r\n'
            '      <LogonType>InteractiveToken</LogonType>\r\n'
            '      <RunLevel>%s</RunLevel>\r\n'
            '    </Principal>\r\n'
            '  </Principals>\r\n'
            '  <Settings>\r\n'
            '    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>\r\n'
            '    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>\r\n'
            '    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>\r\n'
            '    <AllowHardTerminate>true</AllowHardTerminate>\r\n'
            '    <StartWhenAvailable>true</StartWhenAvailable>\r\n'
            '    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>\r\n'
            '    <IdleSettings>\r\n'
            '      <StopOnIdleEnd>false</StopOnIdleEnd>\r\n'
            '      <RestartOnIdle>false</RestartOnIdle>\r\n'
            '    </IdleSettings>\r\n'
            '    <AllowStartOnDemand>true</AllowStartOnDemand>\r\n'
            '    <Enabled>true</Enabled>\r\n'
            '    <Hidden>false</Hidden>\r\n'
            '    <RunOnlyIfIdle>false</RunOnlyIfIdle>\r\n'
            '    <WakeToRun>false</WakeToRun>\r\n'
            '    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>\r\n'
            '    <Priority>7</Priority>\r\n'
            '  </Settings>\r\n'
            '  <Actions Context="Author">\r\n'
            '    <Exec>\r\n'
            '      <Command>%s</Command>\r\n'
            '      <Arguments>%s</Arguments>\r\n'
            '    </Exec>\r\n'
            '  </Actions>\r\n'
            '</Task>\r\n' % (user, _sax.escape(TASK_DESC), esc_sid, esc_sid,
                            _run_level(), esc_cmd, esc_args))


def _schtasks(args, timeout=15):
    """运行 schtasks.exe（无窗口），返回 (returncode, stdout+stderr 文本)。"""
    try:
        import subprocess
        r = subprocess.run(["schtasks.exe"] + list(args), capture_output=True,
                           timeout=timeout, creationflags=_CREATE_NO_WINDOW)
        out = (r.stdout or b"") + (r.stderr or b"")
        text = ""
        for enc in ("mbcs", "utf-8", "gbk"):
            try:
                text = out.decode(enc)
                break
            except Exception:                          # noqa: BLE001
                continue
        if not text:
            text = out.decode("utf-8", "replace")
        return r.returncode, (text or "").strip()
    except Exception as exc:                           # noqa: BLE001
        return -1, str(exc)


def _invalidate_cache():
    _exists_cache["val"] = None
    _exists_cache["at"] = 0.0


def _task_exists():
    """任务计划里是否已登记 Yuhub（带 4 秒缓存，避免频繁起进程）。"""
    import time
    now = time.time()
    if _exists_cache["val"] is not None and now - _exists_cache["at"] < 4.0:
        return bool(_exists_cache["val"])
    rc, _out = _schtasks(["/Query", "/TN", TASK_NAME], timeout=8)
    val = (rc == 0)
    _exists_cache["val"] = val
    _exists_cache["at"] = now
    return val


def registered_command(name=VALUE_NAME):
    """读旧版 Run 键里残留的命令；没有该项则返回空串。"""
    if not is_supported():
        return ""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, name)
        return value or ""
    except FileNotFoundError:
        return ""
    except OSError:
        return ""


def _clear_legacy_run(name=VALUE_NAME):
    """删掉旧版写在 HKCU\\...\\Run 的值（没有也当成功）。"""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, name)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def is_enabled(name=VALUE_NAME):
    """当前是否已登记开机自启（任务计划里有任务，或旧版 Run 键残留）。

    以系统真实登记状态为准，而不是以某个本地配置开关为准——
    用户可能在任务计划程序 / 任务管理器里手动禁用，界面就该如实反映。
    """
    if not is_supported():
        return False
    if _task_exists():
        return True
    return bool(registered_command(name))


def enable(name=VALUE_NAME, command=None):
    """登记开机自启。返回 (是否成功, 命令或错误说明)。"""
    if not is_supported():
        return False, "当前系统不支持（仅 Windows）"
    try:
        import tempfile
        xml = task_xml()
        try:
            d = os.path.join(os.path.expandvars("%LOCALAPPDATA%"), "Yuhub")
            os.makedirs(d, exist_ok=True)
            xml_path = os.path.join(d, "autostart_task.xml")
        except Exception:                              # noqa: BLE001
            d = tempfile.gettempdir()
            xml_path = os.path.join(d, "yuhub_autostart_task.xml")
        with open(xml_path, "w", encoding="utf-16") as f:
            f.write(xml)
        rc, out = _schtasks(["/Create", "/TN", TASK_NAME, "/XML", xml_path, "/F"])
        if rc != 0:
            hint = out.splitlines()[0] if out else ("错误码 %s" % rc)
            _log("enable FAIL rc=%s out=%r" % (rc, out[:300]))
            return False, "登记计划任务失败：%s" % hint
        # 旧版 Run 项清掉，避免登录时和计划任务各拉起一次
        _clear_legacy_run(name)
        _invalidate_cache()
        cmd, args = launch_parts(True)
        _log("enable OK cmd=%s args=%s run_level=%s" % (cmd, args, _run_level()))
        return True, ("%s %s" % (cmd, args)).strip()
    except Exception as exc:                           # noqa: BLE001
        return False, "登记开机自启失败：%s" % exc


def disable(name=VALUE_NAME):
    """取消开机自启。返回 (是否成功, 错误说明)。

    「本来就没有」不算失败——用户的目标状态（不自启）已经达成。
    """
    if not is_supported():
        return False, "当前系统不支持（仅 Windows）"
    ok = True
    err = ""
    if _task_exists():
        rc, out = _schtasks(["/Delete", "/TN", TASK_NAME, "/F"])
        if rc != 0:
            ok = False
            err = out.splitlines()[0] if out else ("错误码 %s" % rc)
            _log("disable FAIL rc=%s out=%r" % (rc, out[:300]))
    _clear_legacy_run(name)
    _invalidate_cache()
    if ok:
        _log("disable OK")
    if not ok:
        return False, "删除计划任务失败：%s" % err
    return True, ""


def migrate_legacy(name=VALUE_NAME):
    """把旧版留在 HKCU\\...\\Run 的 Yuhub 项迁移成计划任务（每次启动最多一次）。

    旧版写的 Run 项对 requireAdministrator 的 exe 在登录时会被系统静默跳过，
    所以老用户即使开关显示"开"也实际不会自启；这里自动升级成任务计划。
    """
    global _migrated
    if _migrated or not is_supported():
        return False
    _migrated = True
    try:
        legacy = registered_command(name)
        if not legacy:
            return False
        if _task_exists():
            _clear_legacy_run(name)
            _log("migrate: 已有计划任务，清理旧 Run 残留")
            return True
        ok, info = enable(name)
        _log("migrate legacy Run -> 计划任务: %s（%s）"
             % ("成功" if ok else "失败", info))
        return ok
    except Exception as exc:                           # noqa: BLE001
        _log("migrate FAIL %r" % (exc,))
        return False


def set_enabled(flag, name=VALUE_NAME, command=None):
    """按目标状态开关自启，返回 (是否成功, 说明)。"""
    return enable(name, command) if flag else disable(name)


def program_of(cmd):
    """从命令行里取出「程序路径」部分，用于比对是否指向同一个可执行文件。

    取第一个被双引号包起来的片段；没有引号就取第一个空格前的 token。
    比对的目的是发现「程序被移动过、登记里还指着老路径」这种自启静默失效。
    """
    cmd = (cmd or "").strip()
    if not cmd:
        return ""
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end > 0:
            return cmd[1:end]
    return cmd.split(" ")[0]


def same_program(a, b):
    """两个命令行是否指向同一个程序（忽略大小写与路径分隔符差异）。"""
    pa, pb = program_of(a), program_of(b)
    if not pa or not pb:
        return False
    norm = lambda p: os.path.normcase(os.path.normpath(p))  # noqa: E731
    return norm(pa) == norm(pb)
