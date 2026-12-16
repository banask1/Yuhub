"""Yuhub 空间清理引擎（Dism++ Data.xml 移植版）。

规则来源：Dism++ 的 Data.xml（github.com/Chuyu-Team/Dism-Multi-language，
MIT License, Copyright (c) 2016 Chuyu-Team）；以及 LightC
（github.com/Chunyu33/light-c，LightC Source Available License v1.0，
Copyright (c) 2026 Evan Lau，经用户确认按非商用许可移植其缓存分类/白名单/
回收站与持久化数据保护逻辑）。本模块把其中 CleanCollection4
的清理项逐条移植为 Python 规则表：General 类激活规则（RootPath + Query +
Excluded + Applicable FileExist/RegExist）移植为声明式 Target，由下方的
"规则解释器"统一扫描/删除；Custom 类过程用系统能力原生复刻（DISM 组件
清理、wevtutil、传递优化缓存、卷影存储等），无法安全复刻的（CompactOS、
硬链接合并、过期驱动、Appx 系）不收录。风险 Level 沿用 Data.xml 原值：
0=最危险 … 3=最安全（与旧版 Yuhub 的语义一致）。

相对旧版引擎修复的问题：
  1. measure() 旧的 2.5s 超时会**静默少算**大目录体积 → 扫描值虚低、
     「已清理」也虚低。现在取消人为限时（扫描本来就在后台线程）。
  2. 旧 `delivery_downloads` 规则名叫「旧版 Windows 安装包」实际删的却是
     SoftwareDistribution\\DataStore（更新安装记录），名不副实；旧
     `win_event_logs` 标为高风险、且 evtx 被服务占用根本删不掉。现按
     Data.xml 拆成「Windows下载缓存 / Windows更新安装记录 / Windows事件」
     三条，事件日志走 wevtutil cl 正确清空。
  3. 旧引擎对目录一律"清空内容"，而 Dism++ 很多条目（Windows.old、
     $Windows.~BT、驱动解压目录、ProgramData\\temp 等）应当**整目录删除**，
     旧做法留下大量空壳目录还照报成功。现在区分 contents / entries 两种模式。
  4. 回收站原来只清系统盘，Dism++ 清所有固定磁盘的 $Recycle.Bin。已改。
  5. 补齐 Dism++ 有而旧版缺失的大项：Windows 日志全家桶、WinINet Cookies、
     NET 程序集缓存、Prefetch、WinSxS 临时文件、MSOCache、ClickToRun、
     Package Cache 系安装源、NuGet、各老版本备份、备份文件组等。

核心原则（与旧版一致）：
  先扫描后清理；一律彻底删除（目标本身是缓存/临时文件），调用方必须先
  二次确认；不碰用户数据；「已清理体积」以**删除前测量、删除后复查**的
  真实对象体积为准，不迷信磁盘读数。

权限模型：
  Yuhub.exe 清单写死 requireAdministrator，进程**本身就是管理员**，引擎
  直接以当前权限执行，不做任何二次提权/弹 UAC；个别条目权限不足时按项
  计入 failed 并如实汇报，绝不部分失败就整段报错。

跨设备兼容性：
  全部规则都是**路径驱动**的，不依赖任何硬件型号或厂商——NVIDIA / AMD /
  Intel / D3DSCache 的着色器缓存是并列规则，本机没有哪个厂商的目录就
  展开为空、条目自动置灰；DISM / vssadmin / wevtutil 的输出解析对系统
  语言做了降级处理（utf-8 → gbk → latin-1，数字与单位恒为 ASCII）。

2026-12-16（参考 LightC 的清理逻辑后补强）：
  * 回收站统计改为与资源管理器同口径：只算当前用户 SID 下成对的
    $I/$R 条目，体积取 $I 记录的原始大小（旧实现 measure 整个
    $Recycle.Bin，会把孤儿 $I 和其他用户/无配对数据都算进去，虚高）；
    清空优先走系统 API SHEmptyRecycleBinW，失败再回退脚本/手删。
  * 新增 2 条高置信度现代缓存规则（不属于 Data.xml）：
    - 浏览器缓存：Chrome / Edge / Brave / Firefox / Opera / 国产 Chromium
      各 profile 的 Cache / Code Cache / GPUCache / ShaderCache 等；
    - 应用缓存目录：用户 AppData 下目录名明确是 Cache / Code Cache /
      GPUCache / Service Worker / npm-cache / .pnpm-store 等的可重建缓存，
      显式跳过 Packages(MSIX)、EBWebView\\Default、Temp、Microsoft\\Windows
      以及浏览器目录（避免与既有规则或 browser_cache 重复统计/删除）。

2026-10-19 大修（1.1.7）：
  * query 语义修正：多个 query 是**并联**候选路径，单条里的 \\ 表示层级。
    旧实现把多个 query 当"逐级串联"、又把带 \\ 的整串与单个文件名比较，
    导致 driver_temp / windows_temp_install / qq_temp(TXSSO) / 全部
    AppData 日志 / thumbnail_cache 等规则一个条目都匹配不到（扫描恒 0）。
  * contents 模式补上 excluded（旧实现整段忽略，ClickToRun 会连
    MachineData/UserData 一起删掉 → Office 无法修复/卸载）。
  * 扫描/清理共用 `_contents_plan` + 跨 target 去重，保证"扫得出来 =
    清得掉"，且重叠 root 不再重复计数（实测 temp_files 5.26 GB → 2.63 GB，
    原来整整算了两遍）。
  * 删除链路：超长路径加 \\\\?\\ 前缀、失败后 takeown+icacls 重试、链接/联接
    只删链接本身；事件日志占用归入 skipped。
  * 还原点只统计「已用空间」，释放量用删前/删后实测差值。
"""

from __future__ import annotations

import ctypes
import fnmatch
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

IS_WIN = os.name == "nt"

# Win32 CREATE_NO_WINDOW：禁止给控制台子进程创建 conhost 窗口（防白窗闪烁）
_CREATE_NO_WINDOW = 0x08000000

# FILE_ATTRIBUTE_REPARSE_POINT：符号链接 / 目录联接（junction）都带这个位。
# 只看 os.path.islink 会漏掉 junction，而 junction 一旦被递归进去就会跨盘、
# 甚至兜回自身 —— 统计会虚高，删除可能删到别处。
_FILE_ATTRIBUTE_REPARSE_POINT = 0x400

# 长路径前缀阈值。Windows.old / WinSxS 里的路径经常超过 MAX_PATH(260)，
# 不加 \\?\ 前缀时 os.scandir / rmtree 会直接 ENOENT，表现为"删了但还在"。
_LONG_PATH_LIMIT = 240


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _long_path(path: str) -> str:
    """给超长路径加 \\\\?\\ 前缀（Windows API 绕过 MAX_PATH 260 的限制）。

    普通长度原样返回 —— 加前缀会改变 API 的路径解析规则（不再做 . / ..
    归一化），能用普通路径时不要加。
    """
    if not IS_WIN:
        return path
    p = os.path.abspath(path)
    if p.startswith("\\\\?\\") or len(p) < _LONG_PATH_LIMIT:
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def _is_reparse(path: str) -> bool:
    """是否符号链接 / 目录联接（不跟随，用于避免递归进别处）。"""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(getattr(st, "st_file_attributes", 0)
                & _FILE_ATTRIBUTE_REPARSE_POINT)


def human_bytes(n, digits=2):
    """字节数 → 易读字符串。"""
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "--"
    if n < 0:
        return "--"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    while n >= 1024 and i < len(units) - 1:
        n /= 1024.0
        i += 1
    if i == 0:
        return f"{int(n)} {units[0]}"
    return f"{n:.{digits}f} {units[i]}"


def drive_of(path):
    """取路径所在盘符（形如 "C:"）。"""
    p = os.path.abspath(path)
    d = os.path.splitdrive(p)[0]
    return d or "C:"


def drive_space(drive="C:") -> dict:
    """读取盘符的容量信息（ctypes 直调，微秒级）。"""
    letter = drive.rstrip("\\/").rstrip(":") + ":\\"
    free = ctypes.c_ulonglong(0)
    total = ctypes.c_ulonglong(0)
    if IS_WIN:
        try:
            ok = ctypes.windll.kernel32.GetDiskFreeSpaceExW(
                ctypes.c_wchar_p(letter),
                ctypes.byref(free),
                ctypes.byref(total),
                None,
            )
            if ok:
                f, t = free.value, total.value
                return {
                    "drive": letter.rstrip("\\"),
                    "free_bytes": f,
                    "total_bytes": t,
                    "used_bytes": t - f,
                    "percent": (t - f) / t * 100.0 if t else 0.0,
                }
        except Exception:
            pass
    try:
        u = shutil.disk_usage(letter)
        return {
            "drive": letter.rstrip("\\"),
            "free_bytes": u.free,
            "total_bytes": u.total,
            "used_bytes": u.used,
            "percent": u.used / u.total * 100.0 if u.total else 0.0,
        }
    except Exception:
        return {"drive": letter.rstrip("\\"), "free_bytes": 0,
                "total_bytes": 0, "used_bytes": 0, "percent": 0.0}


_ADMIN_CACHE = None


def is_admin():
    """当前进程**是否已提权**（TokenElevation，不能用 IsUserAnAdmin 判组）。

    Yuhub 由 exe 清单 requireAdministrator 启动，正常情况下恒为 True。
    这里只用于"权限不足时给一句人话"，引擎**不会**再弹 UAC 二次提权。
    """
    global _ADMIN_CACHE
    if _ADMIN_CACHE is not None:
        return _ADMIN_CACHE
    if not IS_WIN:
        _ADMIN_CACHE = False
        return False
    try:
        import winadmin
        _ADMIN_CACHE = bool(winadmin.is_elevated())
    except Exception:
        _ADMIN_CACHE = False
    return _ADMIN_CACHE


def fixed_drives() -> list[str]:
    """所有固定磁盘的盘根（形如 "C:\\"）。回收站 / Found.* / MSOCache 用。"""
    out = []
    if not IS_WIN:
        return out
    for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
        root = letter + ":\\"
        if os.path.isdir(root) and \
                ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) == 3:
            out.append(root)
    return out


def measure(path, max_seconds=None, cancel: Callable[[], bool] | None = None,
            deadline: float | None = None) -> int:
    """递归统计目录/文件体积（字节）。

    旧版带 2.5s 超时，实测大目录（几 GB 的缓存）经常被超时截断，扫描值
    严重虚低。现在**不再人为限时**（扫描跑在后台线程，取消走 cancel）；
    max_seconds 参数仅为兼容保留、不再生效。统计失败（无权限/不存在）按 0。

    deadline（time.monotonic 绝对时刻）是给"整条规则"用的预算：超时就返回
    已统计的部分，由调用方标记 partial —— 宁可显示 "≥ 12 GB（统计中被截断）"，
    也不能让一条规则把整轮扫描挂住（这就是"扫描卡死"的一大来源）。
    cancel 每 256 个条目检查一次，取消能在一秒内生效。
    """
    total = 0
    n = 0
    try:
        lp = _long_path(path)
        if _is_reparse(lp):
            # 链接本身按 0 计 —— 不计入它指向别处的内容（否则会虚高/串目录）
            return 0
        if os.path.isfile(lp):
            try:
                return os.path.getsize(lp)
            except OSError:
                return 0
        if not os.path.isdir(lp):
            return 0
        stack = [lp]
        while stack:
            if cancel and cancel():
                break
            if deadline and time.monotonic() > deadline:
                break
            cur = stack.pop()
            try:
                with os.scandir(cur) as it:
                    for entry in it:
                        n += 1
                        if (n & 0xFF) == 0:
                            if cancel and cancel():
                                return total
                            if deadline and time.monotonic() > deadline:
                                return total
                        try:
                            st = entry.stat(follow_symlinks=False)
                            if getattr(st, "st_file_attributes", 0) \
                                    & _FILE_ATTRIBUTE_REPARSE_POINT:
                                continue
                            # 硬链接按真实占用统计即可（Windows 上不做去重，
                            # 与资源管理器口径一致，也避免为统计建全局索引）
                            if stat.S_ISDIR(st.st_mode):
                                stack.append(entry.path)
                            else:
                                total += st.st_size
                        except OSError:
                            continue
            except OSError:
                continue
    except Exception:
        pass
    return total


# ---------------------------------------------------------------------------
# 路径表达式求值（对应 Data.xml 的 %var% / ?GetRegSz / ?GetFileVersion /
# ?GetIniData 写法）
# ---------------------------------------------------------------------------
_CUSTOM_ENV = None


def _custom_env() -> dict:
    """Data.xml 里的非标准环境变量 → 实际路径。"""
    global _CUSTOM_ENV
    if _CUSTOM_ENV is None:
        win = os.environ.get("SystemRoot", r"C:\Windows")
        docs = ""
        if IS_WIN:
            try:
                import winreg
                with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Explorer"
                    r"\User Shell Folders",
                ) as k:
                    docs = os.path.expandvars(str(winreg.QueryValueEx(k, "Personal")[0]))
            except Exception:
                docs = ""
        if not docs:
            docs = os.path.join(os.path.expanduser("~"), "Documents")
        _CUSTOM_ENV = {
            "SYSTEM": os.path.join(win, "System32"),
            "SYSTEMX86": os.path.join(win, "SysWOW64"),
            "DOCUMENTS": docs,
        }
    return _CUSTOM_ENV


def _expand_vars(raw: str) -> str:
    """展开 %VAR%（含 Data.xml 的 %System% / %SystemX86% / %Documents%）。"""
    def _sub(m):
        name = m.group(1).upper()
        if name in _custom_env():
            return _custom_env()[name]
        return os.environ.get(name, m.group(0))
    return re.sub(r"%([A-Za-z_()0-9]+)%", _sub, raw)


def _get_reg_sz(key_path: str, value: str, expand: bool) -> str:
    if not IS_WIN:
        return ""
    try:
        import winreg
        hive_name, sub = key_path.split("\\", 1)
        hive = {
            "HKEY_LOCAL_MACHINE": winreg.HKEY_LOCAL_MACHINE,
            "HKEY_CURRENT_USER": winreg.HKEY_CURRENT_USER,
            "HKEY_CLASSES_ROOT": winreg.HKEY_CLASSES_ROOT,
        }.get(hive_name.upper())
        if hive is None:
            return ""
        # Dism++ 的 Wow64 写法在 64 位进程下天然读 64 位视图，无需额外处理
        access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        try:
            k = winreg.OpenKey(hive, sub, 0, access)
        except OSError:
            k = winreg.OpenKey(hive, sub, 0, winreg.KEY_READ)
        with k:
            v = str(winreg.QueryValueEx(k, value)[0])
        return os.path.expandvars(v) if expand else v
    except Exception:
        return ""


def _get_file_version(exe_path: str) -> str:
    """读 exe/dll 的文件版本（"1.2.3.4"）。用于"老版本备份"条目的排除项。"""
    if not IS_WIN or not exe_path or not os.path.isfile(exe_path):
        return ""
    try:
        ver = ctypes.windll.version
        size = ver.GetFileVersionInfoSizeW(ctypes.c_wchar_p(exe_path), None)
        if not size:
            return ""
        data = ctypes.create_string_buffer(size)
        if not ver.GetFileVersionInfoW(ctypes.c_wchar_p(exe_path), 0, size, data):
            return ""
        val = ctypes.c_void_p(0)
        val_len = ctypes.c_uint(0)
        if not ver.VerQueryValueW(data, "\\", ctypes.byref(val), ctypes.byref(val_len)):
            return ""
        # VS_FIXEDFILEINFO：dwFileVersionMS/LS 在偏移 8/12（跨 4 字节签名字段后）
        u32 = ctypes.cast(val, ctypes.POINTER(ctypes.c_uint32 * 5)).contents
        ms, ls = u32[3], u32[4]
        return "%d.%d.%d.%d" % (ms >> 16, ms & 0xFFFF, ls >> 16, ls & 0xFFFF)
    except Exception:
        return ""


def _get_ini_data(ini_path: str, section: str, key: str) -> str:
    if not IS_WIN or not os.path.isfile(ini_path):
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        ctypes.windll.kernel32.GetPrivateProfileStringW(
            ctypes.c_wchar_p(section), ctypes.c_wchar_p(key), "",
            buf, 512, ctypes.c_wchar_p(ini_path),
        )
        return buf.value.strip()
    except Exception:
        return ""


def _eval_expr(raw: str, root_ctx: str = "") -> str:
    """求值一个路径表达式。

    支持：?GetRegSz(HIVE\\KEY,Value[,True/False])、?GetFileVersion(%Root%x.exe)、
    ?GetIniData(%Root%x.ini,Sec,Key)，函数后可以拼接字面后缀
    （如 ...GetRegSz(...)DwnlData\\）；其余按 %var% 展开。返回失败得空串。
    """
    if not raw:
        return ""
    raw = raw.strip()
    while raw.startswith("?"):
        m = re.match(r"\?([A-Za-z]+)\(", raw)
        if not m:
            return ""
        fname = m.group(1)
        # 找与 "(" 配对的 ")"（参数里一般不含括号，按计数配对兜底）
        depth = 0
        close = -1
        for i in range(m.end() - 1, len(raw)):
            if raw[i] == "(":
                depth += 1
            elif raw[i] == ")":
                depth -= 1
                if depth == 0:
                    close = i
                    break
        if close < 0:
            return ""
        args_str = raw[m.end():close]
        suffix = raw[close + 1:]
        args = [a.strip() for a in args_str.split(",")] if args_str else []
        args = [a.replace("%Root%", root_ctx) for a in args]
        val = ""
        try:
            if fname == "GetRegSz" and len(args) >= 2:
                expand = len(args) >= 3 and args[2].lower() == "true"
                val = _get_reg_sz(args[0], args[1], expand)
            elif fname == "GetFileVersion" and args:
                val = _get_file_version(args[0])
            elif fname == "GetIniData" and len(args) >= 3:
                val = _get_ini_data(args[0], args[1], args[2])
        except Exception:
            val = ""
        if not val:
            return ""
        raw = val + suffix
    out = _expand_vars(raw)
    if ".." in out:                        # WPS 的 InstallRoot\..\ 写法
        out = os.path.normpath(out)
    return out


# ---------------------------------------------------------------------------
# 目标解析：RootPath 展开与 Query/Excluded 匹配
# ---------------------------------------------------------------------------
@dataclass
class Target:
    """一个激活目标（对应 Data.xml 的 <Activate><General .../>）。

    mode:
      contents —— 清空 root 目录的内容、保留目录本身（Data.xml 无 Flags
                  无 Query 的写法，如 %Temp%）；
      entries  —— 按 query 相对模式匹配 root 下的条目并**整条删除**
                  （Data.xml 带 Query 的写法；Flags=Directory 同此）。
    query —— **并联**的多条相对路径模式，每条内部用 \\ 表示层级：
               ("AMD", "Intel", "NVIDIA")            → root\\AMD|root\\Intel|root\\NVIDIA
               ("Local\\Microsoft\\Windows\\*.log",)  → 逐级下钻
    excluded —— 要保留的子项名/通配符，或 ?函数 形式的动态版本号；
                两种 mode 都必须遵守（contents 曾经整段忽略它）。
    file_only —— 只匹配文件（Data.xml Flags=File，如 Windows 日志 *.log）。
    """

    root: str
    query: tuple = ()
    excluded: tuple = ()
    file_only: bool = False
    mode: str = "contents"


def T(root, *query, excl=(), file_only=False, mode=None):
    """Target 简写构造器。给了 query 就是 entries 模式。"""
    if mode is None:
        mode = "entries" if query else "contents"
    return Target(root=root, query=tuple(query), excluded=tuple(excl),
                  file_only=file_only, mode=mode)


def _expand_root(expr: str) -> list[str]:
    """把 RootPath 表达式展开成实际存在的目录列表。

    支持 '*'/'?' 通配段（逐级按目录名匹配），'*\\' / '*\\X\\Y' 展开为
    所有固定磁盘。返回的一定是已存在的目录。
    """
    s = _eval_expr(expr)
    if not s:
        return []
    s = s.replace("/", "\\")
    parts = [p for p in s.split("\\") if p]
    if not parts:
        return []
    drive = ""
    if len(parts[0]) == 2 and parts[0][1] == ":":
        drive, segs = parts[0], parts[1:]
    elif parts[0] == "*":
        drive, segs = "*", parts[1:]
    else:
        return []
    if drive == "*":
        cur = fixed_drives()
        if not segs:
            return cur
    else:
        cur = [drive + "\\"]
    for seg in segs:
        if ("*" in seg) or ("?" in seg):
            nxt = []
            for base in cur:
                try:
                    entries = os.listdir(base)
                except OSError:
                    continue
                for name in entries:
                    if fnmatch.fnmatch(name, seg) and \
                            os.path.isdir(os.path.join(base, name)):
                        nxt.append(os.path.join(base, name))
            cur = nxt
        else:
            cur = [os.path.join(b, seg) for b in cur]
    return [c for c in cur if os.path.isdir(c)]


def _excluded_match(name: str, excluded: tuple, values: list[str]) -> bool:
    for ex in list(excluded) + list(values):
        if not ex:
            continue
        if ("*" in ex) or ("?" in ex):
            if fnmatch.fnmatch(name, ex):
                return True
        elif name.lower() == ex.lower():
            return True
    return False


def _match_chain(base: str, segs: list[str], tgt: Target, dyn_excl: list[str]):
    """按"一级一个模式"递归匹配一条相对路径。segs 已按反斜杠拆好。"""
    pat, rest = segs[0], segs[1:]
    try:
        it = os.scandir(base)
    except OSError:
        return
    with it:
        for entry in it:
            # 用 fnmatchcase + 预先 lower：Windows 大小写不敏感，但 fnmatch
            # 的 normcase 会把 / 也改掉，这里只做小写比较，行为可预期。
            if not fnmatch.fnmatchcase(entry.name.lower(), pat.lower()):
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=False)
            except OSError:
                continue
            if rest:
                if is_dir:
                    yield from _match_chain(entry.path, rest, tgt, dyn_excl)
                continue
            if tgt.file_only and is_dir:
                continue
            if _excluded_match(entry.name, tgt.excluded, dyn_excl):
                continue
            yield entry.path


def _iter_matches(root_dir: str, tgt: Target, dyn_excl: list[str]):
    """把 query 里每条模式当作**一条相对路径**去匹配 root_dir（结果去重）。

    关键语义（旧实现错在这里）：
      * query 的多个元素是**并联**（候选路径），不是"逐级串联"。旧代码把
        ("AMD","Intel","NVIDIA") 当成 root\\AMD\\Intel\\NVIDIA 一条链，
        于是这类规则一条都匹配不到 —— 扫描恒 0、点了也删不掉。
      * 单条模式里的 `\\` 表示层级，如 `Local\\Microsoft\\Windows\\*.log`
        要从 root 逐级走下去（旧代码拿整串和单个文件名比较，永远不相等）。
    """
    seen = set()
    for pat in tgt.query:
        segs = [s for s in str(pat).replace("/", "\\").split("\\") if s]
        if not segs:
            continue
        for p in _match_chain(root_dir, segs, tgt, dyn_excl):
            key = os.path.normcase(p)
            if key in seen:
                continue
            seen.add(key)
            yield p


# ---------------------------------------------------------------------------
# 现代应用缓存（浏览器 / Electron / 包管理器）——按高置信度缓存目录名识别
# ---------------------------------------------------------------------------
# 只认目录名明确表达"缓存"语义的段，不按扩展名全盘扫。以下路径已由别的
# 规则负责，这里必须跳过，避免跨规则重复统计/重复删除：
#   %LOCALAPPDATA%\Temp / Packages(MSIX) / Microsoft\Windows\* / CrashDumps /
#   D3DSCache / Intel\ShaderCache / 各浏览器目录（browser_cache 规则负责）。
# EBWebView\Default 保存 WebView2 应用的持久化 Profile（Local Storage /
# IndexedDB / 登录态），按整棵子树保护，不碰其中任何内容。
_APP_CACHE_NAMES = frozenset({
    "cache", "caches", "cache2", ".cache", "cache data",
    "code cache", "gpucache", "shadercache", "grshadercache",
    "graphitedawncache", "dawngraphitecache", "dawnwebgpucache",
    "service worker", "media cache", "startupcache", "cache-tmp",
    "crash reports", "npm-cache", "pnpm-cache", "cacheddata", ".pnpm-store",
})
_APP_CACHE_SKIP_SUFFIXES = (
    r"\appdata\local\packages",
    r"\appdata\local\temp",
    r"\appdata\local\microsoft\windows",
    r"\appdata\local\programs",
    r"\appdata\local\crashdumps",
    r"\appdata\local\d3dscache",
    r"\appdata\local\intel\shadercache",
    r"\appdata\local\yuhub",
    r"\appdata\roaming\yuhub",
    r"\ebwebview\default",
)
_APP_CACHE_BROWSER_MARKERS = (
    r"\google\chrome", r"\microsoft\edge", r"\bravesoftware",
    r"\mozilla\firefox", r"\opera software", r"\tencent\qqbrowser",
    r"\360chrome", r"\360se6", r"\ucbrowser", r"\vivaldi",
    r"\yandexbrowser", r"\centbrowser", r"\sogouexplorer",
    r"\2345explorer", r"\liebao",
)
_APP_CACHE_DEPTH = 6


def _app_cache_users_roots() -> list[str]:
    """所有用户配置下的 AppData 三根（Local / Roaming / LocalLow）。"""
    profiles = []
    users_root = os.path.join(os.environ.get("SystemDrive", "C:") + "\\",
                              "Users")
    try:
        for name in os.listdir(users_root):
            if name.lower() in ("default", "public", "all users",
                                "default user"):
                continue
            p = os.path.join(users_root, name)
            if os.path.isdir(p):
                profiles.append(p)
    except OSError:
        pass
    prof = os.environ.get("USERPROFILE", "")
    if prof and os.path.isdir(prof):
        known = {os.path.normcase(p) for p in profiles}
        if os.path.normcase(prof) not in known:
            profiles.append(prof)
    roots = []
    for p in profiles:
        for sub in (r"AppData\Local", r"AppData\Roaming", r"AppData\LocalLow"):
            r = os.path.join(p, sub)
            if os.path.isdir(r):
                roots.append(r)
    return roots


# LightC deep_junk.rs / scan_engine.rs：WebView2 / MSIX 持久化数据目录。
# 这些目录保存登录态、本地存储和站点索引，删除会导致应用丢数据/会话；
# 扫描与删除共用的 plan 里统一拦，作为白名单跳过之外的第二道防线。
_PERSISTENT_APP_PROFILE_MARKERS = (
    "\\ebwebview\\default\\",
    "\\local storage\\",
    "\\indexeddb\\",
    "\\session storage\\",
    "\\databases\\",
    "\\file system\\",
    "\\shared_proto_db\\",
    "\\shared dictionary\\",
    "\\autofillaimodelcache\\",
    "\\autofillstrikedatabase\\",
    "\\budgetdatabase\\",
    "\\browsingtopicssitedata",
    "\\browsingtopicsstate",
    "\\bookmarkmergedsurfaceordering",
)


def _is_persistent_app_profile_path(path) -> bool:
    """是否为 WebView2 / MSIX 应用的持久化 Profile 数据（LightC 同款判定）。"""
    s = str(path).replace("/", "\\").lower()
    if "\\appdata\\local\\packages\\" not in s and "\\ebwebview\\" not in s:
        return False
    return any(m in s for m in _PERSISTENT_APP_PROFILE_MARKERS)


def _app_cache_is_candidate(name_low: str, path_low: str) -> bool:
    """目录名是否命中的应用缓存白名单。"""
    if name_low in _APP_CACHE_NAMES:
        return True
    # Steam htmlcache / Epic webcache(_4430) 等非常规名字：限定在已知应用目录内
    if "\\epicgameslauncher\\" in path_low and name_low.startswith("webcache"):
        return True
    return name_low in ("htmlcache", "webcache") and (
        "\\steam\\" in path_low or "\\epicgameslauncher\\" in path_low)


def _app_cache_discover(cancel=None) -> list[str]:
    """遍历 AppData 三根，找出所有高置信度应用缓存目录（不进入命中目录）。"""
    found: list[str] = []
    temp_roots = set()
    for var in ("TEMP", "TMP"):
        v = os.environ.get(var, "")
        if v:
            try:
                temp_roots.add(os.path.normpath(v).lower().rstrip("\\"))
            except Exception:
                pass
    stack = [(r, 1) for r in _app_cache_users_roots()]
    while stack:
        if cancel and cancel():
            break
        d, depth = stack.pop()
        try:
            with os.scandir(_long_path(d)) as it:
                entries = list(it)
        except OSError:
            continue
        for entry in entries:
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            p = entry.path
            if p.startswith("\\\\?\\"):
                p = p[4:]
            if _is_self_meipass(p):
                continue
            lp = p.lower()
            if any(lp == tr or lp.startswith(tr + "\\") for tr in temp_roots):
                continue
            if any(lp.endswith(m) for m in _APP_CACHE_SKIP_SUFFIXES):
                continue
            if any(m in lp for m in _APP_CACHE_BROWSER_MARKERS):
                continue
            if _app_cache_is_candidate(entry.name.lower(), lp):
                found.append(p)
                continue
            if depth < _APP_CACHE_DEPTH:
                stack.append((p, depth + 1))
    found.sort(key=lambda s: s.lower())
    return found


def _browser_cache_targets() -> list[Target]:
    """浏览器 profile 下的缓存目录（contents 模式：清空内容、保留目录）。"""
    out: list[Target] = []
    profile_caches = ("Cache", "Code Cache", "GPUCache", "ShaderCache",
                      "Service Worker", "Media Cache", "ScriptCache")
    top_caches = ("ShaderCache", "GrShaderCache", "GraphiteDawnCache",
                  "DawnGraphiteCache", "DawnWebGPUCache")
    chromium = [
        r"Google\Chrome\User Data",
        r"Microsoft\Edge\User Data",
        r"BraveSoftware\Brave-Browser\User Data",
        r"Tencent\QQBrowser\User Data",
        r"360Chrome\Chrome\User Data",
        r"360se6\User Data",
        r"UCBrowser\User Data",
        r"Vivaldi\User Data",
        r"YandexBrowser\User Data",
        r"CentBrowser\User Data",
    ]
    for ud in chromium:
        for c in profile_caches:
            out.append(T("%LocalAppData%\\" + ud + "\\*\\" + c,
                         mode="contents"))
        for c in top_caches:
            out.append(T("%LocalAppData%\\" + ud + "\\" + c,
                         mode="contents"))
    for env in ("%LocalAppData%", "%AppData%"):
        for base in ("Opera Software\\Opera Stable",
                     "Opera Software\\Opera GX Stable"):
            for c in profile_caches:
                out.append(T(env + "\\" + base + "\\" + c, mode="contents"))
        for c in ("cache2", "startupCache"):
            out.append(T(env + "\\Mozilla\\Firefox\\Profiles\\*\\" + c,
                         mode="contents"))
        out.append(T(env + r"\Mozilla\Firefox\Crash Reports",
                     mode="contents"))
    return out


# contents 模式的安全护栏：这些目录绝不允许被"清空内容"
_CRITICAL_CACHE = None


def _self_meipass():
    """当前 PyInstaller onefile 进程的解压目录（源码态返回 None）。

    为什么清理器必须认识它：`Yuhub.spec` 是单 EXE onefile，运行期把
    `datas`（easytier / accel / ffmpeg / 图标…）解压到 `%Temp%\\_MEIxxxxxx`，
    而 `temp_files` 规则恰好以 contents 模式清空 `%Temp%`。`sys._MEIPASS`
    是**进程启动时的一次性快照**，同进程内无法重建 —— 一旦被删，联机页
    就报「内置 EasyTier 资源缺失」，退出重开才好（用户报的正是这个）。
    """
    raw = getattr(sys, "_MEIPASS", "")
    if not raw:
        return None
    try:
        return os.path.normcase(os.path.abspath(raw))
    except Exception:
        return None


def _is_self_meipass(path) -> bool:
    """path 是不是当前进程的内置资源目录（或其内部条目）——是就不能删。"""
    d = _self_meipass()
    if not d:
        return False
    try:
        p = os.path.normcase(os.path.abspath(str(path)))
    except Exception:
        return False
    return p == d or p.startswith(d + os.sep)


def _critical_roots() -> set:
    """关键目录集合（进程生命周期内不变，缓存一次）。"""
    global _CRITICAL_CACHE
    if _CRITICAL_CACHE is not None:
        return _CRITICAL_CACHE
    win = os.environ.get("SystemRoot", r"C:\Windows")
    sysdrive = os.environ.get("SystemDrive", "C:") + "\\"
    prof = os.environ.get("USERPROFILE", "")
    _CRITICAL_CACHE = {
        os.path.normpath(x).lower() for x in (
            sysdrive, win, os.path.join(win, "System32"),
            os.path.join(win, "SysWOW64"),
            os.path.join(sysdrive, "Users"),
            os.path.join(sysdrive, "Program Files"),
            os.path.join(sysdrive, "Program Files (x86)"),
            os.environ.get("ProgramData", ""),
            prof,
            os.path.join(prof, "AppData") if prof else "",
            os.path.join(prof, "AppData", "Local") if prof else "",
            os.path.join(prof, "AppData", "Roaming") if prof else "",
        ) if x
    }
    return _CRITICAL_CACHE


def _root_blocked(root_dir: str) -> bool:
    """contents 模式下该根是否被安全护栏拒绝。

    ⚠️ 只判断"root 恰好就是 _MEIPASS"，**不能**把 _MEIPASS 塞进
    `_critical_roots()` 后拿去匹配 `%Temp%` 的父链 —— 那会让整条
    `temp_files` 规则失效。子项级排除在 `_contents_plan` 里做。
    """
    if _is_self_meipass(root_dir):
        return True
    return os.path.normpath(root_dir).lower() in _critical_roots()


# ---------------------------------------------------------------------------
# 规则定义（逐条对应 Data.xml CleanCollection4，Name/Level/Warning 原样移植）
# ---------------------------------------------------------------------------
@dataclass
class CleanRule:
    """一条可勾选的清理项。"""

    key: str
    name: str
    desc: str
    group: str
    level: int = 2           # Dism++ Data.xml：0=最危险 … 3=最安全
    admin: bool = False      # 元数据：该条目通常需要管理员权限才能删干净。
                             # 程序本身已由 exe 清单保证管理员启动，引擎不再
                             # 做任何二次提权；万一权限不足，逐项计入 failed。
    targets: list = field(default_factory=list)   # Target 列表
    warning: str = ""        # Data.xml 的 <Warning>（原样移植）
    special: str = ""        # 特殊处理：见 _SPECIALS
    slow_scan: bool = False  # 扫描很慢（要跑外部命令，几十秒~两分钟）→ 排最后
    # 运行期状态
    size: int = 0
    file_count: int = 0
    scanned: bool = False
    available: bool = False
    partial: bool = False    # True = 扫描被预算截断，size 只是下限

    @property
    def risky(self):
        return self.level <= 1


GROUP_TEMP = "临时文件"
GROUP_CACHE = "缓存文件"
GROUP_GPU = "显卡缓存"
GROUP_SYSTEM = "系统相关"
GROUP_EXPIRED = "过期文件"
GROUP_APP = "应用程序"
GROUP_BACKUP = "备份文件"

GROUP_ORDER = [GROUP_TEMP, GROUP_CACHE, GROUP_GPU, GROUP_SYSTEM,
               GROUP_EXPIRED, GROUP_APP, GROUP_BACKUP]


def build_rules() -> list[CleanRule]:
    """构建全部清理规则（对照官方 Data.xml v10.1.1002.2 逐条移植）。

    官方 CleanCollection4 共 73 项：
      - 全部通用路径型规则（General/Query/Excluded，含动态 ?GetRegSz 等）
        已移植，另补充 3 条本机显卡着色器缓存；
      - 官方自定义程序型（Custom ProcName）中，已实现 DismComponentCleanup
        → dism_component、NCSRPointOnlineCleanup → sr_points；
        NCPackageCacheFolderCleanup / NCVSPackageCacheCleanup 以等价的
        目录型规则落地（官方 Warning 原样保留）；
      - 未移植（依赖 DISM API / 系统级改动，风险高且本工具不提供）：
        以前的Dism++组件（%0% 自我目录）、系统自带Appx应用(DismAppxsCleanup)、
        Installer目录(NCInstallerFolderCleanup)、损坏的Appx、过期Appx应用、
        CompactOs、硬链接合并、过期驱动(DismDriverCleanup)。
    """
    rules: list[CleanRule] = []

    def add(key, name, desc, group, level, targets, admin=False,
            warning="", special="", slow=False):
        rules.append(CleanRule(key=key, name=name, desc=desc, group=group,
                               level=level, targets=list(targets), admin=admin,
                               warning=warning, special=special,
                               slow_scan=slow))

    U = r"%SystemDrive%\Users\*"

    # ================= 临时文件 =================
    # Data.xml「临时文件」(L2)
    add("temp_files", "临时文件",
        "系统与各程序为用户产生的临时文件（用户/系统 Temp、UWP 容器、"
        "磁盘检查残留 Found.* 等）。",
        GROUP_TEMP, 2, [
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet"
              r"\Control\Session Manager\Environment,TEMP)"),
            T(r"%Temp%"),
            T(r"%SystemRoot%\Temp"),
            T(r"%SystemRoot%\SystemTemp"),   # LightC deep_junk: Win10 1809+ 系统临时目录
            T(U + r"\AppData\Local\Temp"),
            T(U + r"\AppData\Local\Packages\*\AC\Temp"),
            T(U + r"\AppData\Local\Packages\*\AC\#!*\Temp"),
            T(r"%SystemRoot%\ServiceProfiles\*\AppData\Local\Temp"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Local\Temp"),
            T(r"%SystemRoot%\SysWOW64\config\systemprofile\AppData\Local\Temp"),
            T("*", "Found.*", mode="entries"),          # 磁盘检查碎片目录
        ], admin=True)

    # Data.xml「Windows日志」（by chenyu、YukiSakura）(L3)
    add("windows_logs", "Windows 日志",
        "Windows 在运行时产生的各类日志（系统目录、组件日志、WinSAT、"
        "WDI、CLR 等），清理后不影响系统运行。",
        GROUP_TEMP, 3, [
            T(r"%SystemRoot%", "*.log", "*.bak", "*log.txt", "SchedLgU.txt",
              r"Performance\WinSAT\*.log",
              file_only=True, mode="entries"),
            T(U + r"\AppData",
              r"Local\Microsoft\Windows\*.log", r"Local\MigWiz\*.log",
              r"Local\Microsoft\CLR_*\*.log", r"Local\Microsoft\CLR_*\*\*.log",
              r"Roaming\Microsoft\Windows\*.log",
              file_only=True, mode="entries"),
            T(r"%SystemDrive%\Logs"),
            T(r"%SystemRoot%\Logs"),
            T(r"%SystemRoot%\Performance\WinSAT\DataStore"),
            T(r"*\System Volume Information\Chkdsk"),
            T(r"%ProgramData%\USOShared\Logs"),
            T(r"%SystemRoot%\System32\WDI\LogFiles\*"),
            T(r"%SystemRoot%\System32\LogFiles\*"),
            T(r"%SystemRoot%\debug"),
            # UWP 容器里的 CLR 日志。这四条原来把 *.log 写在 RootPath 里、又
            # 声明 mode="entries" 却不给 query —— 模式为空 ⇒ 一个都匹配不到；
            # 且 RootPath 的通配只在"目录"上展开，以 *.log 结尾的 root 本就
            # 不会存在。现在把容器根当 root、日志路径放 query（并联两种层级）。
            T(U + r"\AppData\Local\Packages\*\AC",
              r"Microsoft\CLR_*\*.log", r"#!*\Microsoft\CLR_*\*.log",
              file_only=True, mode="entries"),
            T(U + r"\AppData\Local\Packages\*\AC",
              r"Microsoft\CLR_*\*\*.log", r"#!*\Microsoft\CLR_*\*\*.log",
              file_only=True, mode="entries"),
            T(r"%SystemRoot%\Panther"),   # LightC deep_junk LogFiles：升级日志/xml
        ], admin=True)

    # Data.xml「WinSxS临时文件」(L3)
    add("winsxs_temp", "WinSxS 临时文件",
        "系统更新时在 WinSxS 与 CbsTemp 里产生的临时文件。",
        GROUP_TEMP, 3, [
            T(r"%SystemRoot%\WinSxS\ManifestCache"),
            T(r"%SystemRoot%\CbsTemp"),
        ], admin=True)

    # Data.xml「常见的驱动临时解压目录」(L3)。Dism++ 还删盘根 "Prog"，
    # 那不是标准目录、误删用户自建目录的风险大，这里刻意不收。
    add("driver_temp", "常见的驱动临时解压目录",
        "Intel、AMD、NVIDIA 驱动在安装时留在盘根的解压目录。",
        GROUP_TEMP, 3, [
            T(r"%SystemDrive%", "AMD", "Intel", "NVIDIA", mode="entries"),
        ], admin=True)

    # Data.xml「Windows临时安装文件」(L2)
    add("windows_temp_install", "Windows 临时安装文件",
        "在系统升级或者还原后留下的系统临时安装文件，如果确定当前没有"
        "在升级系统，可以安全删除。",
        GROUP_TEMP, 2, [
            T(r"%SystemDrive%", "$Windows.~BT", "$Windows.~WS", "$Windows.~LS",
              mode="entries"),
        ], admin=True)

    # Data.xml「QQ临时数据」(L2)
    add("qq_temp", "QQ 临时数据",
        "QQ 运行时产生的临时文件与日志，不影响 QQ 消息记录。",
        GROUP_TEMP, 2, [
            T(U + r"\AppData\Roaming\Tencent", "AndroidAssist", "AndroidServer",
              "Logs", r"TXSSO\SetupLogs", r"TXSSO\SSOTemp", mode="entries"),
            T(U + r"\AppData\Roaming\Tencent\Users\*\WinTemp\*"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData"
              r"\Roaming\Tencent"),
        ])

    # Data.xml「YY临时文件」(L2)
    add("yy_temp", "YY 临时文件",
        "YY 运行时产生的临时文件与日志。",
        GROUP_TEMP, 2, [
            T(U + r"\AppData\Roaming\duowan\yy", "log", "Cache", mode="entries"),
        ])

    # Data.xml「腾讯相关软件下载目录」(L3)
    add("tencent_temp", "腾讯相关软件下载目录",
        "腾讯相关软件更新时留下的残留（ProgramData\\temp）。",
        GROUP_TEMP, 3, [
            T(r"%ProgramData%", "temp", mode="entries"),
        ], admin=True)

    # Data.xml「微软拼音安装文件」(L3)
    add("kunlun_input", "微软拼音安装文件",
        "微软拼音升级程序遗留下的安装文件。",
        GROUP_TEMP, 3, [
            T(U + r"\AppData\LocalLow", "KunlunInput", mode="entries"),
        ])

    # Data.xml「百度网盘日志」(L3)
    add("baidu_netdisk_logs", "百度网盘日志",
        "百度网盘运行时产生的日志文件。",
        GROUP_TEMP, 3, [
            T(r"%APPDATA%\BaiduYunKernel\Data"),
            T(r"%APPDATA%\BaiduYunGuanjia\logs"),
        ])

    # Data.xml「飞信日志」(L3)
    add("fetion_logs", "飞信日志",
        "飞信运行时产生的日志文件。",
        GROUP_TEMP, 3, [
            T(r"%APPDATA%\FetionV5"),
        ])

    # Data.xml「回收站」(L3) —— 所有固定磁盘
    add("recycle_bin", "回收站",
        "清空所有磁盘回收站中已删除的文件（不可恢复）。",
        GROUP_TEMP, 3, [], special="recycle")

    # Data.xml「系统以及程序崩溃dmp文件」（by YukiSakura）(L1)
    add("crash_dumps", "崩溃转储文件",
        "系统蓝屏或程序崩溃时产生的 dmp 文件（排查问题用，平时可删）。",
        GROUP_TEMP, 1, [
            T(U + r"\appdata\local", "crashdumps", mode="entries"),
            T(r"%SystemRoot%", "MEMORY.DMP", "Minidump", mode="entries"),
        ])

    # Data.xml「微软系安软无用文件」(L2)
    add("ms_av_temp", "微软系安软无用文件",
        "Windows Defender、MSE、SCEP 等微软系安全软件的无用副本与支持文件。",
        GROUP_TEMP, 2, [
            T(r"%ProgramData%\Microsoft\Windows Defender\LocalCopy"),
            T(r"%ProgramData%\Microsoft\Windows Defender\Support"),
            T(r"%ProgramData%\Microsoft\Windows Defender"
              r"\Network Inspection System\Support"),
            T(r"%ProgramData%\Microsoft\Microsoft Antimalware\LocalCopy"),
            T(r"%ProgramData%\Microsoft\Microsoft Antimalware\Support"),
            T(r"%ProgramData%\Microsoft\Microsoft Antimalware"
              r"\Network Inspection System\Support"),
        ], admin=True)

    # Data.xml「Visual Studio日志」(L2)
    add("vs_logs", "Visual Studio 日志",
        "使用 Visual Studio 所产生的日志。",
        GROUP_TEMP, 2, [
            T(U + r"\AppData\Local\Microsoft\VisualStudio\SettingsLogs"),
        ])

    # Data.xml「IDM临时文件」（by MS-PC2）(L2)
    add("idm_temp", "IDM 临时文件",
        "Internet Download Manager 的临时下载文件。",
        GROUP_TEMP, 2, [
            T(r"?GetRegSz(HKEY_CURRENT_USER\Software\DownloadManager,TempPath)"
              r"DwnlData"),
        ], warning="清理 IDM 临时文件可能导致正在下载的任务需要重新下载！")

    # Data.xml「英伟达驱动安装包」（by Ailick）(L1)
    add("nvidia_downloader", "英伟达驱动安装包",
        "NVIDIA GeForce Experience 更新驱动时下载的安装包。",
        GROUP_TEMP, 1, [
            T(r"%ProgramData%\NVIDIA Corporation\Downloader"),
            T(r"%ProgramData%\NVIDIA\Downloader"),   # LightC deep_junk InstallerTemp
        ], admin=True)

    # Data.xml「小红伞临时文件」(L0)
    add("avira_temp", "小红伞临时文件",
        "小红伞在自动升级过程中残留的临时文件。",
        GROUP_TEMP, 0, [
            T(r"%ProgramData%\Avira\*", "TEMP", "BACKUP", mode="entries"),
        ])

    # ================= 缓存文件 =================
    # Data.xml「WinINet网页缓存」(L3)
    add("wininet_cache", "WinINet 网页缓存",
        "各用户账户、服务与应用容器下 Windows 网络组件（IE、Edge 等）的"
        "网页缓存（默认目录）。",
        GROUP_CACHE, 3, [
            T(U + r"\AppData\Local\Microsoft\Windows\INetCache"),
            T(U + r"\AppData\Local\Microsoft\Windows\Temporary Internet Files"),
            T(r"%SystemRoot%\ServiceProfiles\*\AppData\Local\Microsoft"
              r"\Windows\INetCache"),
            T(r"%SystemRoot%\ServiceProfiles\*\AppData\Local\Microsoft"
              r"\Windows\Temporary Internet Files"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\INetCache"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\Temporary Internet Files"),
            T(r"%SystemRoot%\SysWOW64\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\INetCache"),
            T(r"%SystemRoot%\SysWOW64\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\Temporary Internet Files"),
            T(U + r"\AppData\Local\Packages\*\AC\INetCache"),
            T(U + r"\AppData\Local\Packages\*\AC\#!*\INetCache"),
            T(U + r"\AppData\Local\Packages\*\AC\MicrosoftEdge\Cache"),
            T(U + r"\AppData\Local\Packages\*\AC\#!*\MicrosoftEdge\Cache"),
        ], admin=True)

    # Data.xml「WinINet Cookies」(L2)
    add("wininet_cookies", "WinINet Cookies",
        "各用户账户、服务与应用容器下 Windows 网络组件的 Cookies"
        "（清理后需要重新登录部分网站）。",
        GROUP_CACHE, 2, [
            T(U + r"\AppData\Local\Microsoft\Windows\INetCookies"),
            T(U + r"\AppData\Roaming\Microsoft\Windows\Cookies"),
            T(r"%SystemRoot%\ServiceProfiles\*\AppData\Local\Microsoft"
              r"\Windows\INetCookies"),
            T(r"%SystemRoot%\ServiceProfiles\*\AppData\Roaming\Microsoft"
              r"\Windows\Cookies"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\INetCookies"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Roaming"
              r"\Microsoft\Windows\Cookies"),
            T(r"%SystemRoot%\SysWOW64\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\INetCookies"),
            T(r"%SystemRoot%\SysWOW64\config\systemprofile\AppData\Roaming"
              r"\Microsoft\Windows\Cookies"),
            T(U + r"\AppData\Local\Packages\*\AC\INetCookies"),
            T(U + r"\AppData\Local\Packages\*\AC\#!*\INetCookies"),
            T(U + r"\AppData\Local\Packages\*\AC\MicrosoftEdge\Cookies"),
            T(U + r"\AppData\Local\Packages\*\AC\#!*\MicrosoftEdge\Cookies"),
        ], admin=True)

    # Data.xml「缩略图缓存」(L2)
    # 旧写法 `Explorer\*` + `IconCache.db` 串成一条链，意思是
    # Explorer\<版本>\IconCache.db —— 但真实的图标/缩略图缓存是
    # Explorer\iconcache_*.db 与 thumbcache_*.db（平铺在该目录下），
    # 于是整条规则永远匹配不到、永远显示 0 B。这里按真实文件名列。
    add("thumbnail_cache", "缩略图缓存",
        "资源管理器的缩略图与图标缓存。个别文件被占用时会自动重启资源"
        "管理器释放（任务栏会短暂消失一下）。",
        GROUP_CACHE, 2, [
            T(r"%LocalAppData%\Microsoft\Windows\Explorer",
              "iconcache_*.db", "thumbcache_*.db", "IconCache.db",
              file_only=True, mode="entries"),
            T(r"%LocalAppData%", "IconCache.db",
              file_only=True, mode="entries"),
            T(U + r"\AppData\Local\Microsoft\Windows\Explorer",
              "iconcache_*.db", "thumbcache_*.db", "IconCache.db",
              file_only=True, mode="entries"),
            T(U + r"\AppData\Local", "IconCache.db",
              file_only=True, mode="entries"),
            T(r"%SystemRoot%\System32\config\systemprofile\AppData\Local"
              r"\Microsoft\Windows\Explorer",
              "iconcache_*.db", "thumbcache_*.db", "IconCache.db",
              file_only=True, mode="entries"),
        ], admin=True)

    # Data.xml「Terminal Server Client缓存」(L3)
    add("tsclient_cache", "远程桌面连接缓存",
        "远程桌面（Terminal Server Client）运行时产生的缓存文件。",
        GROUP_CACHE, 3, [
            T(U + r"\AppData\Local\Microsoft\Terminal Server Client"),
        ])

    # Data.xml「XDE缓存文件」(L2)
    add("xde_cache", "XDE 缓存文件",
        "Windows Phone 开发模拟器的虚拟机状态文件，不建议频繁清理。",
        GROUP_CACHE, 2, [
            T(r"%ProgramData%\Microsoft\XDE"),
            T(U + r"\AppData\Local\Microsoft\XDE"),
        ])

    # Data.xml「PDB缓存文件」(L2)
    add("pdb_cache", "PDB 调试符号缓存",
        "调试程序时创建的符号缓存，不建议频繁清理。",
        GROUP_CACHE, 2, [
            T(r"%LOCALAPPDATA%", "DBG", mode="entries"),
        ])

    # Data.xml「NET程序集缓存」（by 大胖子技术员）(L2)
    add("net_assembly", "NET 程序集缓存",
        ".NET 程序运行时产生的本机映像缓存，清理后首次启动相关程序稍慢。",
        GROUP_CACHE, 2, [
            T(r"%SystemRoot%\assembly\NativeImages_v*", "*", excl=("Temp",),
              mode="entries"),
            T(r"%SystemRoot%\assembly\temp"),
            T(r"%SystemRoot%\assembly\tmp"),
        ], admin=True)

    # Data.xml「Windows预读取文件」（by 辰g.）(L2)
    add("prefetch", "Windows 预读取文件",
        "用于加速下次程序启动，不建议频繁清理此条目。",
        GROUP_CACHE, 2, [
            T(r"%SystemRoot%\Prefetch"),
        ], admin=True)

    # Data.xml「NuGet包缓存」(L2)
    add("nuget_cache", "NuGet 包缓存",
        "Visual Studio 生成引用了 NuGet 包的 .NET 应用时产生的缓存。",
        GROUP_CACHE, 2, [
            T(r"%USERPROFILE%\.nuget"),
        ], warning="如果未在 Visual Studio 中开启“允许 NuGet 下载缺少的程序包”，"
                   "应用生成将会失败。")

    # Data.xml「Visual Studio智能跟踪」（by LP）(L1)
    add("vs_trace_debugging", "Visual Studio 智能跟踪",
        "Visual Studio 调试程序时留下的智能跟踪缓存（TraceDebugging）。",
        GROUP_CACHE, 1, [
            T(r"%ProgramData%\Microsoft Visual Studio\10.0\TraceDebugging"),
        ], admin=True)

    # Data.xml「Intel驱动安装源缓存」（by YukiSakura）(L0)
    add("intel_cache", "Intel 驱动安装源缓存",
        "Intel 驱动安装后留下的安装源缓存。",
        GROUP_CACHE, 0, [
            T(r"%ProgramData%\Intel\Package Cache"),
        ], admin=True, warning="此条目可能影响 Intel 驱动的卸载。")

    # Data.xml「英伟达驱动安装源缓存」（by YukiSakura）(L0)
    add("nvidia_installer", "英伟达驱动安装源缓存",
        "NVIDIA 驱动安装时解压的安装源（Installer2 / NvBackend packages）。",
        GROUP_CACHE, 0, [
            T(r"%ProgramFiles%\NVIDIA Corporation\Installer2"),
            T(U + r"\appdata\nvidia\nvbackend\packages"),
        ], admin=True, warning="此条目可能影响英伟达驱动的卸载。")

    # Data.xml「瑞昱声卡驱动安装源缓存」（by YukiSakura）(L0)
    add("realtek_cache", "瑞昱声卡驱动安装源缓存",
        "Realtek 声卡安装后留下的安装源缓存（保留 HDA / ASIO 运行组件）。",
        GROUP_CACHE, 0, [
            T(r"%ProgramFiles%\Realtek\Audio", "*", excl=("HDA", "ASIO"),
              mode="entries"),
        ], admin=True, warning="此条目可能影响瑞昱声卡驱动的卸载。")

    # Data.xml「Java安装源缓存」（by YukiSakura）(L0)
    add("java_cache", "Java 安装源缓存",
        "Java 安装后留下的旧版 JRE 与安装缓存。",
        GROUP_CACHE, 0, [
            T(U + r"\AppData\Roaming\Oracle\Java", "jre*.*.*_*", "installcache",
              "tmpinstall", mode="entries"),
        ], warning="此条目可能影响 Java 的卸载。")

    # Data.xml「Microsoft .NET安装缓存」（by 撕裂五维空间）(L0)
    add("net_install_cache", "Microsoft .NET 安装缓存",
        "安装 Microsoft .NET 补丁残留的安装缓存（Multi-Targeting Pack "
        "SetupCache）。",
        GROUP_CACHE, 0, [
            T(r"%ProgramFiles%\Microsoft.NET\Multi-Targeting Pack\*",
              "SetupCache", mode="entries"),
            T(r"%ProgramFilesX86%\Microsoft.NET\Multi-Targeting Pack\*",
              "SetupCache", mode="entries"),
        ], admin=True, warning="此条目可能影响 .NET 补丁的卸载。")

    # Data.xml「Microsoft SQL Server更新缓存」（by Honry、撕裂五维空间）(L0)
    add("sql_server_cache", "SQL Server 更新缓存",
        "安装 Microsoft SQL Server 补丁残留的安装缓存。",
        GROUP_CACHE, 0, [
            T(r"%ProgramFiles%\Microsoft SQL Server\*\Setup Bootstrap",
              "Update Cache", "SQLServer2008R2", mode="entries"),
            T(r"%ProgramFilesX86%\Microsoft SQL Server\*\Setup Bootstrap",
              "Update Cache", "SQLServer2008R2", mode="entries"),
            T(r"%ProgramFiles%\Microsoft SQL Server\*\Setup Bootstrap\Log"),
            T(r"%ProgramFilesX86%\Microsoft SQL Server\*\Setup Bootstrap\Log"),
        ], admin=True)

    # Data.xml「Adobe Acrobat安装源缓存」（by Honry）(L0)
    add("adobe_acrobat_cache", "Adobe Acrobat 安装源缓存",
        "安装 Adobe Acrobat 后留下的安装缓存。",
        GROUP_CACHE, 0, [
            T(r"%ProgramFilesX86%\Adobe\Acrobat DC\Setup Files"),
        ], admin=True, warning="删除此条目可能导致 Adobe Acrobat 无法正常卸载！")

    # Yuhub 保留项（Data.xml 没有但安全实用，全部可自动重建）
    add("gpu_nvidia_shader", "NVIDIA 着色器缓存",
        "NVIDIA 显卡的 DX/GL/Compute 着色器缓存，删除后游戏首次加载会"
        "重新编译（自动重建）。",
        GROUP_GPU, 3, [
            T(r"%LocalAppData%\NVIDIA\DXCache"),
            T(r"%LocalAppData%\NVIDIA\GLCache"),
            T(r"%LocalAppData%\NVIDIA\ComputeCache"),
            T(r"%LocalAppData%\NVIDIA\DXC"),          # LightC deep_junk is_shader_cache
            T(r"%LocalAppData%\NVIDIA Corporation\NV_Cache"),
            T(r"%ProgramData%\NVIDIA Corporation\NV_Cache"),  # LightC deep_junk SystemCache
        ])
    add("gpu_amd_shader", "AMD 着色器缓存",
        "AMD 显卡的 DX/GL/Vulkan 着色器缓存（自动重建）。",
        GROUP_GPU, 3, [
            T(r"%LocalAppData%\AMD\DxCache"),
            T(r"%LocalAppData%\AMD\DxcCache"),
            T(r"%LocalAppData%\AMD\GLCache"),
            T(r"%LocalAppData%\AMD\VkCache"),
        ])
    add("gpu_intel_shader", "Intel 着色器缓存",
        "Intel 核显的着色器缓存（自动重建）。",
        GROUP_GPU, 3, [
            T(r"%LocalAppData%\Intel\ShaderCache"),
            T(r"%LocalAppData%\D3DSCache"),
            T(r"%SystemRoot%\System32\d3d_cache"),    # LightC deep_junk is_shader_cache
        ])

    # ================= 系统相关 =================
    # Data.xml「Windows报告」(L3)
    add("wer_reports", "Windows 报告",
        "程序遇到问题时系统留下的稳定性报告（WER），建议定期清理。",
        GROUP_SYSTEM, 3, [
            T(U + r"\AppData\Local\Microsoft\Windows\WER"),
            T(r"%ProgramData%\Microsoft\Windows\WER"),
            T(r"%SystemRoot%\LiveKernelReports"),
        ], admin=True)

    # Data.xml「Windows事件」(L3)：wevtutil 清事件日志 + winevt\Logs 内容
    add("win_events", "Windows 事件",
        "Windows 在运行过程中产生的事件日志（evtx），清理后历史记录丢失。",
        GROUP_SYSTEM, 3, [
            T(r"%SystemRoot%\System32\winevt\Logs"),
        ], admin=True, special="win_events")

    # Data.xml「Windows下载缓存」(L2)
    add("wu_download", "Windows 下载缓存",
        "Windows 下载更新与商店应用时产生的临时安装包，可安全删除。",
        GROUP_SYSTEM, 2, [
            T(r"%SystemRoot%\SoftwareDistribution\Download"),
        ], admin=True, special="wu_download")

    # Data.xml「Windows更新安装记录」(L2)
    add("wu_records", "Windows 更新安装记录",
        "使用 Windows Update 安装更新后保存的记录（DataStore，需先停"
        "更新服务再清）。",
        GROUP_SYSTEM, 2, [
            T(r"%SystemRoot%\SoftwareDistribution\DataStore"),
        ], admin=True, special="wu_records",
        warning="删除后更新历史记录将被清空。")

    # Data.xml「传递优化缓存」(L2)
    add("do_cache", "传递优化缓存",
        "Win10 起使用传递优化（Delivery Optimization）服务下载更新与 UWP "
        "应用产生的缓存。",
        GROUP_SYSTEM, 2, [
            T(r"%SystemRoot%\SoftwareDistribution\DeliveryOptimization"),
            T(r"%SystemRoot%\DeliveryOptimization"),
            T(r"%SystemRoot%\ServiceProfiles\NetworkService\AppData\Local"
              r"\Microsoft\Windows\DeliveryOptimization"),
        ], admin=True, special="do_cache")

    # Data.xml「零售演示离线内容」(L2)
    add("retail_demo", "零售演示离线内容",
        "为 Windows 10 零售演示模式所缓存的离线内容。",
        GROUP_SYSTEM, 2, [
            T(r"%ProgramData%\Microsoft\Windows\RetailDemo"),
        ], admin=True)

    # Data.xml「被取代的WinSxS组件」(L2)：走系统 DISM 组件清理
    add("dism_component", "被取代的 WinSxS 组件",
        "调用系统 DISM 清理被取代的组件、缩小组件存储体积（过程较慢，"
        "期间请勿关机）。",
        GROUP_SYSTEM, 2, [], admin=True, special="dism_component",
        slow=True,
        warning="清理后将无法卸载已安装的更新。")

    # Data.xml「系统还原点」(L2)：删全部还原点再建一个新还原点
    add("sr_points", "系统还原点",
        "先删除全部还原点，再创建一个新的还原点（当系统还原已启用时）。",
        GROUP_SYSTEM, 2, [], admin=True, special="sr_points",
        warning="清理后将无法使用之前创建的还原点。")

    # Data.xml「Installer基线缓存」(L0)。官方 Applicable：仅当
    # `%SystemDrive%\Program Files\Common Files\Apple` 不存在时才生效
    # （装了 Apple 组件的机器上删 $PatchCache$ 会影响其卸载/修复）。
    _apple_common = os.path.join(os.environ.get("SystemDrive", "C:") + "\\",
                                 "Program Files", "Common Files", "Apple")
    if not os.path.isdir(_apple_common):
        add("installer_patchcache", "Installer 基线缓存",
            "使用 Installer 技术的安装程序产生的补丁缓存（$PatchCache$）。",
            GROUP_SYSTEM, 0, [
                T(r"%SystemRoot%\Installer\$PatchCache$"),
            ], admin=True,
            warning="可能导致卸载 Office、VM 等应用程序需要安装包。")

    # ================= 过期文件 =================
    # Data.xml「以前的Windows系统」(L2)
    add("windows_old", "以前的 Windows 系统",
        "系统升级或还原后留下的旧系统备份（Windows.old）。",
        GROUP_EXPIRED, 2, [
            T(r"%SystemDrive%", "Windows.old*", mode="entries"),
        ], admin=True, warning="删除后你将无法回滚到以前安装的系统。")

    # Data.xml「Chrome浏览器老版本备份」（by Honry）(L2)
    add("chrome_old", "Chrome 老版本备份",
        "Chrome 升级到新版本后留下的旧版本目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_CURRENT_USER\Software\Microsoft\Windows"
              r"\CurrentVersion\App Paths\chrome.exe,Path)",
              "*.*.*.*",
              excl=("?GetFileVersion(%Root%Chrome.exe)",), mode="entries"),
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\Software\Microsoft\Windows"
              r"\CurrentVersion\App Paths\chrome.exe,Path)",
              "*.*.*.*",
              excl=("?GetFileVersion(%Root%Chrome.exe)",), mode="entries"),
        ])

    # Data.xml「360浏览器老版本备份」(L2)
    add("se360_old", "360 浏览器老版本备份",
        "360 浏览器升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"%APPDATA%\360se6\Application", "*.*.*.*",
              excl=("?GetFileVersion(%Root%360se.exe)",), mode="entries"),
        ])

    # Data.xml「Opera浏览器老版本备份」（by MS-PC2）(L2)
    add("opera_old", "Opera 老版本备份",
        "Opera 升级到新版本后留下的旧版本目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_CURRENT_USER\Software\Microsoft\Windows"
              r"\CurrentVersion\App Paths\opera.exe,Path)",
              "*.*.*.*",
              excl=("?GetFileVersion(%Root%Launcher.exe)",), mode="entries"),
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\Software\Microsoft\Windows"
              r"\CurrentVersion\App Paths\opera.exe,Path)",
              "*.*.*.*",
              excl=("?GetFileVersion(%Root%Launcher.exe)",), mode="entries"),
        ])

    # Data.xml「阿里旺旺老版本备份」(L2)
    add("wangwang_old", "阿里旺旺老版本备份",
        "阿里旺旺升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\SOFTWARE\Alibaba\WWLights"
              r"\EE76A38A6C9E01F42C551FE3BE585C3B,Path,True)",
              "*.*.*.*",
              excl=("?GetIniData(%Root%Aliim.ini,Common,Version)",),
              mode="entries"),
        ])

    # Data.xml「阿里亲淘老版本备份」(L2)
    add("qintao_old", "阿里亲淘老版本备份",
        "阿里亲淘升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\SOFTWARE\Alibaba\WWLights"
              r"\810588CDA60249EB05C110B0DED77CD8,Path,True)",
              "*.*.*.*",
              excl=("?GetIniData(%Root%AliQinTao.ini,Common,Version)",),
              mode="entries"),
        ])

    # Data.xml「PPLive老版本备份」（by 何超）(L2)
    add("pplive_old", "PPLive 老版本备份",
        "PPLive 升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows"
              r"\CurrentVersion\App Paths\PPLive.exe,Path)",
              "*.*.*.*",
              excl=("?GetIniData(%Root%version.dat,version,current)",),
              mode="entries"),
        ])

    # Data.xml「酷狗音乐老版本备份」（by 何超）(L2)
    add("kugou_old", "酷狗音乐老版本备份",
        "酷狗音乐升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_CURRENT_USER\Software\kugou,AppPath)",
              "*.*.*.*",
              excl=(r"?GetRegSz(HKEY_CURRENT_USER\Software\KuGou8,AppVersion)",),
              mode="entries"),
        ])

    # Data.xml「2345拼音输入法老版本备份」（by 何超）(L2)
    add("pinyin2345_old", "2345 拼音输入法老版本备份",
        "2345 拼音输入法升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T(r"?GetRegSz(HKEY_LOCAL_MACHINE\SOFTWARE\2345Pinyin,Path,True)",
              "*.*.*.*",
              excl=(r"?GetRegSz(HKEY_LOCAL_MACHINE\SOFTWARE\2345Pinyin"
                    r",Version,True)",),
              mode="entries"),
        ])

    # Data.xml「WPS老版本备份」（by Rambin）(L2)
    add("wps_old", "WPS 老版本备份",
        "WPS 升级后留下的旧版本备份目录（当前版本自动排除）。",
        GROUP_EXPIRED, 2, [
            T("?GetRegSz(HKEY_CURRENT_USER\\SOFTWARE\\kingsoft\\office\\6.0"
              "\\Common,InstallRoot)\\..\\",
              "*.*.*.*",
              excl=(r"?GetRegSz(HKEY_CURRENT_USER\SOFTWARE\kingsoft\office"
                    r"\6.0\Common,Version)",),
              mode="entries"),
        ])

    # ================= 应用程序 =================
    # Data.xml「Package Cache目录」(L2, 官方 ProcName=NCPackageCacheFolderCleanup)
    add("package_cache", "Package Cache 目录",
        "以 WIX 为基础的安装程序（如 Visual Studio）的安装源缓存。",
        GROUP_APP, 2, [
            T(r"%ProgramData%\Package Cache"),
        ], admin=True,
        warning="清理后基于 WIX 的安装程序可以正常卸载，但升级、修复、"
                "增添组件需要联网或者备好安装镜像。")

    # Data.xml「新版Visual Studio安装源缓存」(L2, 官方 ProcName=NCVSPackageCacheCleanup)
    add("vs_package_cache", "新版 Visual Studio 安装源缓存",
        "Visual Studio 2017 及以后版本的安装源缓存。",
        GROUP_APP, 2, [
            T(r"%ProgramData%\Microsoft\VisualStudio\Packages"),
        ], admin=True,
        warning="清理后升级、修复、增添组件或卸载 Visual Studio 2017 "
                "及之后的版本需要联网。")

    # Data.xml「Windows Defender保护历史记录」(L2)
    add("defender_history", "Defender 保护历史",
        "Windows Defender 的扫描与查杀历史记录（日志过多会导致保护历史"
        "页面闪退）。",
        GROUP_APP, 2, [
            T(r"%ProgramData%\Microsoft\Windows Defender\Scans\History"),
        ], admin=True, warning="清理后无法还原被隔离文件。")

    # Data.xml「WebPI缓存」(L2)
    add("webpi_cache", "WebPI 缓存",
        "Web 平台安装程序（Web Platform Installer）的缓存。",
        GROUP_APP, 2, [
            T(U + r"\AppData\Local\Microsoft\Web Platform Installer"),
        ])

    # Data.xml「Office安装源」(L0)：各盘根 MSOCache
    add("msocache", "Office 安装源",
        "安装 Office 后产生的安装源（MSOCache），删除后能正常安装 Office "
        "更新。",
        GROUP_APP, 0, [
            T("*", "MSOCache", mode="entries"),
        ], admin=True,
        warning="清理后将无法卸载，只能升级安装或强行删除。")

    # Data.xml「Office 365/2016安装源」(L0)
    add("click2run", "Office 365/2016 安装源",
        "点播（Click-to-Run）版 Office 的安装源缓存（保留 MachineData / "
        "UserData 配置）。",
        GROUP_APP, 0, [
            T(r"%ProgramData%\Microsoft\ClickToRun",
              excl=("MachineData", "UserData")),
        ], admin=True, warning="清理可能导致无法正常卸载 Office。")

    # Data.xml「苹果iTunes备份」(L0)
    add("itunes_backup", "苹果 iTunes 备份",
        "苹果设备的备份文件（通讯录、照片、视频等）。",
        GROUP_APP, 0, [
            T(U + r"\AppData\Roaming\Apple Computer\MobileSync\Backup"),
        ], warning="如果你近期需要用电脑恢复苹果设备，请勿勾选此项目！")

    # ================= 备份文件 =================
    # Data.xml「Boot备份信息」(L3)
    add("boot_backup", "Boot 备份信息",
        "修改启动信息后系统创建的备份（Windows\\pss），确认不需要还原"
        "即可删除。",
        GROUP_BACKUP, 3, [
            T(r"%SystemRoot%", "pss", mode="entries"),
        ], admin=True)

    # Data.xml「硬链接备份」(L2)
    add("hardlink_backup", "硬链接备份",
        "硬链接合并功能留下的备份文件（$HardLinkBackup）。",
        GROUP_BACKUP, 2, [
            T(r"%SystemDrive%", "$HardLinkBackup", mode="entries"),
        ], admin=True, warning="删除后硬链接合并操作将无法回滚！")

    # Data.xml「最后一次正确配置」（by Stanlazy）(L2)
    add("lastgood", "最后一次正确配置",
        "最近能正常启动计算机的配置备份（Windows\\lastgood）。",
        GROUP_BACKUP, 2, [
            T(r"%SystemRoot%", "lastgood", "lastgood.tmp", mode="entries"),
        ], admin=True)

    # Data.xml「会声会影素材存档」(L2)
    add("corel_proxy", "会声会影素材存档",
        "会声会影使用过程中产生的素材代理存档。",
        GROUP_BACKUP, 2, [
            T(r"%Documents%\Corel VideoStudio Pro\*\SmartProxy"),
        ], warning="请确保所有编辑的视频已经保存！")

    # ================= 现代应用缓存（补充规则，非 Data.xml 来源）=================
    # 官方的 Data.xml 停在 2023 年，且没有覆盖现代浏览器的 per-profile 缓存
    # 和 Electron / 包管理器的缓存目录；这两条按 Windows 目录惯例单独补充，
    # 与既有 67 条零重叠（selftest 有跨规则匹配交集检查）。
    add("browser_cache", "浏览器缓存",
        "Chrome / Edge / Firefox / Brave / Opera 及常见 Chromium 浏览器"
        "个人配置下的网页、脚本与 GPU 缓存（不含 Cookie、登录状态与本地存储）。",
        GROUP_CACHE, 2, _browser_cache_targets())

    add("app_cache", "应用缓存目录",
        "浏览器以外的软件在用户目录下名为 Cache / Code Cache / GPUCache / "
        "Service Worker 等的可重建缓存（含 pip / uv / npm / pnpm / Electron / "
        "视频与游戏客户端缓存）。",
        GROUP_CACHE, 2, [], special="app_cache")

    # LightC categories.rs / deep_junk.rs 中我们原有 Dism++ 规则没覆盖的系统缓存项
    add("modern_system_cache", "系统缓存与字体/剪贴板缓存",
        "Windows 缓存、WebCache、字体缓存、剪贴板历史缓存与下载的安装程序"
        "残留（删除后由系统/程序自动重建）。",
        GROUP_CACHE, 2, [
            T(r"%LocalAppData%\Microsoft\Windows\Caches"),
            T(r"%LocalAppData%\Microsoft\Windows\WebCache"),
            T(r"%LocalAppData%\Microsoft\Windows\Clipboard"),
            T(r"%SystemRoot%\ServiceProfiles\LocalService"
              r"\AppData\Local\FontCache"),
            T(r"%LocalAppData%\Downloaded Installations"),
        ])

    return rules


# 需要在删除时特殊处理（走系统 API 而非直接删目录）的条目
_SPECIALS = {"recycle", "dism_component", "wu_records", "wu_download",
             "do_cache", "win_events", "sr_points", "app_cache"}

# 这些规则的文件可能被 explorer.exe 持有：只有确实删不掉时才重启
# 资源管理器重试（与 Dism++ 缩略图条目的 ExplorerNotify 行为一致但更保守）
_NEEDS_EXPLORER_RESTART = {"thumbnail_cache"}


def may_restart_explorer(rule) -> bool:
    """该规则是否**可能**触发资源管理器重启（供 UI 提前提示用户）。"""
    key = getattr(rule, "key", rule)
    return key in _NEEDS_EXPLORER_RESTART


# ---------------------------------------------------------------------------
# 资源管理器重启（逻辑与旧版一致，踩坑记录见 git 历史）
# ---------------------------------------------------------------------------
def _explorer_running() -> bool:
    if not IS_WIN:
        return False
    try:
        TH32CS_SNAPPROCESS = 0x00000002
        INVALID = ctypes.c_void_p(-1).value
        k32 = ctypes.windll.kernel32

        class PROCESSENTRY32(ctypes.Structure):
            _fields_ = [
                ("dwSize", ctypes.c_ulong),
                ("cntUsage", ctypes.c_ulong),
                ("th32ProcessID", ctypes.c_ulong),
                ("th32DefaultHeapID", ctypes.c_void_p),
                ("th32ModuleID", ctypes.c_ulong),
                ("cntThreads", ctypes.c_ulong),
                ("th32ParentProcessID", ctypes.c_ulong),
                ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", ctypes.c_ulong),
                ("szExeFile", ctypes.c_char * 260),
            ]

        snap = k32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if not snap or snap == INVALID:
            return False
        try:
            entry = PROCESSENTRY32()
            entry.dwSize = ctypes.sizeof(PROCESSENTRY32)
            if not k32.Process32First(snap, ctypes.byref(entry)):
                return False
            while True:
                if entry.szExeFile.decode("ascii", "ignore").lower() == "explorer.exe":
                    return True
                if not k32.Process32Next(snap, ctypes.byref(entry)):
                    break
        finally:
            k32.CloseHandle(snap)
    except Exception:
        pass
    return False


def _wait_for(predicate, timeout, interval=0.15) -> bool:
    deadline = time.monotonic() + max(0.0, timeout)
    while True:
        if predicate():
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(interval)


_restart_in_progress = False
_atexit_registered = False


def _emergency_restore_explorer():
    if not IS_WIN:
        return
    global _restart_in_progress
    if not _restart_in_progress:
        return
    _restart_in_progress = False
    if _explorer_running():
        return
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW)
        subprocess.Popen(["explorer.exe"], creationflags=flags)
    except Exception:
        pass


def _ensure_atexit_hook():
    global _atexit_registered
    if _atexit_registered:
        return
    _atexit_registered = True
    try:
        import atexit
        atexit.register(_emergency_restore_explorer)
    except Exception:
        pass


def restart_explorer(wait=3.0, restore_timeout=8.0) -> bool:
    """重启资源管理器以释放缩略图/图标缓存的文件占用。

    关键点：taskkill 返回 ≠ 进程已退出，必须等它真正消失；等系统自动
    重启（AutoRestartShell）失败才手动拉起；返回前复核，并注册退出钩子
    兜底，保证返回时（或进程意外终止时）explorer 一定在运行。
    """
    if not IS_WIN:
        return False
    global _restart_in_progress
    flags = getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW)
    _ensure_atexit_hook()

    _restart_in_progress = True
    try:
        try:
            subprocess.run(
                ["taskkill", "/f", "/im", "explorer.exe"],
                capture_output=True, timeout=15, creationflags=flags,
                stdin=subprocess.DEVNULL,
            )
        except Exception:
            pass

        _wait_for(lambda: not _explorer_running(), timeout=5.0)

        if not _wait_for(_explorer_running, timeout=max(1.0, wait)):
            try:
                subprocess.Popen(["explorer.exe"], creationflags=flags)
            except Exception:
                pass
            _wait_for(_explorer_running, timeout=restore_timeout)

        alive = _explorer_running()
        if not alive:
            try:
                subprocess.Popen(["explorer.exe"], creationflags=flags)
            except Exception:
                pass
            alive = _wait_for(_explorer_running, timeout=5.0)
        return alive
    finally:
        _restart_in_progress = False


# ---------------------------------------------------------------------------
# 目标展开与扫描
# ---------------------------------------------------------------------------
def rule_targets(rule: CleanRule) -> list[str]:
    """实时展开某条规则在本机上的实际根路径列表（供 UI/调试）。"""
    out = []
    for tgt in rule.targets:
        out.extend(_expand_root(tgt.root))
    return out


def _resolve_entries(tgt: Target) -> list[str]:
    """entries 模式：展开 root 并按 query 匹配出全部待删条目。

    动态排除项（?GetFileVersion / ?GetIniData 等）求值失败（返回空）时，
    **整根跳过**——这说明我们无法识别"当前版本"，此时宁可全不删，
    也不能把不该删的当老版本删掉。
    """
    out = []
    for root_dir in _expand_root(tgt.root):
        dyn = []
        skip_root = False
        for ex in tgt.excluded:
            if not ex.startswith("?"):
                continue
            v = _eval_expr(ex, root_ctx=root_dir + "\\")
            if not v:
                skip_root = True
                break
            dyn.append(v)
        if skip_root:
            continue
        out.extend(p for p in _iter_matches(root_dir, tgt, dyn)
                   if not _is_self_meipass(p)
                   and not _is_persistent_app_profile_path(p))
    return out


def _contents_plan(tgt: Target, cancel=None, notes=None) -> list:
    """contents 模式**实际会被删除**的条目清单：[(root_dir, [child, ...])]。

    扫描与清理都走这一个函数，保证"扫得出来 = 清得掉"，同时把
    excluded（以前 contents 分支完全忽略，ClickToRun 会连 MachineData /
    UserData 一起清掉）和安全护栏都落在同一个地方。
    """
    plan = []
    for root_dir in _expand_root(tgt.root):
        if cancel and cancel():
            break
        if _root_blocked(root_dir):
            if notes is not None:
                notes.append("已跳过关键目录（安全护栏）：" + root_dir)
            continue
        if _is_persistent_app_profile_path(root_dir):
            if notes is not None:
                notes.append("已跳过持久化应用数据（WebView/MSIX）：" + root_dir)
            continue
        dyn = []
        skip_root = False
        for ex in tgt.excluded:
            if not str(ex).startswith("?"):
                continue
            v = _eval_expr(ex, root_ctx=root_dir + "\\")
            if not v:
                skip_root = True
                break
            dyn.append(v)
        if skip_root:
            if notes is not None:
                notes.append("无法确定当前版本，已整根跳过：" + root_dir)
            continue
        try:
            names = os.listdir(_long_path(root_dir))
        except OSError as exc:
            if notes is not None:
                notes.append("无法列出 %s（%s）" % (root_dir, exc))
            continue
        # 当前进程的 _MEIPASS 是 `%Temp%` 下的一级子目录，contents 模式会
        # 把它连同一堆内置资源一起删掉。子项级排除，不动 root 护栏。
        children = [os.path.join(root_dir, n) for n in names
                    if not _excluded_match(n, tgt.excluded, dyn)
                    and not _is_self_meipass(os.path.join(root_dir, n))
                    and not _is_persistent_app_profile_path(
                        os.path.join(root_dir, n))]
        plan.append((root_dir, children))
    return plan


def _scan_target(tgt: Target, cancel=None, seen: set | None = None,
                 deadline: float | None = None, note=None
                 ) -> tuple[int, int, bool]:
    """统计一个 Target 的体积。返回 (字节, 条目数, 是否被预算截断)。

    seen：跨 target 的已统计路径集合。规则之间/之内的 root 会重叠
    （%Temp% 与 Users\\*\\AppData\\Local\\Temp 在"当前用户"身上是同一个目录），
    不去重就会把同一份文件算两遍 —— 扫描值虚高、清理后对不上。
    note：逐条目回调（给界面显示"正在扫描 XXX"，避免长目录看起来像卡死）。
    """
    total = 0
    n = 0
    truncated = False

    def _tick(text):
        if note is not None:
            try:
                note(text)
            except Exception:
                pass

    def _expired():
        return bool(deadline) and time.monotonic() > deadline

    if tgt.mode == "contents":
        for root, children in _contents_plan(tgt, cancel=cancel):
            if cancel and cancel():
                break
            if seen is not None:
                k = os.path.normcase(os.path.abspath(root))
                if k in seen:
                    continue
                seen.add(k)
            _tick(root)
            for child in children:
                if cancel and cancel():
                    break
                if _expired():
                    truncated = True
                    break
                total += measure(child, cancel=cancel, deadline=deadline)
                n += 1
            if truncated:
                break
        return total, n, truncated
    # entries
    for p in _resolve_entries(tgt):
        if cancel and cancel():
            break
        if seen is not None:
            k = os.path.normcase(os.path.abspath(p))
            if k in seen:
                continue
            seen.add(k)
        if _expired():
            truncated = True
            break
        _tick(p)
        total += measure(p, cancel=cancel, deadline=deadline)
        n += 1
    return total, n, truncated


#: 单条规则的扫描预算（秒）。超过就返回已统计的部分并标记 partial。
#: 这是一根"防挂死"的保险丝：正常条目（几十万文件）也只要几秒到几十秒，
#: 真跑满说明碰到了畸形目录/极慢磁盘 —— 那种情况宁可显示"≥ N GB"，
#: 也不能让整轮扫描永远停在那里（用户看到的就是"卡死"）。
SCAN_BUDGET_FAST = 90.0


def _scan_app_cache(rule: CleanRule, cancel=None, note=None,
                    budget: float | None = SCAN_BUDGET_FAST) -> int:
    """扫描「应用缓存目录」：遍历 AppData 找出白名单缓存目录并统计体积。"""
    deadline = (time.monotonic() + budget) if budget is not None else None
    dirs = _app_cache_discover(cancel=cancel)
    total = 0
    truncated = False
    for d in dirs:
        if cancel and cancel():
            break
        if deadline and time.monotonic() > deadline:
            truncated = True
            break
        if note is not None:
            try:
                note(d)
            except Exception:
                pass
        total += measure(d, cancel=cancel, deadline=deadline)
    rule.size = total
    rule.file_count = len(dirs)
    rule.available = bool(dirs)
    rule.partial = truncated
    rule.scanned = True
    return total


def scan_rule(rule: CleanRule, cancel: Callable[[], bool] | None = None,
              note: Callable[[str], None] | None = None,
              budget: float | None = SCAN_BUDGET_FAST) -> int:
    """统计某条规则的体积。返回字节数。只读，不做任何删除。

    note：逐条目回调（界面用来显示"正在扫描 XXX"，长目录不再像卡死）。
    budget：整条规则的时间预算；None = 不限（特殊条目自己带超时）。
    """
    if cancel and cancel():
        return 0
    if rule.special == "recycle":
        total, entries = _recycle_bin_size_count()
        rule.size = total
        rule.available = total > 0
        rule.file_count = entries
        rule.partial = False
        rule.scanned = True
        return total
    if rule.special == "app_cache":
        return _scan_app_cache(rule, cancel=cancel, note=note, budget=budget)
    if rule.special == "dism_component":
        total = _dism_component_scan(cancel=cancel)
        rule.size = total
        rule.available = total > 0
        rule.partial = False
        rule.scanned = True
        return total
    if rule.special == "sr_points":
        total = _sr_points_scan()
        rule.size = total
        rule.available = total > 0
        rule.partial = False
        rule.scanned = True
        return total
    deadline = (time.monotonic() + budget) if budget is not None else None
    total = 0
    count = 0
    truncated = False
    seen: set = set()
    for tgt in rule.targets:
        if cancel and cancel():
            break
        t, n, to = _scan_target(tgt, cancel=cancel, seen=seen,
                                deadline=deadline, note=note)
        total += t
        count += n
        truncated = truncated or to
        if truncated:
            break
    rule.size = total
    rule.file_count = count
    rule.available = total > 0 or count > 0
    rule.partial = truncated
    rule.scanned = True
    return total


# ---------------------------------------------------------------------------
# 删除
# ---------------------------------------------------------------------------
@dataclass
class CleanResult:
    key: str
    name: str
    freed: int = 0            # 结论口径：本次实际释放的体积
    estimated: int = 0        # 清理前的扫描体积
    removed_bytes: int = 0    # 真实被删除对象的体积合计
    removed_count: int = 0    # 真实被删除的对象个数
    skipped: int = 0
    failed: int = 0
    disk_delta: int = 0       # 磁盘可用空间读数变化（仅诊断参考）
    verified: bool = True     # False = 数字来自估算（如 DISM 清理），非逐项计数
    messages: list = field(default_factory=list)


# 删除结果分类。比"成功/失败"细一档 —— 被进程占用 ≠ 权限不足，
# 混在一起报就会变成用户看到的"47 项被占用或者权限不足"（其中大半是
# 浏览器/输入法/杀软正开着的临时文件，关掉程序自己就没了）。
RM_OK = 0
RM_IN_USE = 1     # WinError 32/33：被占用，可重试
RM_DENIED = 2     # WinError 5：真没权限，需要夺权
RM_FAILED = 3     # 其它（145 非空、路径异常…）


def _classify_rm(exc: OSError) -> int:
    code = getattr(exc, "winerror", None) or getattr(exc, "errno", 0) or 0
    if code in (32, 33):
        return RM_IN_USE
    if code in (5, 13):
        return RM_DENIED
    return RM_FAILED


def _clear_attrs(lp: str):
    """摘掉只读 / 隐藏 / 系统属性。

    os.chmod 只改得动只读位，对带 FILE_ATTRIBUTE_SYSTEM 的老系统文件
    （$Windows.~BT、Windows.old 里的标记文件）无效；直接
    SetFileAttributesW 置 NORMAL 才删得掉。
    """
    if not IS_WIN:
        try:
            os.chmod(lp, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        return
    try:
        ctypes.windll.kernel32.SetFileAttributesW(ctypes.c_wchar_p(lp), 0x80)
    except Exception:
        pass


def _take_ownership(path: str) -> bool:
    """夺回所有权并重置 ACL（takeown + icacls）。

    只在普通删除失败后调用：Windows.old、CBS 临时目录、某些程序目录的
    ACL 会把 Administrators 都挡在外面，光靠管理员令牌删不掉。
    """
    if not IS_WIN or not is_admin():
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW)
    lp = _long_path(path)
    try:
        subprocess.run(["takeown", "/F", lp, "/R", "/D", "Y"],
                       capture_output=True, timeout=240, creationflags=flags,
                       stdin=subprocess.DEVNULL)
        subprocess.run(["icacls", lp, "/reset", "/T", "/C", "/Q"],
                       capture_output=True, timeout=240, creationflags=flags,
                       stdin=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def _remove_node(lp: str) -> int:
    """删除一个文件/目录（lp 已是长路径形式），返回 RM_* 分类。

    这里**自己递归**而不用 shutil.rmtree。原因：rmtree 碰到一个被占用的
    子文件时父目录必然留下，而我们拿不到"到底是被占用还是没权限"——
    那正是界面上"47 项被占用或权限不足"里假警报的来源。自己走可以：
      ① 能删的先删干净，不因为一个锁住的文件就整棵放弃；
      ② 被占用的子项只让**它自己**失败，父目录按"被占用"上报；
      ③ 只有真拿到 WinError 5 才归入"权限不足"。
    每个节点只用**一次 lstat** 判类型（不加 \\\\?\\ 前缀时也要走这一趟），
    几十万文件的 Windows.old 才不至于被多条 syscall 拖慢。
    """
    try:
        st = os.lstat(lp)
    except OSError as exc:
        code = getattr(exc, "winerror", 0) or getattr(exc, "errno", 0)
        return RM_OK if code in (2, 3) else _classify_rm(exc)
    except Exception:
        return RM_FAILED

    is_link = stat.S_ISLNK(st.st_mode) or bool(
        getattr(st, "st_file_attributes", 0) & _FILE_ATTRIBUTE_REPARSE_POINT)
    if is_link:
        # 符号链接 / 目录联接：只删链接本身，绝不跟进去删目标
        try:
            os.unlink(lp)
            return RM_OK
        except OSError as exc:
            first = _classify_rm(exc)
        try:
            os.rmdir(lp)
            return RM_OK
        except OSError:
            return first

    if stat.S_ISDIR(st.st_mode):
        try:
            with os.scandir(lp) as it:
                names = [e.name for e in it]
        except OSError as exc:
            return _classify_rm(exc)
        worst = RM_OK
        for name in names:
            k = _remove_node(os.path.join(lp, name))
            # 优先级：没权限 > 其它失败 > 被占用（最"正常"的一种）
            if k == RM_DENIED:
                worst = RM_DENIED
            elif k == RM_FAILED and worst != RM_DENIED:
                worst = RM_FAILED
            elif k == RM_IN_USE and worst == RM_OK:
                worst = RM_IN_USE
        try:
            os.rmdir(lp)
            return RM_OK
        except OSError as exc:
            kind = _classify_rm(exc)
            if not os.path.lexists(lp):
                return RM_OK
            if kind == RM_FAILED and worst != RM_OK:
                return worst          # 非空只是因为里面有删不掉的
            return kind

    # 其余按文件处理
    try:
        os.remove(lp)
        return RM_OK
    except OSError as exc:
        kind = _classify_rm(exc)
    if not os.path.lexists(lp):
        return RM_OK
    if kind == RM_DENIED:
        _clear_attrs(lp)
        try:
            os.remove(lp)
            return RM_OK
        except OSError as exc:
            return _classify_rm(exc)
    return kind


def _rm_path_kind(path: str, retry=True) -> int:
    """彻底删除并返回分类。带"占用重试"与"夺权重试"。"""
    lp = _long_path(path)
    kind = _remove_node(lp)
    if kind == RM_OK or not os.path.lexists(lp):
        return RM_OK
    if kind == RM_IN_USE and retry:
        # 杀软扫描 / 索引器常造成瞬时占用，隔一下再试一次往往就过了
        time.sleep(0.12)
        kind = _remove_node(lp)
        if kind == RM_OK or not os.path.lexists(lp):
            return RM_OK
    if kind == RM_DENIED and retry:
        _clear_attrs(lp)
        kind = _remove_node(lp)
        if kind == RM_OK or not os.path.lexists(lp):
            return RM_OK
        if is_admin() and _take_ownership(lp):
            kind = _remove_node(lp)
            if not os.path.lexists(lp):
                return RM_OK
    return kind


def _rm_path(path: str, retry_acl=True) -> bool:
    return _rm_path_kind(path, retry=retry_acl) == RM_OK


def _rm_entry(path: str) -> tuple[int, int]:
    """删除一个条目，返回 (RM_* 分类, **实际释放**的字节数)。

    体积在**删除前**测量（删完就问不出大小了）；如果只删掉一部分
    （目录里有个文件被占用），再测一次残留、用差值作为真实释放量 ——
    这样「已清理 N MB」既不虚高，也不会把已经删掉的那部分丢掉。
    """
    try:
        lp = _long_path(path)
        if _is_reparse(lp):
            before = 0                   # 链接本身不占多少，也不统计目标
        elif os.path.isdir(lp):
            before = measure(lp)
        elif os.path.isfile(lp):
            before = os.path.getsize(lp)
        else:
            before = 0
    except OSError:
        before = 0
    kind = _rm_path_kind(path)
    if kind == RM_OK:
        return RM_OK, before
    try:
        after = measure(_long_path(path))
    except OSError:
        after = 0
    return kind, max(0, before - after)


def _empty_dir_stats(path: str, cancel=None, exclude=(), children=None
                     ) -> tuple[int, int, int, int]:
    """清空目录内容（保留目录本身），返回 (成功, 跳过, 失败, 被删字节)。

    exclude：本次不清的子项名（contents 模式必须遵守，否则 ClickToRun
    会连 MachineData / UserData 一起删）；children：已算好的子项清单
    （传给扫描与清理同一个 plan，避免两次 listdir 结果不一致）。
    """
    ok = skipped = fail = 0
    total = 0
    if children is None:
        try:
            names = os.listdir(_long_path(path))
        except OSError:
            return 0, 0, 1, 0
        children = [os.path.join(path, n) for n in names
                    if not (exclude and _excluded_match(n, exclude, []))]
    for child in children:
        if cancel and cancel():
            break
        kind, size = _rm_entry(child)
        total += size                     # 部分删除的也算真实释放量
        if kind == RM_OK:
            ok += 1
        elif kind == RM_IN_USE:
            skipped += 1
        else:
            fail += 1
    return ok, skipped, fail, total


def _clean_target(tgt: Target, cancel=None, progress=None, notes=None,
                  seen: set | None = None) -> tuple[int, int, int, int]:
    """执行一个 Target 的删除。返回 (成功, 失败, 被删字节, 被占用跳过)。

    notes：可选的"发生了什么"输出（被安全护栏拦下、目录列不出来等），
    由调用方汇总给用户 —— 旧实现是静默 continue，用户只看到 0 B。
    seen：跨 target 去重，同一路径不会二次删除/二次计失败。
    """
    ok = fail = volume = skipped = 0
    if tgt.mode == "contents":
        for root_dir, children in _contents_plan(tgt, cancel=cancel, notes=notes):
            if cancel and cancel():
                break
            if seen is not None:
                k = os.path.normcase(os.path.abspath(root_dir))
                if k in seen:
                    continue
                seen.add(k)
            if progress:
                progress(root_dir)
            o, s, f, v = _empty_dir_stats(root_dir, cancel=cancel,
                                          children=children)
            ok += o
            skipped += s
            fail += f
            volume += v
    else:
        for p in _resolve_entries(tgt):
            if cancel and cancel():
                break
            if seen is not None:
                k = os.path.normcase(os.path.abspath(p))
                if k in seen:
                    continue
                seen.add(k)
            if progress:
                progress(os.path.basename(p.rstrip("\\/")) or p)
            kind, size = _rm_entry(p)
            volume += size
            if kind == RM_OK:
                ok += 1
            elif kind == RM_IN_USE:
                skipped += 1
            else:
                fail += 1
    return ok, fail, volume, skipped


# ---------------------------------------------------------------------------
# 特殊条目实现（对应 Data.xml 的 Custom 过程）
# ---------------------------------------------------------------------------
def _run_ps(command: str, timeout=120):
    """跑一条 PowerShell（无窗口），返回 CompletedProcess 或 None。"""
    if not IS_WIN:
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", _CREATE_NO_WINDOW)
    try:
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, timeout=timeout, creationflags=flags,
            stdin=subprocess.DEVNULL,
        )
    except Exception:
        return None


def _current_user_sid() -> str:
    """当前登录用户的 SID 字符串（如 S-1-5-21-...）；失败返回空串。"""
    if not IS_WIN:
        return ""
    try:
        advapi32 = ctypes.windll.advapi32
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        advapi32.OpenProcessToken.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]
        advapi32.OpenProcessToken.restype = ctypes.c_int
        advapi32.GetTokenInformation.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong)]
        advapi32.GetTokenInformation.restype = ctypes.c_int
        advapi32.ConvertSidToStringSidW.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        advapi32.ConvertSidToStringSidW.restype = ctypes.c_int
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        k32.CloseHandle.argtypes = [ctypes.c_void_p]
        token = ctypes.c_void_p()
        if not advapi32.OpenProcessToken(k32.GetCurrentProcess(), 0x0008,
                                         ctypes.byref(token)):
            return ""
        try:
            need = ctypes.c_ulong(0)
            advapi32.GetTokenInformation(token, 1, None, 0, ctypes.byref(need))
            if not need.value:
                return ""
            buf = ctypes.create_string_buffer(need.value)
            if not advapi32.GetTokenInformation(token, 1, buf, need.value,
                                                ctypes.byref(need)):
                return ""
            # TOKEN_USER 的第一个字段就是 PSID 指针
            psid = ctypes.c_void_p.from_buffer(buf).value
            str_sid = ctypes.c_void_p()
            if not advapi32.ConvertSidToStringSidW(psid,
                                                   ctypes.byref(str_sid)):
                return ""
            try:
                return ctypes.wstring_at(str_sid.value) or ""
            finally:
                k32.LocalFree(str_sid)
        finally:
            k32.CloseHandle(token)
    except Exception:
        return ""


def _parse_recycle_metadata_bytes(data: bytes):
    """解析回收站 $I 元数据（Vista+ v2）。

    布局：8 字节版本(=2) + 8 字节原始大小 + 8 字节 FILETIME + 4 字节
    UTF-16 路径长度 + UTF-16 原始路径。返回 (逻辑大小, 原路径, 删除时间戳)，
    无效数据返回 None。
    """
    if not data or len(data) < 28:
        return None
    version = int.from_bytes(data[0:8], "little")
    if version != 2:
        return None
    size = int.from_bytes(data[8:16], "little")
    filetime = int.from_bytes(data[16:24], "little")
    path_len = int.from_bytes(data[24:28], "little")
    end = 28 + path_len * 2
    if path_len == 0 or end > len(data):
        return None
    raw = data[28:end]
    try:
        orig = raw.decode("utf-16-le", "replace").split("\x00", 1)[0]
    except Exception:
        orig = ""
    if not orig.strip():
        return None
    try:
        deleted_at = max(0, filetime // 10_000_000 - 11644473600)
    except Exception:
        deleted_at = 0
    return int(size), orig, int(deleted_at)


def _recycle_bin_visible_entries():
    """当前用户回收站里**资源管理器可见**的条目：[(数据路径, 逻辑字节)]。

    与 Explorer 同口径：只看当前用户 SID 目录；必须有配对的 $R 数据
    （孤儿 $I 不显示、不计体积）；体积取 $I 记录的原始大小，取不到才实测。
    拿不到当前用户 SID 时返回 None（调用方回退到旧的整体 measure 口径）。
    """
    sid = _current_user_sid()
    if not sid:
        return None
    out = []
    for root in fixed_drives():
        sid_dir = os.path.join(root, "$Recycle.Bin", sid)
        if not os.path.isdir(sid_dir):
            continue
        try:
            names = os.listdir(_long_path(sid_dir))
        except OSError:
            continue
        r_files = {}
        i_files = []
        for name in names:
            up = name.upper()
            if not name or len(name) <= 2:
                continue
            if up.startswith("$R"):
                r_files[name[2:].lower()] = name
            elif up.startswith("$I"):
                i_files.append(name)
        for iname in i_files:
            rname = r_files.get(iname[2:].lower())
            if not rname:
                continue
            rpath = os.path.join(sid_dir, rname)
            size = None
            try:
                with open(_long_path(os.path.join(sid_dir, iname)), "rb") as fp:
                    meta = _parse_recycle_metadata_bytes(fp.read())
                if meta is not None:
                    size = meta[0]
            except OSError:
                size = None
            if size is None:
                size = measure(rpath)
            out.append((rpath, int(size)))
    return out


def _recycle_bin_size_count() -> tuple[int, int]:
    """回收站可见条目的 (逻辑体积合计, 条目数)。"""
    entries = _recycle_bin_visible_entries()
    if entries is not None:
        return sum(sz for _p, sz in entries), len(entries)
    # 拿不到 SID：回退旧口径（整棵 $Recycle.Bin 实测，条目数无法区分）
    total = 0
    for root in fixed_drives():
        rb = os.path.join(root, "$Recycle.Bin")
        if os.path.isdir(rb):
            total += measure(rb)
    return total, 1 if total > 0 else 0


def _recycle_bin_size() -> int:
    """所有固定磁盘回收站中当前用户可见条目的体积合计。"""
    return _recycle_bin_size_count()[0]


def _clear_recycle_bin() -> tuple[int, int, int, int]:
    """清空所有磁盘回收站。返回 (成功数, 失败数, 被删体积, 占用跳过数)。"""
    before_entries = _recycle_bin_visible_entries()
    before, before_n = (0, 0)
    if before_entries is not None:
        before = sum(sz for _p, sz in before_entries)
        before_n = len(before_entries)
    else:
        before = _recycle_bin_size()
    emptied = False
    if IS_WIN:
        try:
            # SHERB_NOCONFIRMATION | SHERB_NOPROGRESSUI | SHERB_NOSOUND
            hr = ctypes.windll.shell32.SHEmptyRecycleBinW(
                None, None, 0x1 | 0x2 | 0x4)
            # LightC：S_OK(0) 或 E_INVALIDARG(-2147024809，回收站原本为空)
            emptied = hr in (0, -2147024809)
        except Exception:
            emptied = False
    if not emptied:
        # 回退：PowerShell 先清，再逐 SID 目录手工删
        _run_ps("Clear-RecycleBin -Force -ErrorAction SilentlyContinue",
                timeout=120)
        for root in fixed_drives():
            rb = os.path.join(root, "$Recycle.Bin")
            if not os.path.isdir(rb):
                continue
            try:
                names = os.listdir(rb)
            except OSError:
                continue
            for name in names:
                sid_dir = os.path.join(rb, name)
                if not os.path.isdir(sid_dir):
                    continue
                if _is_self_meipass(sid_dir) or _root_blocked(sid_dir):
                    continue
                _empty_dir_stats(sid_dir)
    after_entries = _recycle_bin_visible_entries()
    if before_entries is not None and after_entries is not None:
        after = sum(sz for _p, sz in after_entries)
        return (max(0, before_n - len(after_entries)), len(after_entries),
                max(0, before - after), 0)
    after = _recycle_bin_size()
    if before > after:
        return 1, 0, before - after, 0
    return 0, (1 if before > 0 else 0), 0, 0


def _dism_output_text(raw: bytes) -> str:
    """DISM 控制台输出 → 文本。

    DISM 输出跟随系统 OEM 代码页（中文系统 GBK、西文系统 CP437/850…），
    **不能**按 UTF-8 严格解码——中文 Windows 上会直接抛 UnicodeDecodeError，
    症状是「WinSxS 组件」这一项在任何中文系统上都扫出 0。这里按
    utf-8 → gbk → latin-1 依次降级，全部 errors=ignore；数字与单位是
    ASCII，任何代码页下都不会丢。
    """
    if not raw:
        return ""
    for enc in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "ignore")


#: DISM 体积数字 + 单位。单位认 GB/MB/KB（西文）与「字节」（中文），
#: 大小写不敏感。数字部分允许千位分隔符与小数点（中英文系统分别用 , 或 .）。
_DISM_NUM_RE = re.compile(
    r"(\d[\d.,]*)\s*(GB|MB|KB|字节|BYTES)", re.IGNORECASE)


def _dism_to_bytes(val_s: str, unit_s: str) -> int:
    """把 DISM 输出的本地化体积数字转成字节。

    不同系统区域设置下，小数/千位分隔符可能是「.」也可能是「,」：
      美/中：  1,234.56 GB   → 1234.56
      欧陆：    1.234,56 GB   → 1234.56
    先归一化再转 float，避免中文/欧陆系统上把「4,55 GB」解析成 0。
    """
    s = val_s.strip()
    if "," in s and "." in s:
        # 谁在最后谁就是小数点
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        # 单独逗号：逗号后仅 1~3 位数字视为小数点，否则是千位分隔符
        head, _, tail = s.rpartition(",")
        if tail.isdigit() and len(tail) in (1, 2, 3):
            s = head + "." + tail
        else:
            s = s.replace(",", "")
    mult = {"KB": 1024, "MB": 1024 ** 2, "GB": 1024 ** 3,
            "字节": 1, "BYTES": 1}
    try:
        return int(float(s) * mult[unit_s.upper()])
    except (ValueError, KeyError):
        return 0


def _parse_dism_size(text: str) -> int:
    """从 AnalyzeComponentStore 输出里估算「可回收量」。

    DISM **不会**直接告诉你「能清理多少」，只给出组件存储各分项体积：
      * 组件存储目录大小   —— 含硬链接的总占用（虚高，不能当可回收量）
      * 实际大小         —— 去重后的真实占用（可作为可回收上限）
      * 备份和已禁用的功能 —— 保留给「卸载更新 / 回退」的旧版本（ResetBase 才清）
      * 缓存和临时数据     —— 临时缓存
    最贴近「被取代组件」可清理量的是「备份和已禁用的功能 + 缓存和临时数据」，
    取不到时退回「实际大小」作为上限估计（并如实标注为估计）。

    ⚠️ 中文 DISM 的字段是「备份和已禁**用**的功能」（中间有个"的"）——早期
    只写了「备份和已禁用功能」，匹配失败就退回「实际大小」→ 把整个组件存储
    （含 8GB 硬链接共享部分）误报成可清理量，这就是"11GB 被取代组件清不掉"
    的由来。这里同时认「已禁用的功能」这个更短的关键词。

    ★ 以 CBS 的判定为准（保证"扫得出来 = 清得掉"）：`AnalyzeComponentStore`
    会给出「可回收的程序包数」和「推荐使用组件存储清理」两项。当可回收包数为
    0（或明确"不推荐清理"）时，**直接返回 0** —— 因为删掉 WinSxS 的"幽灵包"
    之后，CBS 就报"可回收:0/不推荐清理"，而「备份和已禁用的功能」里仍有 2GB+
    的**不可回收保留负载**（可选功能暂存负载 / 系统基线包）；若照旧把这些报成
    可清理，就会出现"扫描得到、点了清不掉"。不报 = 不误导。
    """
    if re.search(r"可回收的程序包数\s*[:：]\s*0(?:\D|$)", text) or \
            re.search(r"Reclaimable\s+Packages\s*[:：]\s*0(?:\D|$)",
                      text, re.IGNORECASE) or \
            re.search(r"推荐使用组件存储清理\s*[:：]\s*否", text) or \
            re.search(r"Cleanup\s+Recommended\s*[:：]\s*No",
                      text, re.IGNORECASE):
        return 0
    actual = None
    reclaim = 0
    for line in text.splitlines():
        if actual is None and re.search(
                r"实际大小|Actual\s*Size|组件存储实际大小", line, re.IGNORECASE):
            m = _DISM_NUM_RE.search(line)
            if m:
                actual = _dism_to_bytes(m.group(1), m.group(2))
        for key in ("已禁用的功能", "备份和已禁用功能", "Backups and disabled",
                    "缓存和临时数据", "Cache and temporary"):
            if re.search(key, line, re.IGNORECASE):
                m = _DISM_NUM_RE.search(line)
                if m:
                    reclaim += _dism_to_bytes(m.group(1), m.group(2))
                break
    if reclaim > 0:
        return reclaim
    if actual:
        return actual
    m = _DISM_NUM_RE.search(text)
    return _dism_to_bytes(m.group(1), m.group(2)) if m else 0


#: DISM 分析结果缓存（TTL 秒）。`Dism /AnalyzeComponentStore` 单项要
#: 几十秒到两分钟，而"重新扫描"在界面上是很常见的动作——同一台机器上
#: 10 分钟内组件存储的状态不会变，没必要每次都重新分析一遍。
_DISM_CACHE = {"t": 0.0, "bytes": 0, "key": ""}
_DISM_CACHE_TTL = 600.0


def _run_proc(args, timeout, cancel=None):
    """跑外部命令，**支持取消**。返回 (returncode, stdout, stderr)。

    subprocess.run(timeout=) 只能等它自己超时；DISM 分析动辄一两分钟，
    用户点"停止扫描"却毫无反应 —— 看起来就像卡死。这里改成 Popen + 轮询，
    取消时直接 kill，按钮才有意义。timeout 到点同样 kill 并返回 None。
    """
    try:
        p = subprocess.Popen(
            args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL, creationflags=_CREATE_NO_WINDOW,
        )
    except Exception:
        return None
    deadline = time.monotonic() + max(1.0, float(timeout))
    while True:
        try:
            out, err = p.communicate(timeout=0.25)
            return p.returncode, out or b"", err or b""
        except subprocess.TimeoutExpired:
            if (cancel and cancel()) or time.monotonic() > deadline:
                try:
                    p.kill()
                    p.communicate(timeout=5)
                except Exception:
                    pass
                return None
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
            return None


def _dism_component_scan(force=False, cancel=None) -> int:
    """「被取代的WinSxS组件」：用 DISM /AnalyzeComponentStore 估算。

    注意：DISM 不会给出"可回收多少"的精确值，这里取的是组件存储
    **实际大小**作为上限估算；真正的释放量以清理完成后系统实际表现为准
    （该条目的 CleanResult.verified = False）。

    结果带 10 分钟缓存：这是整个扫描里唯一的"外部命令 + 长耗时"项，
    重复扫描（用户点「重新扫描」）不该重复付这个代价。
    """
    now = time.time()
    if not force and _DISM_CACHE["t"] and \
            now - _DISM_CACHE["t"] < _DISM_CACHE_TTL:
        return _DISM_CACHE["bytes"]
    dism = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                        "System32", "Dism.exe")
    if not os.path.isfile(dism):
        return 0
    # 120 秒上限：实测正常机器 10~60 秒；真卡住（更新服务互锁、组件存储
    # 损坏）时不能再让整轮扫描陪它等 7 分钟，而且现在可以被"停止扫描"打断。
    r = _run_proc([dism, "/Online", "/Cleanup-Image",
                   "/AnalyzeComponentStore"], 120, cancel=cancel)
    if r is None:
        return 0
    val = _parse_dism_size(_dism_output_text(r[1] or b""))
    if val > 0:
        _DISM_CACHE.update({"t": now, "bytes": val})
    return val


def _dism_deeply_superseded_packages(log_path=None) -> list:
    """从 CBS.log 里找出「top-level 且 deeply superseded」的包名。

    Windows 11 24H2 起有个已知问题：`AnalyzeComponentStore` 会把安装介质自带
    的几个旧包（典型是 `Package_for_RollupFix~...26100.1742.1.10` 及其子包
    `Microsoft-Windows-FodMetadataServicing-Desktop-Metadata-Package~...26100.1742`）
    算作"可回收"，但 `StartComponentCleanup`（含 /ResetBase）**永远不删**它们
    （CBS 判定 targeted: Staged）——于是"扫描得出来、清不掉"。

    社区验证（ElevenForum / Ed Tittel，2025-03）唯一可靠的回收办法：显式
    `Dism /Online /Remove-Package /PackageName:<名字>`，删父包会连子包一起删，
    之后再 StartComponentCleanup 回收；且"即使不是元凶，该命令也只会失败而
    不会破坏组件存储"。

    包名只在 CBS.log 里以「is a top-level package and is deeply superseded」
    的形式出现，故从日志尾部解析（AnalyzeComponentStore 会重新写一遍）。
    """
    log = log_path or os.path.join(
        os.environ.get("SystemRoot", r"C:\Windows"), "Logs", "CBS", "CBS.log")
    if not os.path.isfile(log):
        return []
    try:
        with open(log, "r", encoding="utf-8", errors="ignore") as fp:
            tail = fp.readlines()[-4000:]
    except OSError:
        return []
    names = []
    pat = re.compile(
        r"\[([^\]]+?)\]\s+is a top-level package and is deeply superseded")
    for line in tail:
        m = pat.search(line)
        if m:
            nm = m.group(1).strip()
            if nm and "~" in nm and nm not in names:
                names.append(nm)
    return names


def _dism_component_clean(res: CleanResult, cancel=None, progress=None):
    """被取代的 WinSxS 组件清理（外层包装：清理后失效分析缓存）。

    清理会改变组件存储，必须让 10 分钟的分析缓存失效，否则清理后的自动重扫
    会拿到旧值（"明明清干净了还显示原大小"）。
    """
    try:
        _dism_component_clean_impl(res, cancel=cancel, progress=progress)
    finally:
        _DISM_CACHE["t"] = 0.0


def _dism_component_clean_impl(res: CleanResult, cancel=None, progress=None):
    """被取代的 WinSxS 组件清理。

    做法（2026-10-13，依据社区验证的 Windows 11 24H2 修复方法）：
      ① 先刷新分析：`AnalyzeComponentStore` 会把「deeply superseded」的包名写进
         CBS.log，供下一步解析（这正是"幽灵可回收包"的来源）。
      ② 显式删除幽灵包：安装介质自带的旧包（Package_for_RollupFix~… 及其子包
         FodMetadataServicing~…）StartComponentCleanup **永不删**，只能用
         `Dism /Online /Remove-Package /PackageName:<名字>`；删父包连子包一起删。
      ③ `StartComponentCleanup /ResetBase`（失败退回标准清理）回收释放的空间。
    释放量不靠估算，而由 clean_rule 用真实磁盘可用空间变化（disk_delta）回填。
    """
    dism = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                        "System32", "Dism.exe")
    if not os.path.isfile(dism):
        res.messages.append("本机没有 DISM，无法执行")
        res.failed = 1
        return
    if progress:
        progress("DISM 组件清理（可能持续数分钟到几十分钟，期间请勿关机）")

    def _run(args, timeout=7200):
        try:
            return subprocess.run(
                [dism] + args, capture_output=True, timeout=timeout,
                creationflags=_CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
            ), None
        except subprocess.TimeoutExpired:
            return None, "timeout"
        except Exception as exc:                            # noqa: BLE001
            return None, str(exc)

    def _errline(r):
        err = _dism_output_text((r.stderr if r is not None else b"") or b"")
        for line in err.splitlines():
            if re.search(r"0x|错误|error|无法|失败|pending|reboot|重新启动",
                         line, re.IGNORECASE):
                return line.strip()[:200]
        return ""

    # ---- ① 刷新分析，让 CBS.log 写下 deeply superseded 的包名 ----
    try:
        _dism_component_scan(force=True)
    except Exception:                                        # noqa: BLE001
        pass

    # ---- ② 显式删除「deeply superseded」幽灵包（StartComponentCleanup 不删）----
    try:
        ghosts = _dism_deeply_superseded_packages()
    except Exception:                                        # noqa: BLE001
        ghosts = []
    removed = []
    for nm in ghosts:
        if progress:
            progress("移除幽灵组件包 %s…" % nm.split("~")[0])
        r, _e = _run(["/Online", "/Remove-Package", "/PackageName:" + nm,
                      "/NoRestart"])
        if r is not None and r.returncode == 0:
            removed.append(nm)
        else:
            res.messages.append(
                "移除包 %s 未成功（返回码 %s）"
                % (nm, None if r is None else r.returncode))
    if removed:
        res.messages.append("已移除 %d 个幽灵组件包" % len(removed))

    # ---- ③ 组件清理（含 ResetBase，失败降级为标准清理）----
    r1, e1 = _run(["/Online", "/Cleanup-Image",
                   "/StartComponentCleanup", "/ResetBase"])
    if r1 is not None and r1.returncode == 0:
        res.verified = False      # 释放量由磁盘实际变化回填
        res.messages.append("DISM 组件清理完成（含重置组件存储，已无法卸载更新）")
        return
    # 带 /ResetBase 失败（挂起更新、组件存储被维护…）→ 退回标准清理再试
    if progress:
        progress("重置组件存储未完成，改用标准清理再试一次…")
    r2, e2 = _run(["/Online", "/Cleanup-Image", "/StartComponentCleanup"])
    if r2 is not None and r2.returncode == 0:
        res.verified = False
        res.messages.append("DISM 组件清理完成（标准模式，未重置组件存储）")
        reason = _errline(r1) or ("超时" if e1 == "timeout" else "")
        if reason:
            res.messages.append("  重置失败原因：" + reason)
        return
    # 两次都失败：如实汇报，并给出关键错误行
    res.failed = 1
    res.messages.append(
        "DISM 清理未完成（返回码 %s / %s）"
        % (None if r1 is None else r1.returncode,
           None if r2 is None else r2.returncode))
    reason = (_errline(r1) or _errline(r2)
              or ("超时" if "timeout" in (e1, e2) else (e1 or e2 or "")))
    if reason:
        res.messages.append("  " + reason)


def _stop_service(names, start=False):
    for n in names:
        try:
            subprocess.run(
                ["net", "start" if start else "stop", n, "/y"],
                capture_output=True, timeout=90,
                creationflags=_CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
            )
        except Exception:
            pass


def _clean_wu_dir(res: CleanResult, subdir: str, cancel=None, progress=None):
    """停 wuauserv/bits → 清 SoftwareDistribution\\<subdir> → 起服务。

    Download 与 DataStore 都被更新服务持有：不停服务直接删，会整片
    记成"被占用"（历史上那串"47 项被占用或权限不足"里，这里占大头）。
    """
    if progress:
        progress("停止 Windows 更新服务")
    _stop_service(["wuauserv", "bits"])
    try:
        ok = fail = skipped = volume = 0
        root = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                            "SoftwareDistribution", subdir)
        for root_dir in _expand_root(root):
            o, s, f, v = _empty_dir_stats(root_dir, cancel=cancel)
            ok += o
            skipped += s
            fail += f
            volume += v
        res.removed_count = ok
        res.removed_bytes = volume
        res.failed = fail
        res.skipped += skipped
    finally:
        if progress:
            progress("恢复 Windows 更新服务")
        _stop_service(["bits", "wuauserv"], start=True)
    if res.failed:
        res.messages.append(f"{res.failed} 项未能删除")


def _clean_wu_records(res: CleanResult, cancel=None, progress=None):
    """「Windows更新安装记录」：停服务后清 DataStore。"""
    _clean_wu_dir(res, "DataStore", cancel=cancel, progress=progress)


def _clean_wu_download(res: CleanResult, cancel=None, progress=None):
    """「Windows下载缓存」：停服务后清 Download。"""
    _clean_wu_dir(res, "Download", cancel=cancel, progress=progress)


def _clean_app_cache(res: CleanResult, cancel=None, progress=None):
    """「应用缓存目录」：重新发现白名单缓存目录，逐个清空内容（保留目录）。"""
    dirs = _app_cache_discover(cancel=cancel)
    ok = fail = skipped = volume = 0
    for d in dirs:
        if cancel and cancel():
            break
        if _is_self_meipass(d) or _root_blocked(d):
            continue
        if progress:
            progress("清理 " + d)
        o, s, f, v = _empty_dir_stats(d, cancel=cancel)
        ok += o
        skipped += s
        fail += f
        volume += v
    res.removed_count = ok
    res.removed_bytes = volume
    res.failed = fail
    res.skipped += skipped
    if dirs:
        res.messages.append("已清理缓存目录 %d 个" % len(dirs))
    if progress:
        progress("应用缓存清理完成")


def _clean_do_cache(res: CleanResult, cancel=None, progress=None):
    """「传递优化缓存」：优先系统 API，失败回退直接删目录。"""
    if progress:
        progress("调用系统传递优化清理")
    _run_ps("Delete-DeliveryOptimizationCache -Force -ErrorAction SilentlyContinue",
            timeout=180)
    ok = fail = skipped = volume = 0
    for tgt in DO_CACHE_TARGETS:
        o, f, v, s = _clean_target(tgt, cancel=cancel, progress=progress)
        ok += o
        fail += f
        volume += v
        skipped += s
    res.removed_count = ok
    res.removed_bytes = volume
    res.failed = fail
    res.skipped += skipped


# 传递优化缓存的目录（clean 复用；scan 走规则 targets，两处保持一致）
DO_CACHE_TARGETS = [
    T(r"%SystemRoot%\SoftwareDistribution\DeliveryOptimization"),
    T(r"%SystemRoot%\DeliveryOptimization"),
    T(r"%SystemRoot%\ServiceProfiles\NetworkService\AppData\Local\Microsoft"
      r"\Windows\DeliveryOptimization"),
]


def _clean_win_events(res: CleanResult, cancel=None, progress=None):
    """「Windows事件」：wevtutil cl 清全部事件日志 + 清 winevt\\Logs 内容。

    evtx 文件被 EventLog 服务持有，删文件必然失败 —— 那属于"服务占用"，
    不是"清理失败"，计入 skipped 而不是 failed；实际释放量用前后体积差兜底，
    因为 wevtutil cl 是把文件内容清空（文件还在，体积已归零）。
    """
    if progress:
        progress("清空事件日志（wevtutil）")
    roots = _expand_root(r"%SystemRoot%\System32\winevt\Logs")
    before = sum(measure(d) for d in roots)
    r = _run_ps(
        "wevtutil el | ForEach-Object { wevtutil cl $_ 2>$null }",
        timeout=300,
    )
    ok = skipped = fail = volume = 0
    for root_dir in roots:
        o, s, f, v = _empty_dir_stats(root_dir, cancel=cancel)
        ok += o
        skipped += s
        fail += f
        volume += v
    after = sum(measure(d) for d in roots)
    res.removed_count = ok
    res.removed_bytes = max(volume, max(0, before - after))
    res.skipped += skipped
    if skipped:
        res.messages.append(
            "%d 个日志文件仍被服务占用（内容已由 wevtutil 清空）" % skipped)
    if r is None or (hasattr(r, "returncode") and r.returncode != 0):
        res.messages.append("部分事件日志无法清空，可能需要重启后生效")


_SHADOW_BYTES_RE = re.compile(r"(\d[\d.,]*)\s*(字节|bytes)", re.IGNORECASE)
# vssadmin 每个卷给三行：已用空间 / 分配的空间 / 最大空间。
# 只认「已用空间」那一行 —— 旧实现把三行括号里的字节数全加起来，
# 估算值约为真实值的 3 倍（"已清理"数字虚高）。
_SHADOW_USED_RE = re.compile(
    r"^\s*(?:已用空间|已用存储空间|已用卷影副本存储空间|Used(?:\s+Space)?)"
    r"\s*[:：]", re.IGNORECASE)


def _parse_shadowstorage_used(text: str) -> int:
    """从 `vssadmin list shadowstorage` 输出里取所有卷的**已用空间**合计。"""
    total = 0
    for line in text.splitlines():
        if not _SHADOW_USED_RE.match(line):
            continue
        if re.search(r"分配|Allocated|最大|Maximum", line, re.IGNORECASE):
            continue
        m = _SHADOW_BYTES_RE.search(line)
        if not m:
            continue
        raw = m.group(1).replace(",", "").replace(".", "")
        try:
            total += int(raw)
        except ValueError:
            continue
    return total


def _sr_points_scan() -> int:
    """「系统还原点」：vssadmin list shadowstorage 解析已用空间。"""
    if not IS_WIN:
        return 0
    try:
        r = subprocess.run(
            ["vssadmin", "list", "shadowstorage"],
            capture_output=True, timeout=120,
            creationflags=_CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
        )
    except Exception:
        return 0
    return _parse_shadowstorage_used(_dism_output_text(r.stdout or b""))


def _clean_sr_points(res: CleanResult, cancel=None, progress=None):
    """删全部卷影副本，再尝试建一个新还原点（对应 NCSRPointOnlineCleanup）。

    释放量用「删前 vssadmin 已用空间 − 删后已用空间」实测，不再把扫描值
    直接当成果（那样数字会虚高，且与磁盘真实变化无关）。
    """
    if progress:
        progress("删除全部还原点")
    before = _sr_points_scan()
    try:
        r = subprocess.run(
            ["vssadmin", "delete", "shadows", "/all", "/quiet"],
            capture_output=True, timeout=600,
            creationflags=_CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
        )
        after = _sr_points_scan()
        res.verified = False
        if r is not None and r.returncode != 0:
            res.failed = 1
            res.messages.append(
                "vssadmin 未能删除全部还原点（返回码 %s）" % r.returncode)
        freed = max(0, before - after)
        res.removed_bytes = freed
        if freed > 0:
            res.removed_count = 1
            res.messages.append("已删除全部还原点，实测释放 %s"
                                % human_bytes(freed))
        else:
            res.messages.append("没有可释放的还原点（或系统还原未启用）")
    except Exception as exc:
        res.failed = 1
        res.messages.append(f"删除还原点失败：{exc}")
        return
    if progress:
        progress("创建新的还原点")
    r = _run_ps(
        'Checkpoint-Computer -Description "Yuhub 清理" '
        "-RestorePointType MODIFY_SETTINGS -ErrorAction SilentlyContinue",
        timeout=300,
    )
    if r is not None and r.returncode == 0:
        res.messages.append("已创建新的还原点")
    else:
        res.messages.append("未能创建新还原点（系统还原可能未开启或当天已建过）")


_SPECIAL_CLEAN = {
    "recycle": None,           # 走专门分支（体积统计口径不同）
    "app_cache": _clean_app_cache,
    "dism_component": _dism_component_clean,
    "wu_records": _clean_wu_records,
    "wu_download": _clean_wu_download,
    "do_cache": _clean_do_cache,
    "win_events": _clean_win_events,
    "sr_points": _clean_sr_points,
}


def clean_rule(rule: CleanRule, cancel: Callable[[], bool] | None = None,
               progress: Callable[[str], None] | None = None) -> CleanResult:
    """执行一条规则的清理。返回结果统计。

    「释放了多少」的口径：以**真实被删除对象的体积合计**为准（删前测量、
    删后复查）。部分特殊条目（DISM / 还原点）无法逐项计数，改用扫描估算
    并把 verified 置 False；磁盘读数变化放 disk_delta 仅作诊断。
    """
    res = CleanResult(key=rule.key, name=rule.name)
    if not rule.scanned:
        try:
            scan_rule(rule, cancel=cancel)
        except Exception:
            pass
    res.estimated = rule.size
    drive = drive_of(os.environ.get("SystemDrive", "C:") + "\\")
    before = drive_space(drive)["free_bytes"]

    if cancel and cancel():
        return res

    if rule.special == "recycle":
        ok, fail, volume, skipped = _clear_recycle_bin()
        res.removed_count = ok
        res.removed_bytes = volume
        res.failed = fail
        res.skipped = skipped
        res.messages.append(f"清空 {ok} 项，失败 {fail} 项")
    elif rule.special in _SPECIAL_CLEAN and _SPECIAL_CLEAN[rule.special]:
        try:
            _SPECIAL_CLEAN[rule.special](res, cancel=cancel, progress=progress)
        except Exception as exc:
            res.failed += 1
            res.messages.append(f"异常：{exc}")
    else:
        notes: list[str] = []
        count, fail, volume, skipped = _clean_targets(rule, cancel, progress,
                                                      notes)

        # 缩略图/图标缓存可能被 explorer.exe 持有：只有**确实删不掉**时才重启。
        # 注意判据是 fail>0（真失败），不是 skipped>0 —— 被占用重试两次仍然
        # 删不掉才值得重启一次资源管理器。
        if fail > 0 and rule.key in _NEEDS_EXPLORER_RESTART:
            if progress:
                progress("重启资源管理器")
            if restart_explorer():
                res.messages.append("已重启资源管理器释放占用后重试")
                c2, f2, v2, s2 = _clean_targets(rule, cancel, progress, notes)
                count += c2
                volume += v2
                skipped += s2
                fail = f2
            else:
                res.messages.append("资源管理器未能重启，部分文件仍被占用")

        res.removed_count = count
        res.removed_bytes = volume
        res.failed = fail
        res.skipped = skipped
        # 把「安全护栏拦下 / 目录列不出来 / 无法确定当前版本」这类情况如实
        # 告诉用户 —— 旧实现静默 continue，界面只会显示「0 B / 无可清理」。
        for note in dict.fromkeys(notes):
            res.messages.append(note)
        if skipped:
            res.messages.append(
                f"{skipped} 项正被程序使用，已跳过（关闭相关程序后可再清）")
        if fail:
            res.messages.append(f"{fail} 项权限不足或无法删除")

    after = drive_space(drive)["free_bytes"]
    res.disk_delta = after - before

    # 结论口径：以「真实被删对象体积」为准；特殊条目（DISM/还原点）无法逐项
    # 计数，改用「磁盘可用空间真实变化」回填——这比估计值诚实。
    res.freed = res.removed_bytes
    if res.removed_bytes == 0 and res.disk_delta > 0 and (
            rule.special in _SPECIALS
            or (res.skipped == 0 and res.failed == 0)):
        # 只有在"没有任何已知失败"时才敢把磁盘读数当成果：否则别的进程
        # 写盘/删文件带来的噪声会被算成本次清理释放（实测某些场景下
        # 只删了 1 KB 却报 4 KB —— 那是簇对齐的读数差，不是我们释放的）。
        res.freed = res.disk_delta
        res.verified = True
    if res.freed == 0 and res.estimated > 0 and res.removed_count == 0:
        # 真的一字节都没释放：如实说明，而不是把估计值当成果。
        hit = any(re.search(r"失败|占用|使用|无法|未完成|异常|超时", m)
                  for m in res.messages)
        if rule.special not in _SPECIALS and res.verified:
            # 普通目录条目：扫描说有、却删不动
            res.verified = False
            if not hit:
                if res.skipped:
                    res.messages.append("对象正被程序使用，暂时无法删除")
                else:
                    res.messages.append("未能删除任何对象（可能被占用或权限不足）")
        else:
            # 特殊条目（DISM 等）：命令成功但磁盘没变化
            if not hit:
                if rule.special == "dism_component":
                    # 实测（2026-10-13）：DISM 报成功却一字节没释放，不是程序的
                    # 问题——组件存储里的「备份和已禁用的功能」多为**可选功能
                    # (FOD) 的暂存负载**与**系统基线包**，CBS 会主动跳过/保留
                    # （日志原文：Skip FODs ... state: Staged / targeted: Staged）。
                    # 如实告诉用户，别让他以为是清理失败。
                    res.messages.append(
                        "DISM 报告成功，但系统未释放空间：这部分是可选功能(FOD)"
                        "暂存负载与系统基线包，Windows 会主动保留，组件清理"
                        "（含 /ResetBase）不会删除它们")
                else:
                    res.messages.append("无可清理内容")
            res.verified = False
    return res


def _clean_targets(rule: CleanRule, cancel=None, progress=None, notes=None):
    """删除一条规则的所有 Target，返回 (成功, 失败, 被删字节, 占用跳过)。"""
    count = fail = volume = skipped = 0
    seen: set = set()
    for tgt in rule.targets:
        if cancel and cancel():
            break
        ok, f, v, s = _clean_target(tgt, cancel=cancel, progress=progress,
                                    notes=notes, seen=seen)
        count += ok
        fail += f
        volume += v
        skipped += s
    return count, fail, volume, skipped


# ---------------------------------------------------------------------------
# 后台扫描器 / 清理器（接口与旧版一致）
# ---------------------------------------------------------------------------
class CleanerScanner:
    """后台扫描所有规则（**并行** + 慢条目排最后）。

    两条提速措施（2026-10-11，用户反馈"扫描太慢"）：

      ① **并行**：扫描全程只读（os.scandir + getsize），是典型 I/O 密集，
         开 4~6 条线程能把墙钟时间压到 1/2~1/4。进度回调可能在**非 GUI
         线程**里被调用 —— 调用方（页面）一直是用 Qt 信号转发的，天然安全。
      ② **慢条目排最后**：`Dism /AnalyzeComponentStore` 单项就要几十秒到
         两分钟。把它放到最后，并用 `on_fast_done` 在"除它以外全部扫完"时
         就通知界面（按钮解禁、结果可清），用户不用盯着一个卡住的进度条
         等 DISM 分析完。
    """

    #: 并行度。4~8：SSD 上收益明显，机械盘上也不会把磁头抖成随机读。
    #: 扫描是纯只读 + I/O 密集，超过核数意义不大，故按核数取档。
    WORKERS = min(8, max(4, os.cpu_count() or 4))

    def __init__(self):
        self._thread = None
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    @property
    def running(self):
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self, rules, on_progress, on_done, on_fast_done=None,
              on_note=None):
        """启动扫描。

        on_note(rule, text)：逐条目进度（可选）。界面用它显示"正在扫描
        C:\\Windows\\Temp"，长目录就不会看起来像卡死。
        """
        if self.running:
            return False
        self._cancel.clear()

        def _note(rule):
            """把逐条目回调**限流**到约 6 次/秒。

            一条规则可能匹配上万个条目，逐个发 Qt 信号会把事件队列灌爆
            （界面反而卡）。这里在发射侧就掐掉，UI 只负责显示。
            """
            if on_note is None:
                return None
            state = {"t": 0.0}

            def emit(text):
                now = time.monotonic()
                if now - state["t"] < 0.15:
                    return
                state["t"] = now
                on_note(rule, text)

            return emit

        def _run():
            total = 0
            try:
                fast = [r for r in rules if not getattr(r, "slow_scan", False)]
                slow = [r for r in rules if getattr(r, "slow_scan", False)]
                if fast:
                    from concurrent.futures import ThreadPoolExecutor
                    workers = max(1, min(self.WORKERS, len(fast)))
                    with ThreadPoolExecutor(max_workers=workers,
                                            thread_name_prefix="YuhubScan") as pool:
                        futs = [pool.submit(scan_rule, r, self._cancel.is_set,
                                            _note(r))
                                for r in fast]
                        for fut, r in zip(futs, fast):
                            try:
                                fut.result()
                            except Exception:
                                pass
                            total += r.size
                            try:
                                on_progress(r)
                            except Exception:
                                pass
                if on_fast_done is not None:
                    try:
                        on_fast_done(total, rules)
                    except Exception:
                        pass
                for r in slow:
                    if self._cancel.is_set():
                        break
                    try:
                        scan_rule(r, cancel=self._cancel.is_set, note=_note(r))
                    except Exception:
                        pass
                    total += r.size
                    try:
                        on_progress(r)
                    except Exception:
                        pass
            finally:
                with self._lock:
                    self._thread = None
                try:
                    on_done(total, rules)
                except Exception:
                    pass

        with self._lock:
            self._thread = threading.Thread(target=_run, name="YuhubCleanerScan",
                                            daemon=True)
            self._thread.start()
        return True

    def cancel(self):
        self._cancel.set()


class CleanerWorker:
    """后台线程执行清理（逐条规则，可取消）。"""

    def __init__(self):
        self._thread = None
        self._cancel = threading.Event()
        self._lock = threading.Lock()

    @property
    def running(self):
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def start(self, rules, on_rule_done, on_done, on_status=None):
        if self.running:
            return False
        self._cancel.clear()

        def _run():
            results = []
            try:
                for r in rules:
                    if self._cancel.is_set():
                        break
                    try:
                        res = clean_rule(
                            r, cancel=self._cancel.is_set,
                            progress=(lambda t, _r=r: on_status(_r, t)) if on_status else None,
                        )
                    except Exception as exc:  # noqa: BLE001
                        res = CleanResult(key=r.key, name=r.name)
                        res.messages.append(f"异常：{exc}")
                    results.append(res)
                    try:
                        on_rule_done(res)
                    except Exception:
                        pass
            finally:
                with self._lock:
                    self._thread = None
                try:
                    on_done(results)
                except Exception:
                    pass

        with self._lock:
            self._thread = threading.Thread(target=_run, name="YuhubCleanerWorker",
                                            daemon=True)
            self._thread.start()
        return True

    def cancel(self):
        self._cancel.set()
