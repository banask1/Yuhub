# -*- coding: utf-8 -*-
"""主界面环形导航 + 分区页面（完整交互）。加载光球之后的全部主界面逻辑。

状态机
------------------------------------------------------------
intro  : 开场——1 个光球细菌式分裂(1→2→4→8)→螺旋放大成 8 大光球环
ring   : 定格，8 分区可悬停（灰环→天蓝）、可点击
collapse: 点击后——其余 7 球**逆螺旋收拢+缩小+变透明**回到中心；
          选中球**直线移到中心并放大 2 倍**
morph  : 0.5s，中心圆**变形成长方形页面**（圆角矩形），页面内容淡入
page   : 展示该分区页面（8 套 UI）
close_morph : 关闭——长方形变回圆
close_shrink: 圆形**缩小回原本大小**（球半径）
rejoin : 紧接着**细菌分裂**回 8 光球环（复用开场那套）
"""
import math
import os
import random
import time
from collections import deque

from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QPoint, QRect, Signal
from PySide6.QtGui import (QColor, QFont, QImage, QPainter, QPainterPath,
                           QPen, QBrush, QPolygonF, QPixmap,
                           QRadialGradient)
from PySide6.QtWidgets import QWidget

HERE = os.path.dirname(os.path.abspath(__file__))
ICON_PLAY_MS = 220
ICON_KEYS = ["home", "cleaner", "memory", "uninstall",
             "download", "share", "lan", "accel"]

PARTITIONS = ["首页/设置", "C盘清理", "内存优化", "软件卸载",
              "多线程下载", "虚拟房间", "异地联机", "网络加速"]
N = len(PARTITIONS)

# 异地联机「端口」下拉用的游戏端口表（原来从旧 ui.pages.lan_page 导入，
# 现在直接内联，避免为了 2 个常量把整个旧 ui 包打进 exe）。
GAME_PORTS = (
    ("Minecraft 服务器", 25565),
    ("泰拉瑞亚", 7777),
    ("幻兽帕鲁", 8211),
    ("神力科莎", 9600),
    ("饥荒联机版", 10999),
    ("CS 2 / 起源引擎", 27015),
    ("七日杀", 26900),
    ("其他游戏", 0),
)


def game_label(name, port):
    """游戏下拉的显示文案：有端口才带「（端口）」后缀。"""
    return "%s（%d）" % (name, port) if port else str(name)


def _dl_dir_cfg():
    r"""下载保存位置配置文件：%LOCALAPPDATA%\Yuhub\download_dir.txt。"""
    return os.path.join(os.path.expandvars(r"%LOCALAPPDATA%"),
                        "Yuhub", "download_dir.txt")


def _accel_dir():
    """加速内核状态目录：%LOCALAPPDATA%\\Yuhub\\accel。"""
    return os.path.join(os.path.expandvars(r"%LOCALAPPDATA%"), "Yuhub", "accel")


def _accel_targets_cfg():
    r"""加速项目选择配置：%LOCALAPPDATA%\Yuhub\accel_targets.txt。"""
    return os.path.join(os.path.expandvars(r"%LOCALAPPDATA%"),
                        "Yuhub", "accel_targets.txt")


def _load_accel_targets():
    """读取勾选的加速项目；默认 GitHub 与 Steam 都开启。"""
    out = {"github": True, "steam": True}
    try:
        with open(_accel_targets_cfg(), "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip().lower()
                if k in out:
                    out[k] = v.strip() != "0"
    except Exception:                                  # noqa: BLE001
        pass
    return out


def _save_accel_targets(targets):
    try:
        os.makedirs(os.path.dirname(_accel_targets_cfg()), exist_ok=True)
        with open(_accel_targets_cfg(), "w", encoding="utf-8") as f:
            for k in ("github", "steam"):
                f.write("%s=%d\n" % (k, 1 if targets.get(k) else 0))
        return True
    except Exception:                                  # noqa: BLE001
        return False


def _dl_default_dir():
    return os.path.join(os.path.expanduser("~"), "Downloads")


def _load_dl_dir():
    """读取上次选定的下载保存位置；没配置或目录不存在时回落到用户 Downloads。"""
    try:
        with open(_dl_dir_cfg(), "r", encoding="utf-8") as f:
            p = f.read().strip()
        if p and os.path.isdir(p):
            return p
    except Exception:                                  # noqa: BLE001
        pass
    return _dl_default_dir()


def _save_dl_dir(path):
    try:
        os.makedirs(os.path.dirname(_dl_dir_cfg()), exist_ok=True)
        with open(_dl_dir_cfg(), "w", encoding="utf-8") as f:
            f.write(path)
        return True
    except Exception:                                  # noqa: BLE001
        return False


def _bg_cfg():
    r"""后台托盘运行开关：%LOCALAPPDATA%\Yuhub\background.txt（1/0）。"""
    return os.path.join(os.path.expandvars(r"%LOCALAPPDATA%"),
                        "Yuhub", "background.txt")


def _load_bg_enabled():
    """默认开启：关闭窗口时收进系统托盘继续运行（旧版行为）。"""
    try:
        with open(_bg_cfg(), "r", encoding="utf-8") as f:
            return f.read().strip() != "0"
    except Exception:                                  # noqa: BLE001
        return True


def _save_bg_enabled(on):
    try:
        os.makedirs(os.path.dirname(_bg_cfg()), exist_ok=True)
        with open(_bg_cfg(), "w", encoding="utf-8") as f:
            f.write("1" if on else "0")
        return True
    except Exception:                                  # noqa: BLE001
        return False


def _tray_log(msg):
    """托盘构建/隐藏/退出诊断日志：%LOCALAPPDATA%\\Yuhub\\tray.log。"""
    try:
        p = os.path.join(os.path.expandvars(r"%LOCALAPPDATA%"),
                         "Yuhub", "tray.log")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:                                  # noqa: BLE001
        pass


def _unique_path(path):
    """目标文件已存在时自动加 (1)(2)… 后缀，避免静默覆盖已有文件。"""
    if not os.path.exists(path):
        return path
    base, ext = os.path.splitext(path)
    i = 1
    while os.path.exists("%s (%d)%s" % (base, i, ext)):
        i += 1
    return "%s (%d)%s" % (base, i, ext)


def _reserved_share_ports():
    """虚拟房间（ShareServer）绝对不能用的端口：EasyTier 的固定监听口。

    ⚠️ 实锤事故（2026-12-16）：先开虚拟房间 → ShareServer 绑在 11010：
        EasyTier 随后起 `-l tcp://0.0.0.0:11010` 绑不上（os error 10048），
        easytier-core 直接 "stopped error: failed to listen" 退出，
        异地联机永远进不去（core.log 里两行铁证）。
    而先开异地联机时，ShareServer 又因带 SO_REUSEADDR 能硬绑 11010，
    还会和 core 抢同一个端口。所以共享端口一律避开 EasyTier 的监听口。
    """
    try:
        import etier as _et
        return {int(_et.LISTEN_PORT)}
    except Exception:                                  # noqa: BLE001
        return {11010}


def _share_default_port():
    try:
        import screenshare as _ss
        return int(_ss.DEFAULT_PORT)
    except Exception:                                  # noqa: BLE001
        return 45890

# 每个分区的页面功能项（标题, 说明）——先做 UI 骨架，后端后续接
PAGE_ITEMS = {
    0: [("硬件概览", "CPU / 内存 / GPU / 磁盘 实时数据"),
        ("SAC 智能应用控制", "Win11 拦截未签名程序的开关"),
        ("开机自启 / 检查更新", "启动行为与应用更新")],
    1: [("扫描垃圾", "缩略图缓存 / 临时文件 / 更新残留"),
        ("一键清理", "按分类勾选后清理，占用项单独上报"),
        ("清理详情", "逐规则显示可释放空间")],
    2: [("一键释放", "回收可释放的物理内存"),
        ("进程占用", "按内存占用排序的进程列表"),
        ("释放策略", "自动 / 手动 触发时机")],
    3: [("已装软件", "列出全部已安装程序"),
        ("卸载", "静默卸载 + 等待进程退出"),
        ("残留清理", "注册表 / 目录残留")],
    4: [("新建下载", "粘贴链接、多线程分段下载"),
        ("任务列表", "进度 / 速度 / 剩余时间"),
        ("下载设置", "线程数 / 保存目录")],
    5: [("开始共享", "采集屏幕并编码推流"),
        ("接收端", "发现并连接到共享源"),
        ("画质设置", "分辨率 / 帧率 / 码率")],
    6: [("组网", "easytier 虚拟网卡组网"),
        ("在线成员", "成员列表 / 延迟 / 中继"),
        ("临时云盘 / 聊天", "文件分享与房间聊天")],
    7: [("开启加速", "写入 hosts 加速规则"),
        ("信任 / 取消信任 CA", "加速内核证书管理"),
        ("内核状态", "加速服务运行状态")],
}

# 时长
SPLIT_MS = 520
SPLIT_DUR_MS = 520
ZOOM_MS = 700
SPIN_DEG = 60.0
COLLAPSE_MS = 340          # 收缩：从 800 压缩，保持顺滑但不拖沓
MORPH_MS = 240             # 形变：从 500 压缩
CLOSE_MORPH_MS = 420       # 关闭：页面→球（从 1140 压缩）
CLOSE_SHRINK_MS = 260      # 从 520 压缩
RETURN_MS = 200        # 页面关闭后：光球从关闭点「水滴」挪回屏幕中心
RECENTER_MS = 90      # 关闭回菜单前，把窗口平滑移到屏幕正中央
EXIT_MS = 900          # 退出动画总时长（球回中心淡出 + 白光球缩小淡出）
EXIT_FLY_MS = 460      # 前段：8 球飞回中心并淡出
EXIT_BALL_HOLD_MS = 140  # 聚拢成中心光球后的短暂停留，随后交给托盘飞行层

# 几何比例
R_SMALL_R = 0.115
R_LARGE_R = 0.330
BALL_SMALL_R = 0.020
BALL_LARGE_R = 0.072
BALL_CENTER_R = 0.058
RING_W_R = 0.008
PAGE_W_R = 0.58
PAGE_H_R = 0.70
PAGE_RADIUS = 18

# ---- 设计系统（单一数据源）----
# 主题：深色宇宙底 + 悬浮浅色玻璃页。层级靠「页面更暗、卡片更亮 + 投影」表达，
# 而不是靠描边深浅。所有对比度按 WCAG AA 校准（正文 ≥4.5:1）。
BG = QColor(21, 21, 26)
BALL_COLOR = QColor(255, 255, 255)
RING_GRAY = QColor(150, 152, 158)
RING_SKY = QColor(56, 189, 248)
TEXT_COLOR = QColor(214, 214, 220)
PAGE_BG = QColor(243, 244, 248)      # 页面玻璃底（比卡片暗一档，卡片才"浮"起来）
PAGE_LINE = QColor(226, 228, 236)
PAGE_TITLE = QColor(24, 26, 32)      # 主文字 ≈14:1
PAGE_DESC = QColor(92, 96, 110)      # 次文字 ≈6.4:1（原 120 只有 4.0:1，不达标）
PAGE_MUTED = QColor(124, 128, 140)   # 三级弱信息（仅非关键说明）
CARD_BG = QColor(255, 255, 255)      # 抬升表面：纯白
CARD_HOVER = QColor(248, 250, 254)   # hover 提亮底色
CARD_PRESS = QColor(240, 244, 250)   # press 压下底色
SHADOW_COLOR = QColor(18, 24, 40)    # 统一投影色（偏冷）
# 图表/进度用高饱和色；文字用加深版本，保证浅底可读（≥4.5:1）
C_CPU = QColor(56, 189, 248)
C_GPU = QColor(168, 120, 255)
C_MEM = QColor(52, 199, 120)
C_DISK = QColor(245, 166, 66)
C_CPU_INK = QColor(14, 116, 144)     # ≈5.3:1 on white
C_GPU_INK = QColor(109, 40, 217)     # ≈7.6:1
C_MEM_INK = QColor(21, 128, 61)      # ≈5.0:1
C_DISK_INK = QColor(180, 83, 9)      # ≈4.8:1
RING_SKY_INK = QColor(11, 111, 168)  # 浅底天蓝文字 ≈6.3:1
DANGER = QColor(180, 35, 24)         # 危险按钮底（白字 ≥4.5:1）
CORNER_CARD = 14.0
CORNER_PAGE = 20.0

# C盘清理规则的分组标签配色（背景, 文字）
CLEAN_GROUP_COLORS = {
    "临时文件": (QColor(226, 239, 253), QColor(36, 108, 178)),
    "缓存文件": (QColor(226, 244, 236), QColor(28, 120, 92)),
    "显卡缓存": (QColor(238, 233, 250), QColor(104, 72, 170)),
    "系统相关": (QColor(255, 242, 224), QColor(166, 102, 28)),
    "过期文件": (QColor(255, 235, 224), QColor(178, 84, 36)),
    "应用程序": (QColor(231, 237, 252), QColor(62, 92, 178)),
    "备份文件": (QColor(252, 231, 231), QColor(170, 58, 58)),
}
CLEAN_GROUP_DEFAULT = (QColor(234, 236, 242), QColor(95, 98, 110))

# 首页底部“选项”列表（标题, 小字解释）
# 注意：只有 SAC / 开机自启是「开关」行；检查更新 / 关于 Yuhub 是动作行，没有开关。
HOME_OPTIONS = [
    ("我的名字", "点击设置聊天 / 共享用的昵称"),
    ("我的头像", "默认字母头像，点击可更换"),
    ("SAC 智能应用控制", "关闭后 Win11 不再拦截未签名程序"),
    ("开机自启", "登录系统后自动启动 Yuhub"),
    ("允许后台运行", "关闭窗口时收进系统托盘继续运行"),
    ("检查更新", "联网检测并下载新版本"),
    ("平刷当前版本", "从 GitHub 下载同版本 exe 覆盖安装（修复损坏/组件缺失）"),
    ("关于 Yuhub", "版本信息与项目地址"),
]

# HOME_OPTIONS 里哪些行是开关（SAC / 开机自启 / 后台运行）
HOME_TOGGLE_ROWS = (2, 3, 4)


def _ease_out_quint(t):
    """指数缓出（0→1，无过冲）——对应 CSS cubic-bezier(0.16,1,0.3,1)。

    用于图标/元素的"自信入场"：快起慢收，干净利落，不用弹跳。
    保留 _ease_out_back 别名以兼容既有调用点，但不再产生过冲。
    """
    t = _clamp(t)
    return 1.0 - (1.0 - t) ** 5


_ease_out_back = _ease_out_quint


def _ease_in_out_cubic(t):
    t = min(1.0, max(0.0, t))
    return 4.0 * t ** 3 if t < 0.5 else 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0


_PROTECT_KEYS = (
    "microsoft visual c++", "vc++", "microsoft .net", ".net runtime",
    "windows sdk", "windows driver", "microsoft edge", "windows defender",
    "microsoft update", "windows security", "directx", "intel(r)", "nvidia",
    "amd chipset", "realtek", "windows runtime", "microsoft silverlight",
)


def _is_protected(a):
    """系统稳定性关键组件：注册表标记为系统组件/不可移除，或名称命中关键件。"""
    try:
        if getattr(a, "system_component", False) or getattr(a, "no_remove", False):
            return True
        n = (getattr(a, "name", "") or "").lower()
        return any(k in n for k in _PROTECT_KEYS)
    except Exception:                                  # noqa: BLE001
        return False


def _app_exe(a):
    """从卸载命令里抠出主 exe 路径（没 DisplayIcon 时拿它提图标）。"""
    import re
    for s in (getattr(a, "uninstall_string", ""), getattr(a, "quiet_uninstall_string", "")):
        if not s:
            continue
        m = re.search(r"([A-Za-z]:\\[^\"]*?\.exe)", s, re.I)
        if m:
            p = m.group(1).strip().strip('"')
            if os.path.isfile(p):
                return p
    return ""


def _clamp(t, lo=0.0, hi=1.0):
    return max(lo, min(hi, t))


def _drop_shadow(p, rect, radius, blur=14, dy=5, alpha=26, spread=0.0):
    """给圆角卡片垫一层柔和投影，建立「环 < 页 < 模态」的高度层级。

    QPainter 无原生高斯模糊，用由外到内、逐层收紧且递增透明度的圆角矩形
    近似，视觉上等价于 offset+blur 阴影。必须在填充卡片本体之前调用；
    不改变调用方的 pen/brush。blur/dy 单位为 px（逻辑像素）。
    """
    if rect.isEmpty() or alpha <= 0:
        return
    p.save()
    p.setPen(Qt.NoPen)
    layers = 5
    for k in range(layers, 0, -1):
        f = k / float(layers)                       # 1=最外，0=最内
        grow = blur * f + spread
        a = int(alpha * (1.0 - f) ** 1.7 + alpha * 0.12)
        sh = QRectF(rect.left() - grow, rect.top() - grow * 0.45 + dy * f,
                    rect.width() + 2 * grow, rect.height() + 2 * grow)
        p.setBrush(QColor(SHADOW_COLOR.red(), SHADOW_COLOR.green(),
                          SHADOW_COLOR.blue(), a))
        p.drawRoundedRect(sh, radius + grow * 0.5, radius + grow * 0.5)
    p.restore()


def _draw_orb_shadow(p, cx, cy, r, strength=1.0):
    """给白色光球垫一层柔和暗影：纯白桌面背景下也能看清球的轮廓。

    由两层组成：① 向下偏移的径向渐变柔影（半径约 1.42r，边缘渐隐）；
    ② 紧贴球体的接触影（1.07r），在白底上形成清晰的灰色描边感。
    必须在绘制白色球体**之前**调用；不改变调用方的 pen/brush/opacity。
    """
    if r <= 0.4 or strength <= 0.01:
        return
    try:
        p.save()
        p.setPen(Qt.NoPen)
        rad = r * 1.44
        rg = QRadialGradient(QPointF(cx, cy + r * 0.11), rad)
        base = int(96 * strength)
        rg.setColorAt(0.0, QColor(8, 12, 22, base))
        rg.setColorAt(0.44, QColor(8, 12, 22, base))
        rg.setColorAt(0.60, QColor(8, 12, 22, int(base * 0.82)))
        rg.setColorAt(0.74, QColor(8, 12, 22, int(base * 0.46)))
        rg.setColorAt(0.87, QColor(8, 12, 22, int(base * 0.17)))
        rg.setColorAt(1.0, QColor(8, 12, 22, 0))
        p.setBrush(QBrush(rg))
        p.drawEllipse(QPointF(cx, cy + r * 0.11), rad, rad)
        # 接触影：略向下偏移，露出一圈灰边
        p.setBrush(QColor(10, 14, 24, int(52 * strength)))
        p.drawEllipse(QPointF(cx, cy + r * 0.055), r * 1.075, r * 1.075)
        p.restore()
    except Exception:                                  # noqa: BLE001
        pass


def _draw_drop_shadow(p, x, y, r, st, ang_deg, strength=1.0):
    """给「水滴」垫整体阴影：把圆球 + 尖尾合成**一个连续轮廓**再整体投影。

    关键点：不是「圆球阴影 + 尾巴阴影」两段拼起来，而是先用 QPainterPath
    把圆和尾尖并集为一个完整水滴，再对整条路径统一偏移、统一做柔影，
    这样尾部与球体过渡处不会出现两截阴影、重叠发黑或错位。
    参数与水滴绘制一致：x,y 全局坐标；st 拉伸程度（0=圆球）；ang_deg 朝向角。
    必须在绘制白色水滴**之前**调用。
    """
    if r <= 0.4 or strength <= 0.01:
        return
    try:
        # 1) 在局部坐标系构造整颗水滴的单一连续路径
        body = QPainterPath()
        body.addEllipse(QPointF(0, 0), r, r)
        if st > 0.08:
            tail = QPainterPath()
            tail.addPolygon(QPolygonF([
                QPointF(-r * 0.55, -r * 0.62),
                QPointF(-r * (1.5 + 1.1 * st), 0.0),
                QPointF(-r * 0.55, r * 0.62)]))
            tail.closeSubpath()
            body = body.united(tail)
        p.save()
        # 2) 整颗水滴统一向左下偏移一点（屏幕方向），再施加水滴的旋转/拉伸
        p.translate(x + r * 0.045, y + r * 0.15)
        p.rotate(ang_deg)
        p.scale(1.0 + 0.60 * st, 1.0 - 0.30 * st)
        # 3) 沿同一个整体轮廓逐层描边做柔化，再整体填一层深色
        layers = ((0.40, 8), (0.32, 10), (0.24, 13), (0.16, 17), (0.08, 22))
        for wmul, alpha in layers:
            pen = QPen(QColor(8, 12, 22, int(alpha * strength)),
                       r * wmul * 2.0)
            pen.setJoinStyle(Qt.RoundJoin)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(body)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(8, 12, 22, int(58 * strength)))
        p.drawPath(body)
        p.restore()
    except Exception:                                  # noqa: BLE001
        pass


def _tray_icon_point():
    """估算 Windows 任务栏通知区域（托盘图标）的屏幕坐标。"""
    try:
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        u32.FindWindowW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        u32.FindWindowW.restype = ctypes.c_void_p
        hwnd = u32.FindWindowW("Shell_TrayWnd", None)
        if hwnd:
            rect = wintypes.RECT()
            u32.GetWindowRect.argtypes = [ctypes.c_void_p,
                                          ctypes.POINTER(wintypes.RECT)]
            u32.GetWindowRect.restype = ctypes.c_int
            if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
                w = rect.right - rect.left
                h = rect.bottom - rect.top
                if w >= h:          # 底部/顶部任务栏：通知区在右端（时钟左侧）
                    x = rect.right - int(h * 3.8)
                    y = (rect.top + rect.bottom) // 2
                else:               # 左/右侧竖向任务栏：通知区在底端
                    x = (rect.left + rect.right) // 2
                    y = rect.bottom - int(w * 3.8)
                return QPoint(int(x), int(y))
    except Exception:                                  # noqa: BLE001
        pass
    try:
        from PySide6.QtWidgets import QApplication
        scr = QApplication.primaryScreen().geometry()
        return QPoint(scr.right() - 170, scr.bottom() - 24)
    except Exception:                                  # noqa: BLE001
        return QPoint(1800, 1050)


class TrayFlightOverlay(QWidget):
    """全屏透明动画层：托盘收放时的「光球 ⇄ 水滴」切换与飞行。

    hide：中心光球 → 拉成水滴 → 弧形飞向任务栏托盘 → 缩入托盘消失
    show：托盘处冒出水滴 → 飞回显示器中心 → 变回光球（随后主窗口 rejoin 展开）
    """

    HIDE_MORPH_MS = 150
    HIDE_FLY_MS = 540
    HIDE_FADE_MS = 170
    SHOW_EMERGE_MS = 170
    SHOW_FLY_MS = 560
    SHOW_SETTLE_MS = 120

    def __init__(self, start_pt, end_pt, radius, mode, on_done=None):
        super().__init__(None)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
                            | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        try:
            from PySide6.QtWidgets import QApplication
            vg = QRect()
            for scr in QApplication.screens():
                vg = vg.united(scr.geometry())
        except Exception:                              # noqa: BLE001
            vg = QRect()
        if vg.isNull() or vg.width() < 10 or vg.height() < 10:
            vg = QRect(0, 0, 1920, 1080)
        self.setGeometry(vg)
        self._origin = QPointF(vg.topLeft())
        self._p0 = QPointF(start_pt)
        self._p1 = QPointF(end_pt)
        self._r = float(radius)
        self._mode = mode
        self._on_done = on_done
        self._t = 0.0
        self._done = False
        # 二次贝塞尔控制点：向路径上侧拱起，形成一条自然弧线
        sx, sy = self._p0.x(), self._p0.y()
        ex, ey = self._p1.x(), self._p1.y()
        dx, dy = ex - sx, ey - sy
        dist = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / dist, dx / dist
        if ny > 0:
            nx, ny = -nx, -ny
        off = dist * 0.16
        self._ctrl = QPointF((sx + ex) / 2.0 + nx * off,
                             (sy + ey) / 2.0 + ny * off)
        if mode == "hide":
            self._total = (self.HIDE_MORPH_MS + self.HIDE_FLY_MS
                           + self.HIDE_FADE_MS)
        else:
            self._total = (self.SHOW_EMERGE_MS + self.SHOW_FLY_MS
                           + self.SHOW_SETTLE_MS)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)

    def start(self):
        self.show()
        self._timer.start()
        self.update()

    def stop(self):
        """外部取消（真退出/重新打开）：停止并静默移除，不触发回调。"""
        self._done = True
        self._on_done = None
        try:
            self._timer.stop()
        except Exception:                              # noqa: BLE001
            pass
        try:
            self.hide()
            self.deleteLater()
        except Exception:                              # noqa: BLE001
            pass

    def _tick(self):
        if self._done:
            return
        self._t += 16.0
        self.update()
        if self._t >= self._total:
            self._finish()

    def _finish(self):
        if self._done:
            return
        self._done = True
        try:
            self._timer.stop()
            self.hide()
        except Exception:                              # noqa: BLE001
            pass
        cb = self._on_done
        self._on_done = None
        if cb is not None:
            QTimer.singleShot(0, cb)
        try:
            self.deleteLater()
        except Exception:                              # noqa: BLE001
            pass

    @staticmethod
    def _bez(p0, c, p1, t):
        u = 1.0 - t
        return QPointF(u * u * p0.x() + 2 * u * t * c.x() + t * t * p1.x(),
                       u * u * p0.y() + 2 * u * t * c.y() + t * t * p1.y())

    @staticmethod
    def _bez_tan(p0, c, p1, t):
        dx = 2 * (1.0 - t) * (c.x() - p0.x()) + 2.0 * t * (p1.x() - c.x())
        dy = 2 * (1.0 - t) * (c.y() - p0.y()) + 2.0 * t * (p1.y() - c.y())
        return dx, dy

    @staticmethod
    def _ease_out(t):
        t = _clamp(t)
        return 1.0 - (1.0 - t) ** 3

    def _frame(self):
        """当前帧状态：(pos, radius, stretch, alpha, angle_rad, ripple)。"""
        t = self._t
        p0, c, p1 = self._p0, self._ctrl, self._p1
        r = self._r
        if self._mode == "hide":
            if t < self.HIDE_MORPH_MS:
                k = _ease_in_out_cubic(_clamp(t / self.HIDE_MORPH_MS))
                pos = self._bez(p0, c, p1, 0.06 * k)
                dx, dy = self._bez_tan(p0, c, p1, 0.02)
                return pos, r, k * 0.92, 1.0, math.atan2(dy, dx), 0.0
            if t < self.HIDE_MORPH_MS + self.HIDE_FLY_MS:
                e = _clamp((t - self.HIDE_MORPH_MS) / self.HIDE_FLY_MS)
                ee = _ease_in_out_cubic(e)
                tt = 0.06 + 0.90 * ee
                pos = self._bez(p0, c, p1, tt)
                dx, dy = self._bez_tan(p0, c, p1, tt)
                st = 0.92 * (1.0 - 0.25 * math.sin(math.pi * e))
                rr = r * (1.0 - 0.30 * ee)
                return pos, rr, st, 1.0, math.atan2(dy, dx), 0.0
            e = _clamp((t - self.HIDE_MORPH_MS - self.HIDE_FLY_MS)
                       / self.HIDE_FADE_MS)
            ee = self._ease_out(e)
            pos = self._bez(p0, c, p1, 0.96 + 0.04 * ee)
            dx, dy = self._bez_tan(p0, c, p1, 0.98)
            rr = r * 0.70 * (1.0 - 0.85 * ee)
            return (pos, rr, max(0.0, 0.70 * (1.0 - ee)), 1.0 - ee,
                    math.atan2(dy, dx), ee)
        # show：托盘 → 屏幕中心
        if t < self.SHOW_EMERGE_MS:
            e = _clamp(t / self.SHOW_EMERGE_MS)
            ee = self._ease_out(e)
            dx, dy = self._bez_tan(p0, c, p1, 0.04)
            rr = r * (0.16 + 0.46 * ee)
            return p0, rr, 0.62 * ee, ee, math.atan2(dy, dx), 0.0
        if t < self.SHOW_EMERGE_MS + self.SHOW_FLY_MS:
            e = _clamp((t - self.SHOW_EMERGE_MS) / self.SHOW_FLY_MS)
            ee = _ease_in_out_cubic(e)
            tt = 0.04 + 0.92 * ee
            pos = self._bez(p0, c, p1, tt)
            dx, dy = self._bez_tan(p0, c, p1, tt)
            st = 0.62 * (1.0 - e) + 0.42 * math.sin(math.pi * e)
            rr = r * (0.62 + 0.38 * self._ease_out(e))
            return pos, rr, st, 1.0, math.atan2(dy, dx), 0.0
        e = _clamp((t - self.SHOW_EMERGE_MS - self.SHOW_FLY_MS)
                   / self.SHOW_SETTLE_MS)
        rr = r * (1.0 + 0.05 * math.sin(math.pi * e))
        return p1, rr, 0.0, 1.0, 0.0, 0.0

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        pos, rr, st, alpha, ang, ripple = self._frame()
        lx = pos.x() - self._origin.x()
        ly = pos.y() - self._origin.y()
        a = max(0.0, min(1.0, alpha))
        col = QColor(255, 255, 255)
        col.setAlpha(int(255 * a))
        if rr > 0.3 and a > 0.01:
            # 先画阴影：纯白桌面背景下白球/水滴也能看清轮廓
            _draw_drop_shadow(p, lx, ly, rr, st, math.degrees(ang), strength=a)
            p.save()
            p.translate(lx, ly)
            p.rotate(math.degrees(ang))
            p.scale(1.0 + 0.60 * st, 1.0 - 0.30 * st)
            if st > 0.08:
                tail = QPolygonF([QPointF(-rr * 0.55, -rr * 0.62),
                                  QPointF(-rr * (1.5 + 1.1 * st), 0.0),
                                  QPointF(-rr * 0.55, rr * 0.62)])
                p.setPen(Qt.NoPen)
                p.setBrush(col)
                p.drawPolygon(tail)
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(0, 0), rr, rr)
            p.restore()
        if ripple > 0.01:
            # 收进托盘时在托盘位置荡开一圈小涟漪
            tx = self._p1.x() - self._origin.x()
            ty = self._p1.y() - self._origin.y()
            rad = self._r * (0.35 + 1.25 * ripple)
            pen = QPen(QColor(255, 255, 255, int(150 * (1.0 - ripple))),
                       max(1.5, self._r * 0.055))
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(tx, ty), rad, rad)
        p.end()


class MainRing(QWidget):
    # DISM++ 式清理扫描：后台线程只发信号，主线程才碰界面。
    _cln_scanned = Signal(object)             # 单条规则扫完
    _cln_fast_done = Signal(object, object)   # 快条目扫完（慢条目可能还在跑）
    _cln_scan_done = Signal(object, object)   # 整轮结束
    _cln_scan_note = Signal(str, str)         # (rule_key, 正在扫描的路径)
    _cln_clean_note = Signal(str)             # 清理进度文案
    _cln_clean_done = Signal(object)          # 清理结束（主线程负责重扫）
    # 软件卸载刷新 / 内存优化：后台线程只发信号，主线程更新界面与提示
    _apps_done = Signal(object, str)          # (apps 或 None, 错误文案)
    _mem_opt_progress = Signal(str)
    _mem_opt_done = Signal(object)
    # 单实例通知：第二次启动 exe 时由后台监听线程触发，主线程走托盘恢复动画
    _show_requested = Signal()
    # 通用跨线程 UI 调度：后台线程只 emit 回调，主线程队列里执行（不直接碰 QWidget）
    _ui_call = Signal(object)

    def __init__(self, screen_size=None, animate=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Yuhub")
        from PySide6.QtWidgets import QApplication as _QA
        if screen_size:
            sw, sh = int(screen_size[0]), int(screen_size[1])
        else:
            scr = _QA.primaryScreen().availableGeometry()
            sw, sh = scr.width(), scr.height()
        ww, wh = int(sw * 0.56), int(sh * 0.64)
        self._S = min(ww, wh)
        self._cx = ww / 2.0
        self._cy = wh / 2.0
        self.setFixedSize(ww, wh)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        try:
            if screen_size:
                self.move(int((sw - ww) / 2), int((sh - wh) / 2))
            else:
                scr = _QA.primaryScreen().availableGeometry()
                self.move(scr.x() + (scr.width() - ww) // 2,
                          scr.y() + (scr.height() - wh) // 2)
        except Exception:                              # noqa: BLE001
            pass
        self._hover = -1
        self._mouse_pos = None       # 页面内鼠标逻辑坐标（用于卡片 hover/press 反馈）
        self._mouse_down = False
        self._press_rect = None      # 当前按下的命中矩形（press 视觉反馈）
        self._close_hover = False    # 页面关闭按钮 hover 态
        self._press_timer = QTimer(self)
        self._press_timer.setSingleShot(True)
        self._press_timer.timeout.connect(self._clear_press)
        self.setMouseTracking(True)
        self._close_btn = None
        self._drag = None
        self._center_close = None
        self._close_hold = False
        self._close_hold_ms = 0.0
        self._exit_t = 0.0
        self._exit_to_tray = False
        self._exit_flight_started = False
        self._flight = None
        self._flight_mode = None
        self._return_from = None
        self._return_t = 0.0
        self._rc_from = (0, 0)
        self._rc_to = (0, 0)
        self._rc_t = 0.0
        self._pending_ball = None
        self._toast = ""
        self._toast_until = 0
        self._about = False
        self._accel_proc = None
        self._tier = None
        # 全局昵称（默认电脑名）：局域网发现/中继初始化就要读它，必须最先就绪。
        # ⚠️ 曾放在 LanPeers 初始化之后 → AttributeError 被 except 吞掉 →
        # _lan_disc 恒为 None：成员列表里永远只有"我"，没有局域网用户。
        import platform as _pf
        self._nickname = (os.environ.get("COMPUTERNAME") or _pf.node() or "我").strip()

        self._base_angle = [k * (360.0 / N) for k in range(N)]
        self._delay_ms = [0, 550, 300, 550, 0, 550, 300, 550]

        self._icon_imgs = []       # 图标改为程序化矢量绘制，无需素材文件

        # 实时统计（首页心电图）——先预填随机游走保证波形立即可见，
        # 真实采样由 LiveMonitor 后台线程随后覆盖/追加。
        self._hist = {}
        self._cur = {"cpu": 0.0, "gpu": 0.0, "mem": 0.0,
                     "disk_used": 0.62, "disk_total": 512.0 * 1024 ** 3,
                     "disk_drive": "C:"}
        random.seed(7)
        for k in ("cpu", "gpu", "mem"):
            v = 0.42
            arr = []
            for _ in range(80):
                v = min(0.92, max(0.08, v + random.uniform(-0.09, 0.09)))
                arr.append(v)
            self._hist[k] = deque(arr, maxlen=80)
            self._cur[k] = arr[-1]
        self._home_scroll = 0.0
        self._home_detail = None
        self._avatar_img = None
        try:
            import os as _os
            _ap = _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"), "Yuhub", "avatar.png")
            if _os.path.isfile(_ap):
                _ai = QImage(_ap)
                if not _ai.isNull():
                    self._avatar_img = _ai
        except Exception:                              # noqa: BLE001
            pass
        self._home_cards = []
        self._home_opts = []
        self._home_back = None
        self._home_content = None
        # 后台托盘运行：开关持久化；_quitting 区分「真退出」与「关闭到托盘」
        self._bg_enabled = _load_bg_enabled()
        self._tray = None
        self._tray_menu = None
        self._tray_hint_shown = False
        self._quitting = False
        # 首页选项开关：_opt_on 是目标状态（从真实接口同步，不再写死），
        # _opt_anim 是 0~1 的滑动进度（做开关动画用）。
        self._opt_on = [False] * len(HOME_OPTIONS)
        self._opt_anim = [0.0] * len(HOME_OPTIONS)
        # 老版本把自启写在 Run 键里（提权 exe 会被系统静默跳过）→ 自动迁移成计划任务
        try:
            import autostart
            autostart.migrate_legacy()
        except Exception:                              # noqa: BLE001
            pass
        self._sync_opt_states(instant=True)
        self._build_tray()
        # 单实例恢复通知：重复双击 exe 时不再由外部 ShowWindow 硬拉窗口，
        # 而是走 restore_from_tray() 的「托盘水滴 → 光球 → 展开」动画。
        self._show_event_handle = None
        try:
            self._show_requested.connect(self.restore_from_tray,
                                         Qt.QueuedConnection)
            import single_events
            self._show_event_handle = single_events.start_show_listener(
                self._show_requested.emit)
        except Exception:                              # noqa: BLE001
            pass
        # 软件卸载页：进入页面后由后台 scan_apps 填充（不再预放假数据）
        self._apps = []
        self._apps_loaded = False
        self._apps_scanning = False
        self._apps_status = "正在读取软件列表…"
        self._uninst_scroll = 0.0
        self._uninst_scroll_max = 0.0
        self._uninst_content = None
        self._uninst_btns = []
        self._uninst_query = ""
        self._uninst_search = None
        self._uninst_refresh = None
        self._confirm_idx = None       # 待确认卸载的软件下标
        self._confirm_btns = None
        # C盘清理页：DISM++ 式规则 + 真实扫描进度
        self._cln = self._build_clean_list()
        self._cln_scanner = None
        self._cln_scan_started = False
        self._cln_scanning = False
        self._cln_scanned_count = 0
        self._cln_total_rules = len(self._cln)
        self._cln_scan_t0 = 0.0
        self._cln_status = "尚未扫描"
        self._cln_last_note = ""
        self._cln_last_note_ts = 0.0
        self._cln_rescan_btn = None
        self._cln_sel_all_btn = None
        self._cln_sel_safe_btn = None
        self._cln_sel_mode = None       # None / "all" / "safe"：扫描中点了选择按钮
        for sig, slot in ((self._cln_scanned, self._on_cln_rule_scanned),
                          (self._cln_fast_done, self._on_cln_fast_done),
                          (self._cln_scan_done, self._on_cln_scan_done),
                          (self._cln_scan_note, self._on_cln_scan_note),
                          (self._cln_clean_note, self._on_cln_clean_note),
                          (self._cln_clean_done, self._on_cln_clean_done),
                          (self._apps_done, self._on_apps_done),
                          (self._mem_opt_progress, self._on_mem_opt_progress),
                          (self._mem_opt_done, self._on_mem_opt_done)):
            sig.connect(slot)
        # 后台线程发起的界面更新统一排队到主线程（Queued 保证跨线程安全）
        self._ui_call.connect(self._invoke_ui, Qt.QueuedConnection)
        self._cln_scroll = 0.0
        self._cln_scroll_max = 0.0
        self._cln_btns = []
        self._cln_checks = []
        self._cln_content = None
        self._cln_list = None
        self._clean_confirm = False
        self._clean_confirm_btns = None
        # 内存优化页（进程占用，占位数据）
        self._mem_procs = [
            ("Google Chrome", 2148), ("Steam", 1360), ("WeChat 微信", 912),
            ("QQ", 764), ("Visual Studio Code", 688), ("Discord", 542),
            ("explorer.exe", 386), ("Teams", 331), ("Photoshop", 298),
            ("Spotify", 214),
        ]
        self._mem_scroll = 0.0
        self._mem_scroll_max = 0.0
        self._mem_btns = []
        self._mem_content = None
        self._mem_optimizing = False
        self._mem_opt_status = "点击「立即优化」回收闲置内存（不会结束任何程序）"
        self._mem_opt_last_ts = 0.0
        # 多线程下载页：**不预填**任何记录，每次启动都是空的（用户要求重置）
        self._dl_tasks = []
        self._dl_clear = None
        self._dl_scroll = 0.0
        self._dl_scroll_max = 0.0
        self._dl_btns = []
        self._dl_cancel_btns = []
        self._dl_content = None
        self._dl_input_rect = None
        self._dl_dir = _load_dl_dir()      # 下载保存位置（可自选，持久化）
        self._dl_dir_btn = None
        self._dl_dir_rect = None
        # 网络加速页（GitHub + Steam 直连 hosts 引擎，状态/节点来自 status.json）
        self._accel_targets = _load_accel_targets()   # {"github": bool, "steam": bool}
        self._accel_target_btns = {}
        self._accel_on = False
        self._accel_status = {}
        self._accel_nodes = []
        self._accel_last_poll = 0.0
        self._accel_recover_checked = False
        self._accel_scroll = 0.0
        self._accel_scroll_max = 0.0
        self._accel_content = None
        self._accel_toggle = None
        self._accel_retest_btn = None
        # 异地联机页（成员列表）
        self._lan_on = False
        self._lan_joining = False      # 正在后台加入（防重复点击同时起两个内核）
        self._lan_seq = 0              # 加入请求代号：退出/重开时作废旧回调
        self._lan_ip = "10.144.0.3"
        self._lan_members = []          # 真实成员由联机内核填充
        self._lan_netname = ""
        self._lan_pwd_val = ""
        self._lan_net = None
        self._lan_pwd = None
        self._lan_chat_btn = None
        self._lan_gen = None
        self._lan_log = []
        self._lan_node = "auto"       # 兼容旧字段（单节点 key）
        self._lan_nodes = set()       # 多选中继（空 = 自动：全部公共节点）
        self._lan_node_btn = None
        self._lan_port_val = 25565     # 游戏直连端口（0=纯IP）
        self._lan_port_btn = None
        self._lan_tracker = None
        self._lan_beacon = None
        self._lan_disc = None
        self._lan_peers = []           # 局域网发现到的成员
        self._relay_peers = {}         # 经朋友转发（他人局域网）的成员
        self._unread = 0               # 虚拟房间未读聊天数（红点）
        self._active_badges = []
        self._room_files = []          # 新成员同步到的房间文件（仍存在的）
        self._room_files_src = ("", 0)
        self._lan_member_view = []
        self._watch_client = None
        self._watch_on = False
        self._watch_img = None

        self._lan_feed = None
        self._lan_menu = None          # None/"node"/"port" 下拉展开
        self._lan_menu_items = []
        self._lan_member_copy = []
        self._lan_member_view = []
        from PySide6.QtCore import QTimer as _QT
        self._lan_timer = _QT(self)
        self._lan_timer.setInterval(500)
        self._lan_timer.timeout.connect(self._refresh_members)
        self._lan_timer.start()
        # 聊天：收线程 → inbox → 主线程 300ms 取走（Qt 不能在子线程直接改界面）
        self._chat_timer = _QT(self)
        self._chat_timer.setInterval(300)
        self._chat_timer.timeout.connect(self._drain_chat)
        self._chat_timer.start()
        # 局域网发现（同 Wi-Fi 的 Yuhub 用户；不依赖异地联机）
        try:
            from lan_peer import LanPeers
            _lip = ""
            try:
                import screenshare as _ss2
                _lip = _ss2.primary_lan_ip() or ""
            except Exception:                      # noqa: BLE001
                pass
            def _on_lan():
                try:
                    self._lan_peers = self._lan_disc.snapshot() if self._lan_disc else []
                except Exception:                  # noqa: BLE001
                    self._lan_peers = []
                self.update()
            self._lan_disc = LanPeers(my_ip=_lip, nick=(self._nickname or "Yuhub"),
                                          ss_port=0, on_change=_on_lan)
            self._lan_disc.start(_lip)
        except Exception:                          # noqa: BLE001
            self._lan_disc = None
        # 跨网络转发层（经朋友电脑中转聊天/成员公告）
        try:
            from relay import Relay
            _rip = _lip
            self._relay = Relay(my_ip=_rip, nick=(self._nickname or "我"),
                                on_msg=self._relay_msg)
            self._relay.start()
        except Exception:                          # noqa: BLE001
            self._relay = None
        self._node_timer = _QT(self)
        self._node_timer.setInterval(5000)     # 节点菜单打开时每 5s 测一次延迟
        self._node_timer.timeout.connect(self._probe_nodes)
        self._lan_drawer = None
        self._lan_drawer_close = None
        self._lan_scroll = 0.0
        self._lan_scroll_max = 0.0
        self._lan_content = None
        self._lan_toggle = None
        # 屏幕共享页（附近设备列表）
        self._share_on = False
        self._share_quality = 0
        self._share_token = ""
        self._share_full = None
        self._share_start_btn = None
        self._share_stop_btn = None
        self._share_q_btn = None
        self._watch_host = None
        self._watch_on = False
        self._share_chat_open = False
        self._chat_open_btn = None
        self._share_drawer = None
        # 虚拟房间端口：必须用 screenshare.DEFAULT_PORT（45890），绝不能是
        # 11010——那是 EasyTier 的固定监听口，先开共享会把它占死（见
        # _reserved_share_ports 注释）。
        self._share_port = str(_share_default_port())
        # 异步开房：避免在 UI 线程同步做 H264 初始化/多次端口绑定（实测卡 ~1-4s）
        self._share_opening = False      # 正在后台准备引擎
        self._share_prepared = None      # 后台准备结果（None=未完成）
        self._share_open_seq = 0         # 每次开房自增，防止旧线程结果串到新一次
        self._share_finish_mode = "open"  # open=开房 / quality=切清晰度后重建
        # 抓屏+编码放到后台线程；主线程只 push，避免拖垮 UI 动画
        self._share_cap_thread = None
        self._share_cap_stop = None       # threading.Event
        self._share_frame_q = None        # collections.deque[(packets, w, h, QImage)]
        self._share_q_lock = None
        self._share_fps = 0.0             # 后台实测帧率（诊断用）
        self._share_target = 0            # 0=整个桌面（Desktop）
        self._share_hwnd = 0              # 0=桌面，其它=窗口句柄
        self._share_windows = []
        self._win_loading = False
        self._win_last_ts = 0.0        # 上次扫描窗口的时间戳（节流，防止每帧起线程）
        self._win_gen = 0              # 扫描代次，防止旧线程结果覆盖刷新后的新结果
        self._content_refresh = None
        self._content_btns = []
        self._is_fullscreen = False
        self._copy_port = None
        self._share_q_menu = False
        self._share_q_items = []
        self._drawer_btns = {}
        self._drawer_rect = None
        self._drawer_close = None
        self._disk_add = None
        self._disk_dl_btns = []
        self._share_peers = []
        self._share_scroll = 0.0
        self._share_scroll_max = 0.0
        self._share_content = None
        self._share_toggle = None
        self._share_btns = []
        self._share_member_view = []       # 成员浮层：(ip, ss端口, token, 名字, 点击区)
        # 通用文本输入（昵称已在 __init__ 开头初始化，供网络模块使用）
        self._input_active = None       # "nick" | "room" | "chat"
        self._input_buf = ""
        self._input_sel_all = False     # Ctrl+A 全选态（下一次输入会替换整段）
        # 屏幕共享页：聊天消息 / 临时云盘
        self._chat_msgs = []            # 真实聊天由 room_chat 填充
        self._chat = None
        self._chat_inbox = []
        self._disk_srv = None          # lan_share 临时云盘服务端
        try:
            self._disk_clear_session()  # 每次启动清掉上次的云盘记录（关软件即清）
        except Exception:                              # noqa: BLE001
            pass
        try:
            # 房间记录：上次关软件后房间已无人 → 全部不保留
            import glob as _g
            import os as _os
            import json as _json
            _rd = _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"), "Yuhub", "rooms")
            for _f in _g.glob(_os.path.join(_rd, "*.json")):
                try:
                    with open(_f, "r", encoding="utf-8") as _fh:
                        _rec = _json.load(_fh)
                    _rec["files_available"] = False
                    for _e in (_rec.get("files") or []):
                        if isinstance(_e, dict):
                            _e.pop("path", None)
                    with open(_f, "w", encoding="utf-8") as _fh:
                        _json.dump(_rec, _fh, ensure_ascii=False)
                except Exception:                      # noqa: BLE001
                    pass
        except Exception:                              # noqa: BLE001
            pass
        self._disk_member = None       # 正在查看的成员云盘 (ip, port, tk, name)
        self._disk_member_files = []
        self._disk_member_btns = []
        self._disk_member_dl = []
        self._chat_input = None
        self._chat_member_btn = None
        self._disk_files = []           # 真实文件由临时云盘填充
        self._disk_btns = []
        self._disk_drop = None
        self._disk_cancel_btns = []
        self._chat_icon_share = None
        self._chat_icon_member = None
        # 异地联机：房间号 / 端口
        self._room_code = ""
        self._lan_port = "11010"
        self._lan_room_input = None
        self._lan_copy_btn = None
        self._lan_join_btn = None
        self._load_apps_async()
        # 静态硬件信息（详情页用）
        self._cpu_model, self._cpu_vendor, self._cpu_mhz = self._read_cpu()
        _gs = self._read_gpu_static()
        self._gpu = {"name": _gs["name"], "vram_mb": _gs["vram_mb"],
                     "clock": None, "temp": None}
        self._mem_total = 0.0
        self._mon = None

        self._state = "intro"
        self._intro_t = 0.0
        self._clock = 0.0
        self._st_t0 = 0.0
        self._sel = -1
        self._close_rect = None
        self._card_rects = []
        self._coll_from = []

        self._animate = animate
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        if animate:
            self._timer.start(16)
        # ---- 自动更新（对齐 1.1.9：启动 2.5s 后静默检查 + 每 30 分钟复查）----
        self._update_busy = False
        self._updater_thread = None
        self._update_pending = None          # 托盘隐藏时挂起的新版本提示
        self._dl_cancel = None
        self._upd_result = None
        self._update_last_prompted = None    # 自动检查已提示过的 tag（防重复打扰）
        self._update_check_source = None     # startup / periodic / manual
        self._upd_manual_result = None
        self._upd_manual_err = ""
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(30 * 60 * 1000)   # 30 分钟
        self._update_timer.timeout.connect(self._on_periodic_update_tick)
        self._update_timer.start()
        QTimer.singleShot(2500, self._check_update_silent)
        # 放在最后启动：确保 _state 等已就绪，采样回调 update 不会打到半成品
        self._start_monitor()

    def _read_cpu(self):
        name, mhz = "", None
        try:
            import winreg
            k = winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            name = str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
            try:
                mhz = int(winreg.QueryValueEx(k, "~MHz")[0])
            except OSError:
                mhz = None
        except Exception:                                  # noqa: BLE001
            pass
        up = name.upper()
        vendor = "Intel" if "INTEL" in up else ("AMD" if "AMD" in up else "")
        return name, vendor, mhz

    def _read_gpu_static(self):
        """从注册表读显卡名/显存（快，不依赖采样线程）。"""
        try:
            from hardware import _reg_gpus
            gpus = _reg_gpus()
            if gpus:
                name, mem, _drv = gpus[0]
                return {"name": name, "vram_mb": (mem // 1024 // 1024) if mem else None}
        except Exception:                                  # noqa: BLE001
            pass
        return {"name": "", "vram_mb": None}

    def _load_apps_async(self, force=False):
        """后台扫描已安装程序；结果通过 _apps_done 信号回主线程。

        force=True：手动「刷新」时绕过预热缓存，真的重新 scan_apps()。
        以前从后台线程直接改状态/调 update()（Qt 跨线程），而且无论怎么刷
        都拿 warmup 里的旧结果，刷完也没有任何提示 —— 用户点了不知道有没有生效。
        """
        if getattr(self, "_apps_scanning", False):
            return
        self._apps_scanning = True
        import threading

        def work():
            try:
                apps = None
                if not force:
                    try:
                        import warmup                  # 加载动画期间的预热结果
                        apps = warmup.STATE.get("apps")
                    except Exception:                  # noqa: BLE001
                        apps = None
                if not apps:
                    from uninstaller import scan_apps
                    apps = scan_apps()
                self._apps_done.emit(apps, "")
            except Exception as exc:                   # noqa: BLE001
                self._apps_done.emit(None, str(exc))

        threading.Thread(target=work, name="YuhubScanApps",
                         daemon=True).start()

    def _on_apps_done(self, apps, err):
        """主线程：接住扫描结果，更新列表并给出明确的完成/失败提示。"""
        self._apps_scanning = False
        self._apps_loaded = True
        if err:
            self._apps_status = "刷新失败：%s" % err
            self._set_toast("刷新软件列表失败：%s" % err)
            self.update()
            return
        if apps:
            self._apps = [
                {"name": a.name, "version": a.version,
                 "publisher": a.publisher, "size": a.size_text,
                 "removable": bool(a.removable) and not _is_protected(a), "obj": a,
                 "icon_path": a.display_icon or _app_exe(a)} for a in apps]
            self._apps_status = "列表已更新：共 %d 个软件（%s）" % (
                len(self._apps), time.strftime("%H:%M:%S"))
            self._set_toast("软件列表已刷新，共 %d 个软件" % len(self._apps))
        else:
            self._apps = []
            self._apps_status = "未检测到已安装软件（%s）" % time.strftime("%H:%M:%S")
            self._set_toast("未检测到可卸载的软件")
        self._uninst_scroll = 0.0
        self.update()

    def _build_clean_list(self):
        """C盘清理规则列表（DISM++ Data.xml 口径）。

        ⚠️ 不再拿启动预热的旧结果/模拟数字预填：进入页面一律从 0 开始，
        由 CleanerScanner 逐条真实扫描并把进度/路径推到界面。这样用户看到的
        每一步都是本次真扫出来的，而不是"瞬间蹦出一个总数"。
        """
        out = []
        try:
            from cleaner import build_rules
            for ru in build_rules():
                # 扫描状态复位：复用同一个 rule 对象时尤其重要
                ru.size = 0
                ru.file_count = 0
                ru.scanned = False
                ru.available = False
                ru.partial = False
                out.append({"name": ru.name, "desc": ru.desc,
                            "group": ru.group, "warning": ru.warning,
                            "level": int(ru.level),
                            "bytes": 0, "files": 0, "partial": False,
                            "available": False, "scanned": False,
                            # 默认只勾"安全项"：非高风险且无副作用 warning。
                            # 其余留给用户显式点「全选」或单独勾选。
                            "on": (not ru.risky) and not bool(ru.warning),
                            "risky": ru.risky, "rule": ru})
        except Exception:                                  # noqa: BLE001
            pass
        return out

    # ---------------- 数据 ----------------
    def _start_monitor(self):
        """后台线程采样 CPU/内存/GPU/磁盘，更新首页心电图。失败静默。"""
        try:
            from live_monitor import LiveMonitor
            self._mon = LiveMonitor(interval=1.0, drive="C:\\")
            self._mon.sample.connect(self._on_sample)
            self._mon.start()
        except Exception:                                  # noqa: BLE001
            self._mon = None

    def _on_sample(self, payload):
        try:
            cpu = payload.get("cpu", {}).get("percent")
            if cpu is not None:
                self._hist["cpu"].append(min(1.0, max(0.0, cpu / 100.0)))
                self._cur["cpu"] = cpu / 100.0
            mem = payload.get("mem")
            if mem and mem.get("percent") is not None:
                self._hist["mem"].append(min(1.0, max(0.0, mem["percent"] / 100.0)))
                self._cur["mem"] = mem["percent"] / 100.0
                if mem.get("total_bytes"):
                    self._mem_total = float(mem["total_bytes"])
            gpu = payload.get("gpu")
            if gpu and gpu.get("util") is not None:
                self._hist["gpu"].append(min(1.0, max(0.0, float(gpu["util"]) / 100.0)))
                self._cur["gpu"] = float(gpu["util"]) / 100.0
            if gpu:
                if gpu.get("gpu_name"):
                    self._gpu["name"] = gpu["gpu_name"]
                if gpu.get("mem_total_mb"):
                    self._gpu["vram_mb"] = gpu["mem_total_mb"]
                if gpu.get("clock_sm_mhz"):
                    self._gpu["clock"] = gpu["clock_sm_mhz"]
                if gpu.get("temp") is not None:
                    self._gpu["temp"] = gpu["temp"]
            disk = payload.get("disk")
            if disk and disk.get("total_bytes"):
                self._cur["disk_total"] = float(disk["total_bytes"])
                self._cur["disk_used"] = 1.0 - float(disk["free_bytes"]) / float(disk["total_bytes"])
                self._cur["disk_drive"] = disk.get("drive", "C:")
            self.update()
        except Exception:                                  # noqa: BLE001
            pass

    def _icon_idx(self):
        if not self._icon_imgs or self._icon_imgs[0] is None:
            return 0
        n = len(self._icon_imgs[0])
        # 页面/收回阶段图标保持定格末帧
        if self._state in ("page", "close_morph", "close_shrink"):
            return n - 1
        t0 = SPLIT_MS + ZOOM_MS
        if self._intro_t < t0:
            return 0
        t = min(1.0, (self._intro_t - t0) / float(ICON_PLAY_MS))
        return int(t * (n - 1))

    # ---------------- 时间轴 ----------------
    def _tick(self):
        self._clock += 16
        if self._state == "exit":
            self._exit_t += 16
            self.update()
            if self._exit_to_tray:
                # 长按关闭 + 后台模式：环聚拢成中心光球 → 全屏飞行层拉成水滴飞向托盘
                if (not self._exit_flight_started
                        and self._exit_t >= EXIT_FLY_MS + EXIT_BALL_HOLD_MS):
                    self._launch_exit_flight()
                elif self._exit_t >= EXIT_MS and not self._exit_flight_started:
                    self._finish_exit_action()
                return
            if self._exit_t >= EXIT_MS:
                # 关闭后台运行：沿用原回收缩淡出后真退出
                self._finish_exit_action()
            return
        if self._close_hold:
            self._close_hold_ms += 16
            self.update()
            if self._close_hold_ms >= 1000:
                self._start_exit()
                return
        if self._state in ("intro", "rejoin"):
            self._intro_t += 16
            # 放大完成后再播完图标动画（2.5s）才进入 ring，避免停在图标首帧
            if self._intro_t >= SPLIT_MS + ZOOM_MS + ICON_PLAY_MS:
                self._state = "ring"
                pi = self._pending_ball
                self._pending_ball = None
                if pi is not None:
                    self.click_partition(pi)
        elif self._state == "collapse":
            if self._clock - self._st_t0 >= COLLAPSE_MS:
                self._state = "morph"
                self._st_t0 = self._clock
        elif self._state == "morph":
            if self._clock - self._st_t0 >= MORPH_MS:
                self._state = "page"
        elif self._state == "close_morph":
            if self._clock - self._st_t0 >= self._c_morph:
                self._state = "close_shrink"
                self._st_t0 = self._clock
        elif self._state == "close_shrink":
            if self._clock - self._st_t0 >= self._c_shrink:
                # 光球此刻在窗口中心；若窗口被拖离屏幕中心，先平滑把窗口移回屏幕正中
                from PySide6.QtWidgets import QApplication as _QA
                scr = _QA.primaryScreen().availableGeometry()
                tx = scr.x() + (scr.width() - self.width()) // 2
                ty = scr.y() + (scr.height() - self.height()) // 2
                if abs(self.x() - tx) > 4 or abs(self.y() - ty) > 4:
                    self._rc_from = (self.x(), self.y())
                    self._rc_to = (tx, ty)
                    self._rc_t = 0.0
                    self._state = "recenter"
                else:
                    self._state = "ring"
                    self._intro_t = SPLIT_MS + ZOOM_MS + ICON_PLAY_MS
        elif self._state == "recenter":
            self._rc_t += 16
            k = _ease_in_out_cubic(_clamp(self._rc_t / self._c_rec))
            fx, fy = self._rc_from
            tx, ty = self._rc_to
            nx = int(fx + (tx - fx) * k)
            ny = int(fy + (ty - fy) * k)
            if nx != self.x() or ny != self.y():
                self.move(nx, ny)
            if self._rc_t >= self._c_rec:
                self.move(self._rc_to[0], self._rc_to[1])
                self._state = "ring"
                self._intro_t = SPLIT_MS + ZOOM_MS + ICON_PLAY_MS
        elif self._state == "return":
            self._return_t += 16
            if self._return_t >= RETURN_MS:
                self._state = "ring"
                self._intro_t = SPLIT_MS + ZOOM_MS + ICON_PLAY_MS
        # 加速状态后台轮询：回到环形菜单后也能实时反映引擎是否仍在运行
        # （指示灯依赖 _accel_status / _accel_on，不能只在加速页里刷新）
        if getattr(self, "_accel_on", False) or getattr(self, "_accel_proc", None) is not None:
            try:
                self._accel_poll_status()
            except Exception:                              # noqa: BLE001
                pass
        # 异步开房：后台引擎准备完成后，在主线程收尾（QWidget / QTimer 有线程亲和）
        if self._share_opening and self._share_prepared is not None:
            res = self._share_prepared
            self._share_prepared = None
            if res.get("seq") == self._share_open_seq:
                self._finish_share_open(res)
        # 首页开关滑动动画：朝 _opt_on 目标状态逼近
        for _k in HOME_TOGGLE_ROWS:
            _tgt = 1.0 if self._opt_on[_k] else 0.0
            _cur = self._opt_anim[_k]
            if _cur != _tgt:
                _cur += (_tgt - _cur) * 0.28
                if abs(_tgt - _cur) < 0.02:
                    _cur = _tgt
                self._opt_anim[_k] = _cur
        self.update()

    def set_elapsed(self, ms):
        while self._clock < ms:
            self._tick()

    # ---------------- 交互 ----------------
    def click_partition(self, i):
        if self._state != "ring":
            return
        self._sel = i
        if i == 0:
            # 进入首页前同步真实开关状态（SAC / 开机自启），开关一进来就是对的
            self._sync_opt_states(instant=True)
        if i == 5:
            self._unread = 0
        self._st_t0 = self._clock
        self._coll_from = self._ring_balls()
        self._state = "collapse"

    def close_page(self):
        if self._state not in ("page", "morph"):
            return
        # 关闭总时长 1.0s~2.0s：按"窗口中心 ↔ 屏幕中心"的距离比例映射（越远越慢）
        try:
            import math as _m
            from PySide6.QtWidgets import QApplication as _QA
            scr = _QA.primaryScreen().availableGeometry()
            cx = scr.x() + scr.width() / 2.0
            cy = scr.y() + scr.height() / 2.0
            g = self.geometry()
            d = _m.hypot(g.center().x() - cx, g.center().y() - cy)
            maxd = _m.hypot(scr.width() / 2.0, scr.height() / 2.0) or 1.0
            k = min(1.0, d / maxd)
        except Exception:                              # noqa: BLE001
            k = 0.0
        total = 1000.0 + 1000.0 * k                    # 1.0s（居中）~ 2.0s（拖到屏幕边角）
        rec = 0.0 if k < 0.01 else min(800.0, 120.0 + 680.0 * k)
        rest = max(200.0, total - rec)
        self._c_morph = rest * 0.62                    # 页面→球
        self._c_shrink = rest * 0.38                   # 球收缩
        self._c_rec = max(1.0, rec)                    # 窗口挪回中心
        self._st_t0 = self._clock
        self._state = "close_morph"

    def _page_hits(self):
        """当前页面可点区域（按钮/选项/卡/搜索/开关），用于 hover 手型。"""
        if self._state != "page":
            return []
        sel = self._sel
        hits = []
        if sel == 0:
            hits += [r for _, r in getattr(self, "_home_cards", [])]
            hits += [r for _, r in getattr(self, "_home_opts", [])]
            if getattr(self, "_home_back", None) is not None:
                hits.append(self._home_back)
        elif sel == 1:
            hits += list(getattr(self, "_cln_btns", []))
            hits += [r for _, r in getattr(self, "_cln_checks", [])]
            for r in (getattr(self, "_cln_rescan_btn", None),
                      getattr(self, "_cln_sel_all_btn", None),
                      getattr(self, "_cln_sel_safe_btn", None)):
                if r is not None:
                    hits.append(r)
            if getattr(self, "_clean_confirm_btns", None):
                hits += list(self._clean_confirm_btns)
        elif sel == 2:
            hits += list(getattr(self, "_mem_btns", []))
        elif sel == 3:
            hits += list(getattr(self, "_uninst_btns", []))
            for r in (getattr(self, "_uninst_search", None),
                      getattr(self, "_uninst_refresh", None)):
                if r is not None:
                    hits.append(r)
            if getattr(self, "_confirm_btns", None):
                hits += list(self._confirm_btns)
        elif sel == 4:
            hits += list(getattr(self, "_dl_btns", []))
            hits += [r for _, r in getattr(self, "_dl_cancel_btns", [])]
            if getattr(self, "_dl_input_rect", None) is not None:
                hits.append(self._dl_input_rect)
            if getattr(self, "_dl_clear", None) is not None:
                hits.append(self._dl_clear)
            if getattr(self, "_dl_dir_btn", None) is not None:
                hits.append(self._dl_dir_btn)
        elif sel == 5:
            for r in (getattr(self, "_share_start_btn", None),
                      getattr(self, "_share_q_btn", None),
                      getattr(self, "_share_full", None),
                      getattr(self, "_watch_host", None),
                      getattr(self, "_chat_input", None),
                      getattr(self, "_chat_send", None),
                      getattr(self, "_drawer_close", None),
                      getattr(self, "_disk_add", None),
                      getattr(self, "_copy_port", None),
                      getattr(self, "_content_refresh", None)):
                if r is not None:
                    hits.append(r)
            hits += [it for _, it in getattr(self, "_share_q_items", [])]
            hits += list(getattr(self, "_drawer_btns", {}).values())
            hits += [r for _, r in getattr(self, "_disk_dl_btns", [])]
            hits += [r for _, r in getattr(self, "_content_btns", [])]
            hits += list(getattr(self, "_disk_member_btns", []))
            hits += list(getattr(self, "_disk_member_dl", []))
        elif sel == 6:
            for r in (getattr(self, "_lan_toggle", None),
                      getattr(self, "_lan_room_input", None),
                      getattr(self, "_lan_join_btn", None),
                      getattr(self, "_lan_copy_btn", None),
                      getattr(self, "_lan_pwd", None),
                      getattr(self, "_lan_gen", None),
                      getattr(self, "_lan_node_btn", None),
                      getattr(self, "_lan_port_btn", None)):
                if r is not None:
                    hits.append(r)
            # 局域网成员列表的复制按钮（原来误写成第二个 elif sel==6，永不生效）
            hits += [r for _ip, r in getattr(self, "_lan_member_copy", [])]
            hits += [r for _, r in getattr(self, "_lan_menu_items", [])]
        elif sel == 7:
            for r in (getattr(self, "_accel_toggle", None),
                      getattr(self, "_accel_retest_btn", None)):
                if r is not None:
                    hits.append(r)
            hits += list(getattr(self, "_accel_target_btns", {}).values())
        return hits

    def set_hover(self, i):
        self._hover = i
        self.update()

    def _ring_balls(self):
        S = self._S
        r = S * R_LARGE_R
        br = S * BALL_LARGE_R
        out = []
        for i in range(N):
            a = math.radians(self._base_angle[i] + SPIN_DEG)
            out.append((self._cx + r * math.cos(a),
                        self._cy + r * math.sin(a), br))
        return out

    def _page_rect(self):
        if getattr(self, "_is_fullscreen", False):
            # 全屏：铺满整屏（_cx/_cy 已由 resizeEvent 重算为屏幕中心）
            return QRectF(0, 0, self.width(), self.height())
        w = self.width() * PAGE_W_R
        h = self.height() * PAGE_H_R
        return QRectF(self._cx - w / 2, self._cy - h / 2, w, h)

    def showEvent(self, ev):
        """窗口重新显示时强制刷新一帧，避免露出隐藏前的旧画面（残帧光球）。"""
        super().showEvent(ev)
        self.update()
        # 托盘隐藏期间发现的新版本，等窗口真正显示出来再补弹
        try:
            self.show_update_if_pending()
        except Exception:                              # noqa: BLE001
            pass

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        # 全屏/退出全屏会改变窗口尺寸。窗口自绘全部以 _S/_cx/_cy 为基准，
        # 不跟着重算的话画面仍画在旧中心（缩在左上角，看着像"没全屏"）。
        w, h = self.width(), self.height()
        if w < 200 or h < 200:
            return
        ns = min(w, h)
        if ns == self._S and abs(w / 2.0 - self._cx) < 1:
            return
        self._S = ns
        self._cx = w / 2.0
        self._cy = h / 2.0

    def _toggle_fullscreen(self):
        """进入/退出共享画面全屏。"""
        self._is_fullscreen = not getattr(self, "_is_fullscreen", False)
        if self._is_fullscreen:
            self._norm_geom = self.geometry()
            try:
                self.setMinimumSize(0, 0)
                self.setMaximumSize(16777215, 16777215)
            except Exception:              # noqa: BLE001
                pass
            self.showFullScreen()
            self.raise_()
            self.activateWindow()
        else:
            self.showNormal()
            try:
                g = getattr(self, "_norm_geom", None)
                if g is not None:
                    self.setFixedSize(g.width(), g.height())
                    self.move(g.topLeft())
            except Exception:              # noqa: BLE001
                pass
        self.update()

    # ---------------- 绘制 ----------------
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self._close_rect = None
        self._card_rects = []
        self._center_close = None

        st = self._state
        if st in ("intro", "rejoin"):
            self._paint_ring(p, self._intro_t)
        elif st == "ring":
            self._paint_ring(p, SPLIT_MS + ZOOM_MS)
        elif st == "collapse":
            self._paint_collapse(p, _clamp((self._clock - self._st_t0) / COLLAPSE_MS))
        elif st == "morph":
            self._paint_morph(p, _clamp((self._clock - self._st_t0) / MORPH_MS))
        elif st == "page":
            if self._sel == 0:
                self._paint_home(p, self._page_rect())
            elif self._sel == 1:
                self._paint_cleaner(p, self._page_rect())
                if self._clean_confirm:
                    self._paint_clean_confirm(p)
            elif self._sel == 2:
                self._paint_memory(p, self._page_rect())
            elif self._sel == 3:
                self._paint_uninstall(p, self._page_rect())
                if self._confirm_idx is not None:
                    self._paint_confirm(p)
            elif self._sel == 4:
                self._paint_download(p, self._page_rect())
            elif self._sel == 5:
                self._paint_share(p, self._page_rect())
            elif self._sel == 6:
                self._paint_lan(p, self._page_rect())
            elif self._sel == 7:
                self._paint_accel(p, self._page_rect())
            else:
                self._paint_page(p, self._page_rect(), self._sel, 1.0)
        elif st == "close_morph":
            self._paint_morph(p, 1.0 - _clamp((self._clock - self._st_t0) / self._c_morph))
        elif st == "close_shrink":
            self._paint_close_shrink(p, _clamp((self._clock - self._st_t0) / self._c_shrink))
        elif st == "return":
            self._paint_return(p, self._return_t)
        elif st == "recenter":
            self._paint_recenter(p, self._rc_t)
        elif st == "exit":
            self._paint_exit(p, self._exit_t)
        if self._input_active:
            self._paint_input_overlay(p)
        if self._about:
            self._paint_about(p)
        if self._toast and self._clock < self._toast_until:
            # 淡入 140ms / 淡出 260ms，指数缓出；长文案按窗口宽省略，防止溢出
            fade_in = _clamp((self._clock - getattr(self, "_toast_start", 0)) / 140.0)
            fade_out = _clamp((self._toast_until - self._clock) / 260.0)
            a = int(255 * (1.0 - (1.0 - fade_in) ** 3) * (fade_out ** 2))
            tf = QFont("Microsoft YaHei")
            tf.setPixelSize(int(self._S * 0.026))
            tf.setWeight(QFont.Medium)
            p.setFont(tf)
            fm = p.fontMetrics()
            maxw = self.width() - 64
            txt = fm.elidedText(self._toast, Qt.ElideRight, int(maxw - 44))
            tw = min(fm.horizontalAdvance(txt), maxw - 44)
            bw = tw + 48
            box = QRectF(self._cx - bw / 2, self.height() - 52, bw, 38)
            p.save()
            p.setOpacity(a / 255.0)
            _drop_shadow(p, box, 19, blur=8, dy=3, alpha=40)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(32, 34, 42, 238))
            p.drawRoundedRect(box, 19, 19)
            # 语义色条：error 红 / success 绿 / info 天蓝
            _kind = getattr(self, "_toast_kind", "info")
            accent = {"error": QColor(240, 90, 80), "success": QColor(52, 199, 120),
                      "info": RING_SKY}.get(_kind, RING_SKY)
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(box.left() + 9, box.center().y() - 9, 4, 18), 2, 2)
            p.setPen(QColor(246, 247, 250))
            p.drawText(box.adjusted(20, 0, -12, 0), Qt.AlignVCenter, txt)
            p.restore()
        p.end()

    # ---- 环形态 ----
    def _paint_ring(self, p, t):
        S = self._S
        ring_w = max(2.0, S * RING_W_R)
        balls = self._balls_at(t)
        zoom_p = _clamp((t - SPLIT_MS) / float(ZOOM_MS))
        ring_grow = 0.0 if t < SPLIT_MS else _ease_in_out_cubic(zoom_p)
        name_alpha = int(255 * _clamp((zoom_p - 0.5) / 0.5))
        font = QFont("Microsoft YaHei")
        font.setPixelSize(max(11, int(S * 0.019)))
        font.setWeight(QFont.Medium)
        self._active_badges = []
        for i, (x, y, br) in enumerate(balls):
            # 功能开启指示灯：灰环边缘一个白色光球循环流动
            _active = ((i == 5 and getattr(self, "_share_on", False))
                       or (i == 6 and getattr(self, "_lan_on", False))
                       or (i == 7 and self._accel_is_running()))
            # 开启的分区灰环加粗到 2.4 倍：光球必须落在「灰环带」内
            # (半径 <= 环半宽)，环太细光球就只能缩到 ~5px 看不见。
            _band = ring_w * (2.4 if _active else 1.0)
            self._draw_ball(p, i, x, y, br, zoom_p, ring_grow, _band,
                            self._hover == i, name_alpha, font)
            if _active and zoom_p > 0.2:
                _grow = _band * ring_grow           # 灰环带宽度
                _orbit = br + _grow * 0.5           # 灰环中线（光球轨道）
                _ang = (self._clock / 1000.0) * 2.4 + i * 0.9
                _px = x + _orbit * math.cos(_ang)
                _py = y + _orbit * math.sin(_ang)
                # 尾迹：沿环带中线的一段渐隐白弧，让流动方向一眼可见
                _tail_n = 7
                _step = 0.055
                for _k in range(_tail_n, 0, -1):
                    _a0 = _ang - _step * (_k - 1)
                    _al = int(160 * (1.0 - _k / float(_tail_n + 1)))
                    _pen = QPen(QColor(255, 255, 255, _al),
                                max(1.6, _grow * 0.44))
                    _pen.setCapStyle(Qt.RoundCap)
                    p.setPen(_pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawArc(QRectF(x - _orbit, y - _orbit,
                                     _orbit * 2, _orbit * 2),
                              int(-math.degrees(_a0 + _step * 0.5) * 16),
                              int(math.degrees(_step) * 16))
                # 光球本体：白核 + 外晕，半径都 <= 灰环半宽，绝不越出灰环外缘
                _draw_orb_shadow(p, _px, _py, _grow * 0.34, strength=0.9)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 100))
                p.drawEllipse(QPointF(_px, _py), _grow * 0.48, _grow * 0.48)
                p.setBrush(QColor(255, 255, 255, 240))
                p.drawEllipse(QPointF(_px, _py), _grow * 0.34, _grow * 0.34)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(_px, _py), _grow * 0.22, _grow * 0.22)
                self._active_badges.append((i, x, y, br))
        # 虚拟房间分区右上角未读红点（有未读聊天时）
        if getattr(self, "_unread", 0) > 0:
            for (x, y, br) in [(b[0], b[1], b[2]) for b in balls[5:6]]:
                _ux = x + br * 0.72
                _uy = y - br * 0.72
                p.setPen(QPen(QColor(255, 255, 255), max(1.0, br * 0.06)))
                p.setBrush(QColor(235, 70, 70))
                p.drawEllipse(QPointF(_ux, _uy), br * 0.17, br * 0.17)
        # 中心关闭球：环定型后出现在 8 球正中间，点击关闭软件
        # 中心光点：分裂时出现，随 8 球扩散 size/alpha 0→1
        kc = _clamp((t - SPLIT_MS) / max(1.0, float(ZOOM_MS)))
        if kc > 0.01:
            cr = self._S * 0.048 * kc
            a = int(255 * kc)
            cc = QPointF(self._cx, self._cy)
            _draw_orb_shadow(p, cc.x(), cc.y(), cr, strength=kc)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(250, 250, 252, a))
            p.drawEllipse(cc, cr, cr)
            # 灰环边缘（与光球同色系）；长按加载时透明度 100→0 渐隐
            _prog = min(1.0, self._close_hold_ms / 1000.0) if self._close_hold else 0.0
            _edge = 255 if not self._close_hold else int(255 * (1.0 - _prog))
            p.setPen(QPen(QColor(70, 70, 78, int(_edge * kc)), max(2.0, cr * 0.13)))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(cc, cr, cr)
            p.setPen(QPen(QColor(70, 70, 78, a), max(1.4, cr * 0.16),
                          Qt.SolidLine, Qt.RoundCap))
            d = cr * 0.42
            p.drawLine(QPointF(cc.x() - d, cc.y() - d), QPointF(cc.x() + d, cc.y() + d))
            p.drawLine(QPointF(cc.x() + d, cc.y() - d), QPointF(cc.x() - d, cc.y() + d))
            # 长按进度弧（0→1 满圈即关闭）
            if self._close_hold and self._close_hold_ms > 0:
                prog = min(1.0, self._close_hold_ms / 1000.0)
                pen = QPen(RING_SKY, max(2.0, cr * 0.16))
                pen.setCapStyle(Qt.RoundCap)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                arc = QRectF(cc.x() - cr - 5, cc.y() - cr - 5,
                             (cr + 5) * 2, (cr + 5) * 2)
                p.drawArc(arc, 90 * 16, int(-360 * 16 * prog))
            self._center_close = QRectF(cc.x() - cr, cc.y() - cr, cr * 2, cr * 2)

    def _balls_at(self, t):
        S = self._S
        r_small, r_large = S * R_SMALL_R, S * R_LARGE_R
        br_small, br_large = S * BALL_SMALL_R, S * BALL_LARGE_R
        br_center = S * BALL_CENTER_R
        out = []
        if t < SPLIT_MS:
            for i in range(N):
                pr = _clamp((t - self._delay_ms[i]) / SPLIT_DUR_MS)
                e = _ease_out_back(pr)
                r = r_small * e
                br = max(1.0, br_center + (br_small - br_center) * e)
                a = math.radians(self._base_angle[i])
                out.append((self._cx + r * math.cos(a),
                            self._cy + r * math.sin(a), br))
        else:
            ps = _ease_in_out_cubic((t - SPLIT_MS) / float(ZOOM_MS))
            r = r_small + (r_large - r_small) * ps
            br = br_small + (br_large - br_small) * ps
            spin = SPIN_DEG * ps
            for i in range(N):
                a = math.radians(self._base_angle[i] + spin)
                out.append((self._cx + r * math.cos(a),
                            self._cy + r * math.sin(a), br))
        return out

    def _paint_return(self, p, t):
        """页面关闭后：光球从关闭点以「水滴」形状挪回屏幕中心。"""
        fr = self._return_from or QPointF(self._cx, self._cy)
        cx, cy = self._cx, self._cy
        e = _ease_in_out_cubic(_clamp(t / RETURN_MS))
        x = fr.x() + (cx - fr.x()) * e
        y = fr.y() + (cy - fr.y()) * e
        cr = self._S * 0.044
        dx, dy = cx - fr.x(), cy - fr.y()
        ang = math.degrees(math.atan2(dy, dx))
        st = math.sin(math.pi * e)          # 0→1→0：中途拉成水滴，到中心复原成球
        _draw_drop_shadow(p, x, y, cr, st, ang)
        p.save()
        p.translate(x, y)
        p.rotate(ang)
        p.scale(1.0 + 0.60 * st, 1.0 - 0.30 * st)
        if st > 0.08:
            tail = QPolygonF([QPointF(-cr * 0.55, -cr * 0.62),
                              QPointF(-cr * (1.5 + 1.1 * st), 0.0),
                              QPointF(-cr * 0.55, cr * 0.62)])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(250, 250, 252))
            p.drawPolygon(tail)
        # 球体（纯白，无描边）
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(250, 250, 252))
        p.drawEllipse(QPointF(0, 0), cr, cr)
        p.restore()

    def _paint_recenter(self, p, t):
        """窗口移回屏幕正中途中：纯白光球（无叉），沿移动方向拉成水滴。"""
        cr = self._S * BALL_LARGE_R
        cc = QPointF(self._cx, self._cy)
        e = _clamp(t / self._c_rec)
        st = math.sin(math.pi * e)          # 0→1→0：中途水滴，到中心复原成球
        fx, fy = self._rc_from
        tx, ty = self._rc_to
        ang = math.degrees(math.atan2(ty - fy, tx - fx))
        _draw_drop_shadow(p, cc.x(), cc.y(), cr, st, ang)
        p.save()
        p.translate(cc)
        p.rotate(ang)
        p.scale(1.0 + 0.55 * st, 1.0 - 0.30 * st)
        if st > 0.08:
            tail = QPolygonF([QPointF(-cr * 0.55, -cr * 0.60),
                              QPointF(-cr * (1.5 + 1.1 * st), 0.0),
                              QPointF(-cr * 0.55, cr * 0.60)])
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(250, 250, 252))
            p.drawPolygon(tail)
        # 纯白光球（无描边、无叉）
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(250, 250, 252))
        p.drawEllipse(QPointF(0, 0), cr, cr)
        p.restore()

    def _draw_ball(self, p, i, x, y, br, icon_alpha, ring_grow, ring_w,
                   hover, name_alpha, font, name=True, rot=None):
        _draw_orb_shadow(p, x, y, br)
        p.setPen(Qt.NoPen)
        p.setBrush(BALL_COLOR)
        p.drawEllipse(QPointF(x, y), br, br)
        if icon_alpha > 0.02:
            cp = QPainterPath()
            cp.addEllipse(QPointF(x, y), br, br)
            p.save()
            p.setClipPath(cp)
            p.setOpacity(icon_alpha)
            self._draw_icon(p, i, QRectF(x - br * 0.92, y - br * 0.92,
                                         br * 1.84, br * 1.84),
                            self._icon_phase())
            p.restore()
        grow = ring_w * ring_grow
        if grow > 0.2:
            col = RING_SKY if hover else RING_GRAY
            p.setPen(QPen(col, grow))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(x, y), br + grow * 0.5, br + grow * 0.5)
        if name and name_alpha > 4:
            name_font = QFont(font)
            name_font.setWeight(QFont.DemiBold)   # 收敛到中等字重，靠描边保证可读
            p.setFont(name_font)
            ty = y + br + ring_w + 6
            txt = PARTITIONS[i]
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(txt)
            path = QPainterPath()
            # 用同一字体绘制路径，避免 font/metric 不一致导致文字偏移
            path.addText(x - tw / 2.0, ty + fm.ascent(), name_font, txt)
            # 白色字 + 深色描边（任意桌面壁纸下都清晰）
            p.setPen(QPen(QColor(30, 34, 44, name_alpha),
                          max(0.5, font.pixelSize() * 0.05),
                          Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(QColor(255, 255, 255, name_alpha))
            p.drawPath(path)

    # ---- collapse ----
    def _paint_collapse(self, p, tc):
        e = _ease_in_out_cubic(tc)
        S = self._S
        br_large = S * BALL_LARGE_R
        ring_w = max(2.0, S * RING_W_R)
        font = QFont("Microsoft YaHei")
        font.setPixelSize(max(11, int(S * 0.019)))
        cx, cy = self._cx, self._cy
        froms = self._coll_from or self._ring_balls()

        for i, (x0, y0, br0) in enumerate(froms):
            if i == self._sel:
                continue
            dx, dy = x0 - cx, y0 - cy
            ang = math.atan2(dy, dx)
            rad = math.hypot(dx, dy) * (1.0 - e)
            ang2 = ang - math.radians(360.0) * e     # 逆时针螺旋
            x = cx + rad * math.cos(ang2)
            y = cy + rad * math.sin(ang2)
            br = br0 * (1.0 - 0.85 * e)
            p.setOpacity(1.0 - e)
            self._draw_ball(p, i, x, y, br, 0.0, 1.0, ring_w, False, 0, font, name=False)
            p.setOpacity(1.0)

        if 0 <= self._sel < len(froms):
            x0, y0, br0 = froms[self._sel]
            x = x0 + (cx - x0) * e
            y = y0 + (cy - y0) * e
            br = br0 + (br_large * 2.0 - br0) * e
            self._draw_ball(p, self._sel, x, y, br, 0.0, 1.0, ring_w,
                            False, 0, font, name=False)

    # ---- morph ----
    def _morph_shape(self, t):
        S = self._S
        br_target = S * BALL_LARGE_R * 2.0
        side = br_target * 2.0
        start = QRectF(self._cx - side / 2, self._cy - side / 2, side, side)
        page = self._page_rect()
        e = _ease_in_out_cubic(t)
        return QRectF(start.x() + (page.x() - start.x()) * e,
                      start.y() + (page.y() - start.y()) * e,
                      start.width() + (page.width() - start.width()) * e,
                      start.height() + (page.height() - start.height()) * e), \
            (side / 2) + (PAGE_RADIUS - side / 2) * e

    def _paint_morph(self, p, t):
        rect, rad = self._morph_shape(t)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QBrush(PAGE_BG))
        p.drawRoundedRect(rect, rad, rad)
        if t > 0.55 and 0 <= self._sel < N:
            p.save()
            p.setClipRect(rect)
            p.setOpacity((t - 0.55) / 0.45)
            if self._sel == 0:
                self._paint_home(p, rect)
            elif self._sel == 1:
                self._paint_cleaner(p, rect)
            elif self._sel == 2:
                self._paint_memory(p, rect)
            elif self._sel == 3:
                self._paint_uninstall(p, rect)
            elif self._sel == 4:
                self._paint_download(p, rect)
            elif self._sel == 5:
                self._paint_share(p, rect)
            elif self._sel == 6:
                self._paint_lan(p, rect)
            elif self._sel == 7:
                self._paint_accel(p, rect)
            else:
                self._paint_page(p, rect, self._sel, 1.0)
            p.restore()

    def _icon_phase(self):
        end = SPLIT_MS + ZOOM_MS
        if self._intro_t <= end:
            return 0.0
        return _clamp((self._intro_t - end) / float(ICON_PLAY_MS))

    def _video_icon_frames(self, key):
        """懒加载分区的 AI 动态图标帧序列（assets/icons_video/{key}/f000.webp）。

        返回 QPixmap 列表；没有素材返回 None（回退到矢量图标）。
        WebP（quality 82）比 PNG 小约 10 倍，Qt 通过 qwebp 插件直接解码。
        """
        cache = self.__dict__.setdefault("_video_icon_cache", {})
        if key in cache:
            return cache[key]
        d = os.path.join(HERE, "assets", "icons_video", key)
        frames = []
        try:
            names = sorted(n for n in os.listdir(d)
                           if n.lower().endswith((".webp", ".png")))
            for n in names:
                pix = QPixmap(os.path.join(d, n))
                if not pix.isNull():
                    frames.append(pix)
        except Exception:                          # noqa: BLE001
            frames = []
        cache[key] = frames if frames else None
        return cache[key]

    def _draw_icon(self, p, i, r, phase):
        """分区图标：有 AI 视频帧序列则循环播放，否则用程序化矢量画法。"""
        ec = _ease_out_back(phase)
        if ec <= 0.01:
            return
        u = r.width() * 0.5
        p.save()
        p.translate(r.center())
        p.translate(0, math.sin(self._clock / 900.0 + i * 0.8) * u * 0.02)
        s = 0.5 + 0.5 * ec
        p.scale(s, s)
        # AI 动态图标：按 clock 取帧，乒乓循环首尾无缝
        frames = self._video_icon_frames(ICON_KEYS[i]) if i < len(ICON_KEYS) else None
        if frames:
            n = len(frames)
            t = int(self._clock / 83.0) + i * 7   # ~12fps，每分区错开相位
            k = t % (2 * n)
            idx = k if k < n else (2 * n - 1 - k)
            pix = frames[idx]
            dst = QRectF(-u, -u, u * 2, u * 2)
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawPixmap(dst, pix, QRectF(0, 0, pix.width(), pix.height()))
            p.restore()
            return
        # 矢量图标预渲染成 pixmap 缓存：首帧画一次，之后每帧只 drawPixmap
        cache = self.__dict__.setdefault("_icon_pix_cache", {})
        key = (i, int(u * 2))
        pix = cache.get(key)
        if pix is None:
            size = int(u * 2) + 4
            pix = QPixmap(size, size)
            pix.fill(Qt.transparent)
            pp = QPainter(pix)
            pp.setRenderHint(QPainter.Antialiasing, True)
            pp.translate(size / 2.0, size / 2.0)
            fn = getattr(self, "_icon_%d" % i, None)
            if fn:
                fn(pp, u)
            pp.end()
            cache[key] = pix
        p.drawPixmap(QPointF(-pix.width() / 2.0, -pix.height() / 2.0), pix)
        p.restore()

    def _ipen(self, p, u, w=0.09):
        pen = QPen(QColor(45, 46, 54), max(1.0, u * w))
        pen.setJoinStyle(Qt.RoundJoin)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)

    def _icon_0(self, p, u):
        self._ipen(p, u)
        p.setBrush(QColor(255, 186, 120))
        p.drawRoundedRect(QRectF(-u * 0.55, -u * 0.02, u * 1.10, u * 0.82), u * 0.10, u * 0.10)
        p.setBrush(QColor(242, 106, 92))
        p.drawPolygon(QPolygonF([QPointF(-u * 0.72, u * 0.02), QPointF(0, -u * 0.66),
                                 QPointF(u * 0.72, u * 0.02)]))
        p.setBrush(QColor(120, 86, 60))
        p.drawRoundedRect(QRectF(-u * 0.16, u * 0.34, u * 0.32, u * 0.46), u * 0.05, u * 0.05)
        p.setBrush(QColor(255, 236, 190))
        p.drawEllipse(QPointF(u * 0.30, u * 0.22), u * 0.11, u * 0.11)

    def _icon_1(self, p, u):
        self._ipen(p, u)
        p.setBrush(QColor(70, 178, 150))
        p.drawRoundedRect(QRectF(-u * 0.58, -u * 0.40, u * 1.16, u * 0.18), u * 0.07, u * 0.07)
        p.setBrush(QColor(110, 214, 182))
        p.drawPolygon(QPolygonF([QPointF(-u * 0.46, -u * 0.22), QPointF(u * 0.46, -u * 0.22),
                                 QPointF(u * 0.32, u * 0.72), QPointF(-u * 0.32, u * 0.72)]))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(-u * 0.14, -u * 0.10), QPointF(-u * 0.10, u * 0.60))
        p.drawLine(QPointF(u * 0.14, -u * 0.10), QPointF(u * 0.10, u * 0.60))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 214, 120))
        p.drawEllipse(QPointF(u * 0.44, -u * 0.52), u * 0.085, u * 0.085)
        p.drawEllipse(QPointF(-u * 0.46, -u * 0.50), u * 0.065, u * 0.065)

    def _icon_2(self, p, u):
        """内存优化：芯片 + 引脚。"""
        self._ipen(p, u)
        p.setBrush(QColor(96, 190, 128))
        p.drawRoundedRect(QRectF(-u * 0.46, -u * 0.46, u * 0.92, u * 0.92),
                          u * 0.12, u * 0.12)
        p.setBrush(Qt.NoBrush)
        for k in range(4):
            o = -u * 0.30 + k * u * 0.20
            p.drawLine(QPointF(-u * 0.46, o), QPointF(-u * 0.64, o))
            p.drawLine(QPointF(u * 0.46, o), QPointF(u * 0.64, o))
            p.drawLine(QPointF(o, -u * 0.46), QPointF(o, -u * 0.64))
            p.drawLine(QPointF(o, u * 0.46), QPointF(o, u * 0.64))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 240, 160))
        p.drawEllipse(QPointF(0, 0), u * 0.18, u * 0.18)

    def _icon_3(self, p, u):
        """软件卸载：箱子 + 上箭头。"""
        self._ipen(p, u)
        p.setBrush(QColor(246, 196, 112))
        p.drawRoundedRect(QRectF(-u * 0.55, u * 0.02, u * 1.10, u * 0.64),
                          u * 0.08, u * 0.08)
        p.setBrush(QColor(226, 170, 84))
        p.drawRect(QRectF(-u * 0.55, u * 0.02, u * 1.10, u * 0.16))
        p.setBrush(QColor(96, 206, 130))
        p.drawPolygon(QPolygonF([QPointF(0, -u * 0.80),
                                 QPointF(u * 0.26, -u * 0.46),
                                 QPointF(u * 0.10, -u * 0.46),
                                 QPointF(u * 0.10, -u * 0.12),
                                 QPointF(-u * 0.10, -u * 0.12),
                                 QPointF(-u * 0.10, -u * 0.46),
                                 QPointF(-u * 0.26, -u * 0.46)]))

    def _icon_4(self, p, u):
        self._ipen(p, u, 0.11)
        for k, (ox, ln) in enumerate(((-u * 0.40, 0.42), (0.0, 0.66), (u * 0.40, 0.30))):
            col = (QColor(90, 170, 245), QColor(70, 150, 235), QColor(110, 190, 255))[k]
            p.setBrush(col)
            w = u * 0.14
            top = -u * 0.66
            bot = top + u * ln
            p.drawPolygon(QPolygonF([QPointF(ox - w, top), QPointF(ox + w, top),
                                     QPointF(ox + w, bot - u * 0.16),
                                     QPointF(ox + w * 2.0, bot - u * 0.16),
                                     QPointF(ox, bot + u * 0.10),
                                     QPointF(ox - w * 2.0, bot - u * 0.16),
                                     QPointF(ox - w, bot - u * 0.16)]))
        p.setBrush(QColor(70, 150, 235))
        p.drawRoundedRect(QRectF(-u * 0.62, u * 0.60, u * 1.24, u * 0.14), u * 0.07, u * 0.07)

    def _icon_5(self, p, u):
        self._ipen(p, u)
        p.setBrush(QColor(70, 78, 96))
        p.drawRoundedRect(QRectF(-u * 0.66, -u * 0.50, u * 1.32, u * 0.94), u * 0.10, u * 0.10)
        p.setBrush(QColor(240, 246, 255))
        p.drawPolygon(QPolygonF([QPointF(-u * 0.14, -u * 0.26), QPointF(-u * 0.14, u * 0.22),
                                 QPointF(u * 0.26, -u * 0.02)]))
        p.setBrush(QColor(90, 170, 245))
        p.drawRoundedRect(QRectF(-u * 0.10, u * 0.44, u * 0.20, u * 0.20), u * 0.04, u * 0.04)
        p.setBrush(QColor(70, 78, 96))
        p.drawRoundedRect(QRectF(-u * 0.30, u * 0.64, u * 0.60, u * 0.10), u * 0.05, u * 0.05)

    def _icon_6(self, p, u):
        self._ipen(p, u)
        p.setBrush(QColor(110, 178, 244))
        p.drawEllipse(QPointF(0, 0), u * 0.66, u * 0.66)
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(0, 0), u * 0.28, u * 0.66)
        p.drawLine(QPointF(-u * 0.66, 0), QPointF(u * 0.66, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 210, 90))
        p.drawEllipse(QPointF(-u * 0.30, -u * 0.30), u * 0.11, u * 0.11)
        p.drawEllipse(QPointF(u * 0.40, u * 0.20), u * 0.11, u * 0.11)

    def _icon_7(self, p, u):
        self._ipen(p, u)
        p.setBrush(QColor(255, 205, 70))
        p.drawPolygon(QPolygonF([QPointF(u * 0.10, -u * 0.78), QPointF(-u * 0.52, u * 0.10),
                                 QPointF(-u * 0.08, u * 0.10), QPointF(-u * 0.18, u * 0.78),
                                 QPointF(u * 0.52, -u * 0.12), QPointF(u * 0.06, -u * 0.12)]))

    def _paint_close_shrink(self, p, t):
        """关闭：圆形从"页面放大态"缩回原本球大小；图标透明度随大小 100→0。"""
        S = self._S
        br_target = S * BALL_LARGE_R * 2.0
        br_large = S * BALL_LARGE_R
        e = _ease_in_out_cubic(t)
        br = br_target + (br_large - br_target) * e
        icon_alpha = 1.0 - e          # 随球缩小同步淡出
        self._draw_ball(p, self._sel, self._cx, self._cy, br, icon_alpha, 1.0,
                        max(2.0, S * RING_W_R), False, 0, QFont(), name=False, rot=0.0)

    def _start_exit(self):
        """长按满 1 秒后进入退出动画（不直接关）。

        后台托盘开启时：8 球聚拢成中心光球 → 交给全屏飞行层变水滴飞向托盘；
        否则沿用「光球缩小淡出 + 真退出」。
        """
        if self._state == "exit":
            return
        self._exit_flight_started = False
        self._exit_to_tray = self._can_background()
        self._state = "exit"
        self._exit_t = 0.0
        self._close_hold = False
        self._close_hold_ms = 0.0
        self.update()

    def _paint_exit(self, p, t):
        """退出动画：8 球飞回中心聚成光球 → 后台模式转水滴飞托盘 / 否则缩小淡出。"""
        S = self._S
        cx, cy = self._cx, self._cy
        balls = self._balls_at(SPLIT_MS + ZOOM_MS)
        r_ball = S * BALL_CENTER_R
        if t < EXIT_FLY_MS:
            e = _ease_in_out_cubic(_clamp(t / EXIT_FLY_MS))
            p.save()
            for i, (x, y, br) in enumerate(balls):
                nx = x + (cx - x) * e
                ny = y + (cy - y) * e
                p.setOpacity(max(0.0, 1.0 - e))
                self._draw_ball(p, i, nx, ny, br * (1.0 - 0.35 * e), 1.0, 1.0,
                                max(2.0, S * RING_W_R), False, 0, QFont(), name=False)
            p.restore()
            p.setOpacity(1.0)
            # 后半段中心光球渐显：8 球收拢时同时「聚成一个光球」，交接无跳变
            g = _clamp((e - 0.35) / 0.65)
            if g > 0.0:
                gr = r_ball * (1.0 - (1.0 - g) ** 3)
                _draw_orb_shadow(p, cx, cy, gr)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255))
                p.drawEllipse(QPointF(cx, cy), gr, gr)
        elif self._exit_to_tray:
            # 聚成光球后短暂呼吸（光球→水滴由飞行层从同半径无缝接管）
            hold = _clamp((t - EXIT_FLY_MS) / max(1.0, float(EXIT_BALL_HOLD_MS)))
            cr = r_ball * (1.0 + 0.07 * math.sin(math.pi * hold))
            _draw_orb_shadow(p, cx, cy, cr)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.drawEllipse(QPointF(cx, cy), cr, cr)
        else:
            e = _ease_in_out_cubic(_clamp((t - EXIT_FLY_MS) / (EXIT_MS - EXIT_FLY_MS)))
            cr = r_ball * (1.0 - e)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))
            p.setOpacity(max(0.0, 1.0 - e))
            if cr > 0.5:
                _draw_orb_shadow(p, cx, cy, cr)
                p.drawEllipse(QPointF(cx, cy), cr, cr)
            p.setOpacity(1.0)

    # ---- 页面外壳（标题/副标题/关闭），返回内容区 ----
    def _page_frame(self, p, rect, idx, subtitle):
        # 投影：页面是漂浮在深色宇宙底上的玻璃，必须有柔和下落阴影才"立"得住
        _drop_shadow(p, rect, CORNER_PAGE, blur=18, dy=8, alpha=34)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QBrush(PAGE_BG))
        p.drawRoundedRect(rect, CORNER_PAGE, CORNER_PAGE)
        pad = 22.0
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(rect.height() * 0.050))
        tf.setWeight(QFont.DemiBold)          # 从 Bold 收敛到 DemiBold，更克制
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(rect.left() + pad, rect.top() + pad * 0.45,
                          rect.width() - pad * 2, rect.height() * 0.075),
                   Qt.AlignLeft | Qt.AlignVCenter, PARTITIONS[idx])
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.026))
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(rect.left() + pad, rect.top() + rect.height() * 0.101,
                          rect.width() - pad * 2, rect.height() * 0.040),
                   Qt.AlignLeft | Qt.AlignVCenter, subtitle)
        # 关闭按钮：默认低调、hover 变浅红底 + 红叉，提供明确的点击反馈
        dia = rect.height() * 0.068
        cr = QRectF(rect.right() - pad - dia, rect.top() + pad * 0.45, dia, dia)
        close_hover = bool(getattr(self, "_close_hover", False))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(252, 232, 232) if close_hover else QColor(236, 238, 244))
        p.drawEllipse(cr)
        xcol = DANGER if close_hover else QColor(96, 99, 112)
        p.setPen(QPen(xcol, max(1.6, dia * 0.085), Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        ins = dia * 0.30
        p.drawLine(QPointF(cr.left() + ins, cr.top() + ins),
                   QPointF(cr.right() - ins, cr.bottom() - ins))
        p.drawLine(QPointF(cr.right() - ins, cr.top() + ins),
                   QPointF(cr.left() + ins, cr.bottom() - ins))
        self._close_rect = cr
        return QRectF(rect.left() + pad, rect.top() + rect.height() * 0.145,
                      rect.width() - 2 * pad, rect.height() * 0.80)

    def _draw_option_card(self, p, card, title, desc, cf, df, hover=False, pressed=False):
        # 卡片是抬升的白色表面：轻量投影 + hover 提亮 + press 压下
        _drop_shadow(p, card, CORNER_CARD, blur=7, dy=3, alpha=15)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_PRESS if pressed else (CARD_HOVER if hover else CARD_BG))
        p.drawRoundedRect(card, CORNER_CARD, CORNER_CARD)
        if hover and not pressed:
            p.setPen(QPen(QColor(206, 224, 246), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5),
                              CORNER_CARD, CORNER_CARD)
        p.setFont(cf)
        p.setPen(PAGE_TITLE)
        p.drawText(card.adjusted(16, 10, -16, -int(card.height() * 0.5)),
                   Qt.AlignLeft | Qt.AlignTop, title)
        p.setFont(df)
        p.setPen(PAGE_DESC)
        p.drawText(card.adjusted(16, 12 + int(card.height() * 0.40), -16, -8),
                   Qt.AlignLeft | Qt.AlignTop, desc)

    def _paint_page(self, p, rect, idx, alpha):
        content = self._page_frame(p, rect, idx, "Yuhub · 分区")
        items = PAGE_ITEMS.get(idx, [])
        top = content.top()
        gap = content.height() * 0.03
        ch = (content.height() - gap * (len(items) - 1)) / max(1, len(items))
        cf = QFont("Microsoft YaHei")
        cf.setPixelSize(int(rect.height() * 0.040))
        cf.setWeight(QFont.DemiBold)
        df = QFont("Microsoft YaHei")
        df.setPixelSize(int(rect.height() * 0.028))
        for k, (title, desc) in enumerate(items):
            cy = top + k * (ch + gap)
            self._draw_option_card(p, QRectF(content.left(), cy, content.width(), ch),
                                   title, desc, cf, df)

    def _draw_switch(self, p, r, on, v=None):
        """选项右侧的开关（开=天蓝、关=灰）。v 可传 0~1 的滑动进度（做动画）。"""
        if v is None:
            v = 1.0 if on else 0.0
        v = max(0.0, min(1.0, float(v)))
        th = min(r.height() * 0.60, 22.0)
        tw = th * 1.9
        track = QRectF(r.right() - tw, r.center().y() - th / 2, tw, th)
        c0 = QColor(201, 203, 211)
        c1 = RING_SKY
        col = QColor(int(c0.red() + (c1.red() - c0.red()) * v),
                     int(c0.green() + (c1.green() - c0.green()) * v),
                     int(c0.blue() + (c1.blue() - c0.blue()) * v))
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(track, th / 2, th / 2)
        # 关态加一圈内描边，和开态区分；滑块缩小留滑动余量并垫柔和投影
        if v < 0.5:
            p.setPen(QPen(QColor(198, 202, 212), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(track.adjusted(0.5, 0.5, -0.5, -0.5), th / 2, th / 2)
        kr = th * 0.70
        x0 = track.left() + kr / 2 + th * 0.14
        x1 = track.right() - kr / 2 - th * 0.14
        kx = x0 + (x1 - x0) * v
        _draw_orb_shadow(p, kx, track.center().y(), kr / 2, strength=0.55)
        p.setPen(QPen(QColor(255, 255, 255), 1.0))
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(kx, track.center().y()), kr / 2, kr / 2)

    # ---- C盘清理：汇总条 + 勾选列表 + 一键清理（可滚动）----
    @staticmethod
    def _cln_safe(it):
        """安全项：非高风险（level>=2）且没有副作用 warning。"""
        return (not it.get("risky")) and not bool(it.get("warning"))

    def _cln_sel_active(self):
        """当前勾选状态对应哪个全选按钮处于激活态（None / "all" / "safe"）。

        激活态由真实勾选情况推导，而不是只记最后一次点击：
          * 扫描中点过按钮 → 沿用 _cln_sel_mode；
          * 扫描结束 / 手动勾选后 → 全选 = 所有可用项都被勾上；
            安全项 = 可用安全项全勾上且没有勾任何非安全项。
        """
        mode = getattr(self, "_cln_sel_mode", None)
        if self._cln_scanning and mode in ("all", "safe"):
            return mode
        items = self._cln
        avail = [it for it in items if it.get("available")]
        if not avail:
            return None
        if any(it.get("on") for it in items if not it.get("available")):
            return None
        on_avail = [it for it in avail if it.get("on")]
        if not on_avail:
            return None
        safe_avail = [it for it in avail if self._cln_safe(it)]
        if len(on_avail) == len(avail):
            if len(safe_avail) == len(avail):
                # 全部可用项都是安全项时两种全选等价：按最近点击区分
                return "all" if mode == "all" else "safe"
            return "all"
        if safe_avail and all(it.get("on") for it in safe_avail) and \
                not any(it.get("on") for it in avail
                        if not self._cln_safe(it)):
            return "safe"
        return None

    def _clean_clear_selection(self):
        for it in self._cln:
            it["on"] = False
        self._cln_sel_mode = None

    def _clean_select_all(self):
        """工具条「全选」：未全选时选中所有可用规则；已全选时再点取消全选。"""
        if self._cln_sel_active() == "all":
            self._clean_clear_selection()
            self._set_toast("已取消全选")
            self.update()
            return
        self._cln_sel_mode = "all"
        n = 0
        for it in self._cln:
            if it.get("available"):
                it["on"] = True
                n += 1
            else:
                it["on"] = False
        if self._cln_scanning:
            self._set_toast("扫描进行中，已全选当前可清理的 %d 项" % n)
        else:
            self._set_toast("已全选 %d 项可清理项目" % n)
        self.update()

    def _clean_select_safe(self):
        """工具条「全选安全项」：未全选安全项时选中；已全选时再点取消全选。"""
        if self._cln_sel_active() == "safe":
            self._clean_clear_selection()
            self._set_toast("已取消全选安全项")
            self.update()
            return
        self._cln_sel_mode = "safe"
        n = 0
        safe_total = 0
        for it in self._cln:
            safe = self._cln_safe(it)
            if safe:
                safe_total += 1
            ok = bool(it.get("available")) and safe
            it["on"] = ok
            if ok:
                n += 1
        self._set_toast("已选中 %d 项安全项（安全规则共 %d 条，不含高风险/有副作用项）"
                        % (n, safe_total))
        self.update()

    def _paint_cleaner(self, p, rect):
        content = self._page_frame(p, rect, 1, "Yuhub · 垃圾清理")
        self._cln_content = content
        self._start_clean_scan()
        self._cln_checks = []
        self._cln_btns = []
        self._cln_rescan_btn = None
        self._cln_sel_all_btn = None
        self._cln_sel_safe_btn = None

        items = self._cln
        total = sum(i["bytes"] for i in items if i["on"])
        sel_n = sum(1 for i in items if i["on"])
        safe_n = sum(1 for i in items if self._cln_safe(i))

        # ---------------- 顶部汇总卡 ----------------
        sh = max(76.0, min(96.0, content.height() * 0.20))
        s = QRectF(content.left(), content.top(), content.width(), sh)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(s, 12, 12)

        bw = max(70.0, content.width() * 0.145)
        rw = max(54.0, content.width() * 0.11)
        bh = 28.0
        br = QRectF(s.right() - bw - 14, s.top() + 12, bw, bh)
        rr = QRectF(br.left() - rw - 8, br.top(), rw, bh)

        lf = QFont("Microsoft YaHei")
        lf.setPixelSize(max(10, int(rect.height() * 0.023)))
        p.setFont(lf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(s.left() + 16, s.top() + 7, s.width() - 32, 16),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "已选 %d / %d 项 · 可释放" % (sel_n, len(items)))
        vf = QFont("Microsoft YaHei")
        vf.setPixelSize(max(16, int(rect.height() * 0.050)))
        vf.setWeight(QFont.Bold)
        p.setFont(vf)
        p.setPen(C_DISK)
        _big = ("扫描中 %d / %d" % (self._cln_scanned_count, self._cln_total_rules)
                if self._cln_scanning else self._fmt_gb(total))
        p.drawText(QRectF(s.left() + 16, s.top() + 23, s.width() - 32, 30),
                   Qt.AlignLeft | Qt.AlignVCenter, _big)
        # 实时状态行：放在按钮下方通栏（不再和大数字挤在同一行）
        sf0 = QFont("Microsoft YaHei")
        sf0.setPixelSize(max(10, int(rect.height() * 0.019)))
        p.setFont(sf0)
        p.setPen(RING_SKY if self._cln_scanning else PAGE_DESC)
        _stw = max(80, int(s.width() - 32))
        p.drawText(QRectF(s.left() + 16, s.bottom() - 24, _stw, 15),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self._cln_status, Qt.ElideRight, _stw))
        if self._cln_scanning and self._cln_total_rules:
            frac = min(1.0, self._cln_scanned_count / float(self._cln_total_rules))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(219, 222, 231))
            p.drawRect(QRectF(s.left(), s.bottom() - 3, s.width(), 3))
            p.setBrush(RING_SKY)
            p.drawRect(QRectF(s.left(), s.bottom() - 3, s.width() * frac, 3))

        # 重扫 / 停止按钮
        p.setPen(QPen(QColor(90, 92, 104), 1))
        p.setBrush(QColor(238, 240, 245))
        p.drawRoundedRect(rr, 8, 8)
        bf2 = QFont("Microsoft YaHei")
        bf2.setPixelSize(13)
        p.setFont(bf2)
        p.setPen(QColor(70, 72, 82))
        p.drawText(rr, Qt.AlignCenter, "停止" if self._cln_scanning else "重扫")
        self._cln_rescan_btn = rr
        # 清理按钮：可用=危险红底白字（≥4.5:1），禁用=浅灰底深灰字（不再隐形）
        _bh, _bp = self._card_fb(br)
        p.setPen(Qt.NoPen)
        if not sel_n:
            p.setBrush(QColor(228, 230, 236))
        elif _bp:
            p.setBrush(QColor(150, 28, 20))
        elif _bh:
            p.setBrush(QColor(200, 42, 30))
        else:
            p.setBrush(DANGER)
        p.drawRoundedRect(br, 10, 10)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(13)
        bf.setWeight(QFont.DemiBold)
        p.setFont(bf)
        p.setPen(QColor(255, 255, 255) if sel_n else QColor(110, 114, 124))
        p.drawText(br, Qt.AlignCenter, "清理")
        self._cln_btns.append(br)

        # ---------------- 选择工具条 ----------------
        ty = s.bottom() + 6.0
        th = 26.0
        tw1, tw2 = 60.0, 104.0
        r1 = QRectF(content.left(), ty, tw1, th)
        r2 = QRectF(r1.right() + 8, ty, tw2, th)
        tf_btn = QFont("Microsoft YaHei")
        tf_btn.setPixelSize(max(10, int(rect.height() * 0.021)))
        tf_btn.setWeight(QFont.DemiBold)
        _sel_active = self._cln_sel_active()
        for _rb, _tx, _act in ((r1, "全选", _sel_active == "all"),
                               (r2, "全选安全项", _sel_active == "safe")):
            if _act:
                # 激活（已全选）：深色实心，再点一次就是取消全选
                p.setPen(QPen(QColor(18, 101, 158), 1.0))
                p.setBrush(QColor(24, 122, 184))
                _tx_col = QColor(255, 255, 255)
            else:
                p.setPen(QPen(RING_SKY, 1.0))
                p.setBrush(QColor(233, 242, 254))
                _tx_col = QColor(24, 122, 184)
            p.drawRoundedRect(_rb, 7, 7)
            p.setFont(tf_btn)
            p.setPen(_tx_col)
            p.drawText(_rb, Qt.AlignCenter, _tx)
        p.setFont(tf_btn)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(r2.right() + 8, ty, max(40.0, content.right() - r2.right() - 8), th),
                   Qt.AlignRight | Qt.AlignVCenter,
                   "共 %d 条 · 安全 %d 条" % (len(items), safe_n))
        self._cln_sel_all_btn = r1
        self._cln_sel_safe_btn = r2

        # ---------------- 规则列表 ----------------
        list_top = ty + th + 7.0
        la = QRectF(content.left(), list_top, content.width(),
                    max(10.0, content.bottom() - list_top))
        self._cln_list = la
        p.save()
        p.setClipRect(la)
        top = la.top() - self._cln_scroll
        gap = 6.0
        rh = max(48.0, min(58.0, rect.height() * 0.108))
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(max(11, int(rect.height() * 0.031)))
        nf.setWeight(QFont.DemiBold)
        df = QFont("Microsoft YaHei")
        df.setPixelSize(max(10, int(rect.height() * 0.024)))
        zf = QFont("Microsoft YaHei")
        zf.setPixelSize(max(11, int(rect.height() * 0.029)))
        zf.setWeight(QFont.DemiBold)
        xf = QFont("Microsoft YaHei")
        xf.setPixelSize(max(8, int(rect.height() * 0.018)))
        pf = QFont("Microsoft YaHei")
        pf.setPixelSize(max(9, int(rect.height() * 0.019)))
        cb = min(18.0, rh * 0.38)
        right_w = 102.0
        for i, it in enumerate(items):
            r = QRectF(la.left(), top + i * (rh + gap), la.width(), rh)
            p.setPen(Qt.NoPen)
            p.setBrush(CARD_BG)
            p.drawRoundedRect(r, 10, 10)
            avail = bool(it.get("available"))
            scanned = bool(it.get("scanned"))
            cbr = QRectF(r.left() + 12, r.center().y() - cb / 2, cb, cb)
            if it["on"]:
                p.setBrush(RING_SKY)
                p.drawRoundedRect(cbr, 4, 4)
                p.setPen(QPen(QColor(255, 255, 255), max(1.5, cb * 13 / 90),
                              Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawLine(QPointF(cbr.left() + cb * 0.26, cbr.center().y()),
                           QPointF(cbr.left() + cb * 0.45, cbr.bottom() - cb * 0.28))
                p.drawLine(QPointF(cbr.left() + cb * 0.45, cbr.bottom() - cb * 0.28),
                           QPointF(cbr.right() - cb * 0.24, cbr.top() + cb * 0.30))
            else:
                p.setBrush(Qt.NoBrush)
                _box_col = QColor(205, 207, 215) if (scanned and not avail) else QColor(176, 179, 190)
                p.setPen(QPen(_box_col, 1.5))
                p.drawRoundedRect(cbr, 4, 4)
            p.setPen(Qt.NoPen)
            tx = cbr.right() + 10
            text_w = max(30.0, r.width() - (tx - r.left()) - right_w - 4)
            # 第一行：名称 + 分组标签 + 副作用警示
            p.setFont(nf)
            _ncol = PAGE_TITLE if (avail or not scanned) else QColor(150, 152, 160)
            p.setPen(_ncol)
            _nm = it["name"]
            fm = p.fontMetrics()
            p.drawText(QRectF(tx, r.top() + 5, text_w, 20),
                       Qt.AlignLeft | Qt.AlignVCenter,
                       fm.elidedText(_nm, Qt.ElideRight, int(text_w)))
            nw = min(float(fm.horizontalAdvance(_nm)), text_w)
            gx = tx + nw + 7
            grp = str(it.get("group", ""))
            if grp:
                p.setFont(pf)
                gw = p.fontMetrics().horizontalAdvance(grp) + 12
                if gx + gw <= tx + text_w + 1:
                    bg, fg = CLEAN_GROUP_COLORS.get(grp, CLEAN_GROUP_DEFAULT)
                    pill = QRectF(gx, r.top() + 7, gw, 16)
                    p.setPen(Qt.NoPen)
                    p.setBrush(bg)
                    p.drawRoundedRect(pill, 5, 5)
                    p.setPen(fg)
                    p.drawText(pill, Qt.AlignCenter, grp)
                    gx += gw + 5
                if (it.get("risky") or it.get("warning")) and gx + 14 <= tx + text_w:
                    wb = QRectF(gx, r.top() + 8, 14, 14)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(255, 234, 214))
                    p.drawRoundedRect(wb, 4, 4)
                    p.setPen(QColor(196, 98, 28))
                    p.setFont(pf)
                    p.drawText(wb, Qt.AlignCenter, "!")
            # 第二行：普通项显示说明；有 warning 的项把副作用警示直接标黄显示
            p.setFont(df)
            if it.get("warning"):
                _sub = it["warning"]
                p.setPen(QColor(186, 108, 36))
            else:
                _sub = it["desc"]
                p.setPen(PAGE_DESC)
            p.drawText(QRectF(tx, r.top() + rh * 0.50, text_w, rh * 0.42),
                       Qt.AlignLeft | Qt.AlignTop,
                       p.fontMetrics().elidedText(_sub, Qt.ElideRight, int(text_w)))
            # 右侧：体积 + 条目数
            if not scanned:
                _sz = "…"
            elif it.get("partial"):
                _sz = "≥ " + self._fmt_gb(it["bytes"])
            elif avail and not it["bytes"]:
                _sz = "可清理"
            elif it["bytes"]:
                _sz = self._fmt_gb(it["bytes"])
            else:
                _sz = "0 B"
            p.setFont(zf)
            p.setPen(PAGE_TITLE if it["bytes"] else PAGE_DESC)
            p.drawText(QRectF(r.right() - 12 - right_w, r.top() + 5, right_w, rh * 0.46),
                       Qt.AlignRight | Qt.AlignVCenter, _sz)
            if not scanned:
                _info = "未扫描"
            elif not avail:
                _info = "不可用"
            elif it.get("files"):
                _info = "%d 项" % int(it["files"])
            else:
                _info = ""
            p.setFont(xf)
            p.setPen(PAGE_DESC)
            p.drawText(QRectF(r.right() - 12 - right_w, r.top() + rh * 0.52,
                              right_w, rh * 0.36),
                       Qt.AlignRight | Qt.AlignVCenter, _info)
            self._cln_checks.append((i, cbr))
        content_h = len(items) * (rh + gap) - gap
        self._cln_scroll_max = max(0.0, content_h - la.height())
        self._cln_scroll = min(self._cln_scroll, self._cln_scroll_max)
        p.restore()
        if self._cln_scroll_max > 1:
            self._draw_scrollbar(p, la, self._cln_scroll_max, self._cln_scroll)

    def _paint_clean_confirm(self, p):
        total = sum(i["bytes"] for i in self._cln if i["on"])
        n = sum(1 for i in self._cln if i["on"])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRect(self.rect())
        w = self.width() * 0.34
        h = self.height() * 0.28
        r = QRectF(self._cx - w / 2, self._cy - h / 2, w, h)
        p.setBrush(QColor(252, 252, 253))
        p.setPen(QPen(PAGE_LINE, 1))
        p.drawRoundedRect(r, 16, 16)
        pad = 22.0
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(h * 0.14))
        tf.setWeight(QFont.Bold)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + pad, r.top() + 14, r.width() - 2 * pad, h * 0.18),
                   Qt.AlignLeft | Qt.AlignVCenter, "确认清理")
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(int(h * 0.10))
        p.setFont(nf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + pad, r.top() + h * 0.26, r.width() - 2 * pad, h * 0.14),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "将清理选中的 %d 项，释放 %s。" % (n, self._fmt_gb(total)))
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(h * 0.075))
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(r.left() + pad, r.top() + h * 0.42, r.width() - 2 * pad, h * 0.20),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                   "清理后无法恢复，请确认已保存工作。")
        bw = (r.width() - 2 * pad - 12) / 2
        bh = h * 0.24
        by = r.bottom() - pad - bh
        cancel = QRectF(r.left() + pad, by, bw, bh)
        ok = QRectF(r.left() + pad + bw + 12, by, bw, bh)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(cancel, 10, 10)
        p.setBrush(DANGER)
        p.drawRoundedRect(ok, 10, 10)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(int(bh * 0.5))
        bf.setWeight(QFont.DemiBold)
        p.setFont(bf)
        p.setPen(PAGE_TITLE)
        p.drawText(cancel, Qt.AlignCenter, "取消")
        p.setPen(QColor(255, 255, 255))
        p.drawText(ok, Qt.AlignCenter, "清理")
        self._clean_confirm_btns = (cancel, ok)

    def _bar_only(self, p, r, ratio, col):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(224, 225, 232))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        fw = r.width() * max(0.0, min(1.0, ratio))
        if fw > 1:
            p.setBrush(col)
            p.drawRoundedRect(QRectF(r.left(), r.top(), fw, r.height()), r.height() / 2, r.height() / 2)

    def _fmt_mb(self, mb):
        return ("%.1f GB" % (mb / 1024.0)) if mb >= 1024 else ("%d MB" % int(mb))

    # ---- 内存优化：内存汇总 + 进程占用列表（可滚动）----
    def _paint_memory(self, p, rect):
        content = self._page_frame(p, rect, 2, "Yuhub · 内存释放")
        self._mem_content = content
        if not getattr(self, "_procs_scanned", False):
            self._procs_scanned = True
            import threading
            threading.Thread(target=self._scan_procs, daemon=True).start()
        self._mem_btns = []
        pct = max(0.0, min(1.0, self._cur.get("mem", 0.0)))
        total = self._mem_total or (32.0 * 1024 ** 3)
        used = total * pct
        lf = QFont("Microsoft YaHei")
        lf.setPixelSize(int(rect.height() * 0.024))
        vf = QFont("Microsoft YaHei")
        vf.setPixelSize(int(rect.height() * 0.050))
        vf.setWeight(QFont.Bold)
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.020))
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(int(rect.height() * 0.026))
        nf.setWeight(QFont.DemiBold)
        df = QFont("Microsoft YaHei")
        df.setPixelSize(int(rect.height() * 0.019))
        # 物理内存
        c1h = content.height() * 0.26
        c1 = QRectF(content.left(), content.top(), content.width(), c1h)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(c1, 12, 12)
        p.setFont(lf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(c1.left() + 16, c1.top() + 8, c1.width() - 160, c1h * 0.22),
                   Qt.AlignLeft | Qt.AlignVCenter, "物理内存")
        p.setFont(sf)
        p.drawText(QRectF(c1.left() + 16, c1.top() + c1h * 0.24, c1.width() - 160, c1h * 0.18),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "已用 %s / 共 %s" % (self._fmt_gb(used), self._fmt_gb(total)))
        p.setFont(vf)
        p.setPen(C_MEM)
        p.drawText(QRectF(c1.right() - 150, c1.top() + 6, 134, c1h * 0.32),
                   Qt.AlignRight | Qt.AlignVCenter, "%d%%" % int(round(pct * 100)))
        bar = QRectF(c1.left() + 16, c1.top() + c1h * 0.62,
                     c1.width() - 32, max(8.0, c1h * 0.12))
        self._bar_only(p, bar, pct, C_MEM)
        # 一键优化
        c2h = content.height() * 0.30
        c2 = QRectF(content.left(), c1.bottom() + 10, content.width(), c2h)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(c2, 12, 12)
        p.setFont(lf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(c2.left() + 16, c2.top() + 8, c2.width() - 160, c2h * 0.20),
                   Qt.AlignLeft | Qt.AlignVCenter, "一键优化")
        bw = max(64.0, content.width() * 0.21)
        bh = c2h * 0.34
        br = QRectF(c2.right() - bw - 16, c2.top() + 10, bw, bh)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(130, 160, 185) if self._mem_optimizing else RING_SKY)
        p.drawRoundedRect(br, 10, 10)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(max(8, int(min(bh * 0.42, bw / 5.0))))
        bf.setWeight(QFont.DemiBold)
        p.setFont(bf)
        p.setPen(QColor(255, 255, 255))
        p.drawText(br, Qt.AlignCenter,
                   "优化中…" if self._mem_optimizing else "立即优化")
        self._mem_btns.append(br)
        # 实时状态 / 上次优化结果（按了必须知道在跑、何时结束、释放了多少）
        stf = QFont("Microsoft YaHei")
        stf.setPixelSize(max(9, int(rect.height() * 0.019)))
        p.setFont(stf)
        p.setPen(RING_SKY if self._mem_optimizing else PAGE_DESC)
        _stw = max(40, int(c2.width() - bw - 46))
        p.drawText(QRectF(c2.left() + 16, c2.top() + c2h * 0.24, _stw, c2h * 0.22),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(self._mem_opt_status, Qt.ElideRight, _stw))
        p.setFont(df)
        p.setPen(PAGE_DESC)
        note = ("· 不会结束任何程序：只把闲置内存页交还系统，程序照常运行\n"
                "· 当前最前面的窗口会被跳过，避免操作时卡顿\n"
                "· 含系统级清理（清空备用列表 + 收缩文件缓存）")
        ny = c2.top() + c2h * 0.50
        p.drawText(QRectF(c2.left() + 16, ny,
                          c2.width() - 32, c2.bottom() - ny - 4),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap, note)
        # 进程列表
        la = QRectF(content.left(), c2.bottom() + 10,
                    content.width(), content.bottom() - c2.bottom() - 10)
        self._mem_list = la
        p.setFont(df)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(la.left(), la.top(), la.width(), 18),
                   Qt.AlignLeft | Qt.AlignVCenter, "占用最高的进程")
        p.save()
        p.setClipRect(la.adjusted(0, 20, 0, 0))
        gap = 6.0
        rh = max(26.0, la.height() * 0.12)
        top = la.top() + 20 - self._mem_scroll
        cf = QFont("Microsoft YaHei")
        cf.setPixelSize(int(rect.height() * 0.024))
        mx = max([m for _, m in self._mem_procs] or [1])
        for i, (name, mb) in enumerate(self._mem_procs):
            r = QRectF(la.left(), top + i * (rh + gap), la.width(), rh)
            p.setPen(Qt.NoPen)
            p.setBrush(CARD_BG)
            p.drawRoundedRect(r, 8, 8)
            p.setFont(nf)
            p.setPen(PAGE_TITLE)
            p.drawText(QRectF(r.left() + 12, r.top(), r.width() - 120, rh),
                       Qt.AlignLeft | Qt.AlignVCenter, name)
            p.setFont(cf)
            p.setPen(PAGE_TITLE)
            p.drawText(QRectF(r.right() - 110, r.top(), 98, rh),
                       Qt.AlignRight | Qt.AlignVCenter, self._fmt_mb(mb))
            self._bar_only(p, QRectF(r.left() + 12, r.bottom() - rh * 0.16,
                                    r.width() - 140, max(3.0, rh * 0.08)),
                           mb / mx if mx else 0, C_MEM)
        content_h = len(self._mem_procs) * (rh + gap)
        self._mem_scroll_max = max(0.0, content_h - (la.height() - 20))
        self._mem_scroll = min(self._mem_scroll, self._mem_scroll_max)
        p.restore()
        if self._mem_scroll_max > 1:
            self._draw_scrollbar(p, la, self._mem_scroll_max, self._mem_scroll)

    # ---- 多线程下载：输入占位 + 任务列表（进度条）----
    def _paint_download(self, p, rect):
        content = self._page_frame(p, rect, 4, "Yuhub · 下载任务")
        self._dl_content = content
        self._dl_btns = []
        self._dl_cancel_btns = []
        self._dl_dir_btn = None
        self._dl_dir_rect = None
        ih = content.height() * 0.12
        inp = QRectF(content.left(), content.top(),
                     content.width() - content.width() * 0.22 - 10, ih)
        self._dl_input_rect = inp       # 搜索/链接框：可点击直接唤起输入
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(inp, 10, 10)
        f = QFont("Microsoft YaHei")
        f.setPixelSize(int(rect.height() * 0.024))
        p.setFont(f)
        p.setPen(PAGE_DESC)
        p.drawText(inp.adjusted(14, 0, -14, 0), Qt.AlignLeft | Qt.AlignVCenter, "粘贴下载链接…")
        bw = content.width() * 0.22
        br = QRectF(inp.right() + 10, inp.top(), bw, ih)
        p.setPen(Qt.NoPen)
        p.setBrush(RING_SKY)
        p.drawRoundedRect(br, 10, 10)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(int(ih * 0.42))
        bf.setWeight(QFont.DemiBold)
        p.setFont(bf)
        p.setPen(QColor(255, 255, 255))
        p.drawText(br, Qt.AlignCenter, "新建下载")
        self._dl_btns.append(br)
        # 自动线程说明（旧版：线程=本机逻辑处理器数，不支持分块自动降级）
        hf = QFont("Microsoft YaHei")
        hf.setPixelSize(int(rect.height() * 0.019))
        p.setFont(hf)
        p.setPen(PAGE_DESC)
        try:
            from downloader import describe_auto_threads
            hint = describe_auto_threads() + "，服务器不支持分块时自动降级单线程"
        except Exception:                              # noqa: BLE001
            hint = "线程数自动取本机逻辑处理器数；不支持分块时自动降级单线程"
        p.drawText(QRectF(content.left() + 4, inp.bottom() + 2,
                          content.width() - 8, content.height() * 0.05),
                   Qt.AlignLeft | Qt.AlignVCenter, hint)
        # 保存位置行：当前目录（中间省略）+「选择目录」按钮
        drh = max(30.0, content.height() * 0.095)
        dr = QRectF(content.left(), inp.bottom() + content.height() * 0.062,
                    content.width(), drh)
        self._dl_dir_rect = dr
        p.save()
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(CARD_BG)
        p.drawRoundedRect(dr, 10, 10)
        p.restore()
        p.setFont(hf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(dr.left() + 14, dr.top(), 66, drh),
                   Qt.AlignLeft | Qt.AlignVCenter, "保存到：")
        dbw = max(78.0, content.width() * 0.16)
        dbr = QRectF(dr.right() - dbw - 6, dr.top() + 4,
                     dbw, max(22.0, drh - 8))
        df = QFont("Microsoft YaHei")
        df.setPixelSize(max(11, int(drh * 0.40)))
        df.setWeight(QFont.DemiBold)
        p.setFont(df)
        p.setPen(PAGE_TITLE)
        _dpath = self._dl_save_dir()
        _dtext = p.fontMetrics().elidedText(
            _dpath, Qt.ElideMiddle, int(max(60.0, dbr.left() - dr.left() - 76)))
        p.drawText(QRectF(dr.left() + 76, dr.top(),
                          max(60.0, dbr.left() - dr.left() - 80), drh),
                   Qt.AlignLeft | Qt.AlignVCenter, _dtext)
        p.setPen(Qt.NoPen)
        p.setBrush(RING_SKY)
        p.drawRoundedRect(dbr, 8, 8)
        p.setFont(df)
        p.setPen(QColor(255, 255, 255))
        p.drawText(dbr, Qt.AlignCenter, "选择目录")
        self._dl_dir_btn = dbr
        # 下载记录标题 + 清空按钮
        ltop = dr.bottom() + content.height() * 0.032
        lf = QFont("Microsoft YaHei")
        lf.setPixelSize(int(rect.height() * 0.022))
        lf.setWeight(QFont.DemiBold)
        p.setFont(lf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(content.left(), ltop, content.width() - 120, 24),
                   Qt.AlignLeft | Qt.AlignVCenter, "下载记录")
        clr = QRectF(content.right() - 104, ltop, 104, 24)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(CARD_BG)
        p.drawRoundedRect(clr, 8, 8)
        p.setFont(hf)
        p.setPen(PAGE_DESC)
        p.drawText(clr, Qt.AlignCenter, "清空记录")
        self._dl_clear = clr
        la = QRectF(content.left(), ltop + 28,
                    content.width(), content.bottom() - (ltop + 28))
        self._dl_list = la
        p.save()
        p.setClipRect(la)
        top = la.top() - self._dl_scroll
        rh = la.height() * 0.20
        gap = 10.0
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(int(rect.height() * 0.026))
        nf.setWeight(QFont.DemiBold)
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.021))
        for i, tk in enumerate(self._dl_tasks):
            r = QRectF(la.left(), top + i * (rh + gap), la.width(), rh)
            p.setPen(Qt.NoPen)
            p.setBrush(CARD_BG)
            p.drawRoundedRect(r, 10, 10)
            p.setFont(nf)
            p.setPen(PAGE_TITLE)
            p.drawText(QRectF(r.left() + 14, r.top() + 6, r.width() - 170, rh * 0.34),
                       Qt.AlignLeft | Qt.AlignVCenter, tk["name"])
            p.setFont(sf)
            p.setPen(PAGE_DESC)
            info = "%s · %s · %s" % (tk.get("size", ""), tk["state"], tk["speed"])
            p.drawText(QRectF(r.left() + 14, r.top() + rh * 0.38, r.width() - 170, rh * 0.26),
                       Qt.AlignLeft | Qt.AlignVCenter, info)
            # 右上：未完成=取消，已完成=打开
            cbw = r.width() * 0.10
            cbh = rh * 0.34
            cbr = QRectF(r.right() - cbw - 10, r.top() + 6, cbw, cbh)
            done = tk["frac"] >= 1 or tk.get("state") in ("失败", "已取消")
            col2 = DANGER
            p.setPen(QPen(col2, 1.4))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cbr, 6, 6)
            p.setPen(col2)
            p.setFont(sf)
            p.drawText(cbr, Qt.AlignCenter, "删除" if done else "取消")
            self._dl_cancel_btns.append((i, cbr))
            bar = QRectF(r.left() + 14, r.top() + rh * 0.72, r.width() - 28, rh * 0.18)
            p.setPen(Qt.NoPen)
            self._bar_only(p, bar, tk["frac"],
                           QColor(80, 190, 120) if tk["frac"] >= 1 else RING_SKY)
            p.setFont(sf)
            p.setPen(PAGE_TITLE)
            p.drawText(bar, Qt.AlignRight | Qt.AlignVCenter, "%d%%" % int(tk["frac"] * 100))
        content_h = len(self._dl_tasks) * (rh + gap)
        self._dl_scroll_max = max(0.0, content_h - la.height())
        self._dl_scroll = min(self._dl_scroll, self._dl_scroll_max)
        p.restore()
        if self._dl_scroll_max > 1:
            self._draw_scrollbar(p, la, self._dl_scroll_max, self._dl_scroll)

    # ---- 网络加速：GitHub + Steam 直连 hosts 引擎 ----
    def _accel_status_path(self):
        return os.path.join(_accel_dir(), "status.json")

    def _accel_dirty_path(self):
        return os.path.join(_accel_dir(), "hosts_dirty")

    def _accel_recover_if_needed(self):
        """上次内核异常退出留下的 hosts 脏块：结束残留进程并还原 hosts。"""
        if getattr(self, "_accel_recover_checked", False):
            return
        self._accel_recover_checked = True
        try:
            dp = self._accel_dirty_path()
            if self._accel_proc is not None or not os.path.isfile(dp):
                return
            try:
                with open(dp, "r", encoding="utf-8") as fp:
                    old_pid = int((fp.read() or "0").strip() or 0)
            except Exception:
                old_pid = 0
            if old_pid > 0:
                try:
                    import ctypes
                    k32 = ctypes.windll.kernel32
                    k32.OpenProcess.restype = ctypes.c_void_p
                    h = k32.OpenProcess(0x0001, False, old_pid)
                    if h:
                        k32.TerminateProcess(ctypes.c_void_p(h), 1)
                        k32.CloseHandle(ctypes.c_void_p(h))
                except Exception:
                    pass
            exe = self._accel_exe()
            if exe:
                import subprocess
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run([exe, "hosts-clean"], capture_output=True,
                               timeout=15, creationflags=flags)
            self._accel_on = False
            self._accel_status = {"state": "stopped",
                                  "message": "检测到上次加速异常退出，已还原 hosts"}
            self._accel_nodes = []
        except Exception:
            pass

    def _accel_is_running(self):
        """网络加速是否正在运行（环形指示灯/页面状态共用判据）。"""
        if not getattr(self, "_accel_on", False):
            return False
        st = str((getattr(self, "_accel_status", {}) or {}).get("state") or "")
        return st in ("starting", "probing", "active", "degraded")

    def _accel_poll_status(self, force=False):
        """节流读取 status.json；内核进程退出/文件陈旧时不让界面假装已加速。"""
        now = time.monotonic()
        if not force and now - getattr(self, "_accel_last_poll", 0.0) < 0.35:
            return
        self._accel_last_poll = now
        import json
        died = False
        exit_code = None
        proc = getattr(self, "_accel_proc", None)
        target_pid = None
        if proc is not None:
            rc = proc.poll()
            if rc is not None:
                exit_code = rc
                self._accel_proc = None
                died = True
                proc = None
            else:
                target_pid = getattr(proc, "pid", None)
        st = None
        try:
            with open(self._accel_status_path(), "r", encoding="utf-8") as fp:
                tmp = json.load(fp)
            if isinstance(tmp, dict):
                if target_pid is None or tmp.get("pid") in (None, 0, target_pid):
                    st = tmp
        except Exception:
            st = None
        if st is not None:
            if died and st.get("state") in (None, "", "starting", "probing",
                                            "active", "degraded"):
                st = dict(st)
                st["state"] = "failed"
                st["message"] = st.get("message") or ("加速内核已退出（代码 %s）" % exit_code)
            if self._accel_proc is None and not self._accel_on and st.get("state") in (
                    "starting", "probing", "active", "degraded"):
                st = dict(st)
                st["state"] = "stopped"
                st["message"] = "加速未开启"
                st["domains"] = []
                st["hosts_applied"] = 0
            self._accel_status = st
            ns = st.get("domains")
            self._accel_nodes = [n for n in ns if isinstance(n, dict)] if isinstance(ns, list) else []
            if died:
                self._accel_on = False
        elif died:
            self._accel_on = False
            self._accel_status = {"state": "failed",
                                  "message": "加速内核已退出（代码 %s）" % exit_code}
            self._accel_nodes = []

    def _paint_accel(self, p, rect):
        """网络加速：GitHub + Steam 直连 hosts 引擎（真实状态 + 节点表）。"""
        content = self._page_frame(p, rect, 7, "Yuhub · hosts 加速")
        self._accel_content = content
        self._accel_retest_btn = None
        self._accel_target_btns = {}
        self._accel_recover_if_needed()
        self._accel_poll_status()
        st = getattr(self, "_accel_status", {}) or {}
        state = str(st.get("state") or "stopped")
        nodes = list(getattr(self, "_accel_nodes", []) or [])
        tgt = dict(getattr(self, "_accel_targets", {"github": True, "steam": True}))
        sel_n = ((21 if tgt.get("github", True) else 0)
                 + (22 if tgt.get("steam", True) else 0))
        if state == "tested":
            state = "stopped"
        if not self._accel_on and state in ("starting", "probing"):
            state = "stopped"

        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(max(10, int(rect.height() * 0.017)))
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(max(12, int(rect.height() * 0.020)))
        tf.setWeight(QFont.DemiBold)

        # ---- 顶部状态卡 ----
        sh = 64.0
        s = QRectF(content.left(), content.top(), content.width(), sh)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(s, 10, 10)
        if state == "active":
            title, tcol = "● Hosts 直连加速运行中", QColor(46, 160, 90)
        elif state in ("starting", "probing"):
            title, tcol = "● 正在测试加速节点…", QColor(200, 130, 30)
        elif state == "degraded":
            title, tcol = "● 部分核心域名失效，正在自动修复…", QColor(200, 130, 30)
        elif state == "failed":
            title, tcol = "● 加速不可用", QColor(210, 70, 70)
        else:
            title, tcol = "● 加速未开启", PAGE_TITLE
        p.setFont(tf)
        p.setPen(tcol)
        p.drawText(QRectF(s.left() + 12, s.top() + 4, s.width() - 130, 24),
                   Qt.AlignLeft | Qt.AlignVCenter, title)
        sw = QRectF(s.right() - 56, s.top() + 6, 44, 22)
        self._draw_switch(p, sw, self._accel_on)
        self._accel_toggle = sw

        msg = str(st.get("message") or "")
        meta_bits = []
        if state in ("active", "degraded"):
            ha = st.get("hosts_applied")
            total = len(nodes) if nodes else sel_n
            if ha is not None:
                meta_bits.append("接管 %s/%d 个域名" % (ha, total))
            co, ct = st.get("core_ok"), st.get("core_total")
            if co is not None and ct:
                meta_bits.append("核心巡检 %s/%s" % (co, ct))
            upd = st.get("updated")
            if upd:
                try:
                    meta_bits.append("更新 " + time.strftime(
                        "%H:%M:%S", time.localtime(int(upd))))
                except Exception:
                    pass
        elif state in ("starting", "probing") and nodes:
            meta_bits.append("已完成 %d 个域名" % len(nodes))
        if sel_n == 0 and state == "stopped":
            msg = "未选择加速项目：请先选择 GitHub 或 Steam，未选择时无法加速"
        elif state == "stopped" and not msg:
            _parts = []
            if tgt.get("github", True):
                _parts.append("GitHub（21 个域名）")
            if tgt.get("steam", True):
                _parts.append("Steam（22 个域名）")
            msg = ("开启后将接管 " + " + ".join(_parts) +
                   "：直连 hosts 选优，不改系统 DNS / 系统代理、不装 CA")
        x0 = s.left() + 12
        w0 = s.width() - 24
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(x0, s.top() + 29, w0, 16), Qt.AlignLeft | Qt.AlignVCenter,
                   p.fontMetrics().elidedText(msg, Qt.ElideRight, int(w0)))
        if meta_bits:
            p.setPen(QColor(110, 112, 122))
            p.drawText(QRectF(x0, s.top() + 45, w0, 15),
                       Qt.AlignLeft | Qt.AlignVCenter, " · ".join(meta_bits))

        # ---- 加速项目选择（GitHub / Steam；都不选时无法加速） ----
        tr_y = s.bottom() + 6
        tr_h = 26.0
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(content.left(), tr_y, 56, tr_h),
                   Qt.AlignLeft | Qt.AlignVCenter, "加速项目")
        tx = content.left() + 60
        for key, label in (("github", "GitHub"), ("steam", "Steam")):
            on_t = bool(tgt.get(key, True))
            br = QRectF(tx, tr_y, 84.0, tr_h)
            p.setPen(QPen(QColor(24, 122, 184) if on_t else PAGE_LINE, 1.2))
            p.setBrush(QColor(24, 122, 184) if on_t else QColor(255, 255, 255))
            p.drawRoundedRect(br, 8, 8)
            p.setFont(sf)
            p.setPen(QColor(255, 255, 255) if on_t else PAGE_DESC)
            p.drawText(br, Qt.AlignCenter, label)
            self._accel_target_btns[key] = br
            tx += 92.0
        if sel_n == 0:
            p.setPen(QColor(210, 70, 70))
            p.drawText(QRectF(tx + 2, tr_y, content.right() - tx - 2, tr_h),
                       Qt.AlignLeft | Qt.AlignVCenter, "未选择项目，无法加速")

        # ---- 节点列表卡 ----
        lst_top = tr_y + tr_h + 6
        la = QRectF(content.left(), lst_top, content.width(),
                    max(10.0, content.bottom() - lst_top))
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(la, 10, 10)
        p.setFont(tf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(la.left() + 12, la.top() + 4, 240, 24),
                   Qt.AlignLeft | Qt.AlignVCenter, "加速域名节点")
        rb = QRectF(la.right() - 88, la.top() + 5, 76, 22)
        p.setPen(QPen(RING_SKY, 1.0))
        p.setBrush(QColor(233, 242, 254))
        p.drawRoundedRect(rb, 6, 6)
        p.setFont(sf)
        p.setPen(QColor(24, 122, 184))
        p.drawText(rb, Qt.AlignCenter, "重新测速")
        self._accel_retest_btn = rb

        la_w = la.width()
        xh = la.left() + 14
        wh = max(140.0, la_w * 0.42)
        xip = xh + wh
        wip = max(90.0, la_w * 0.22)
        xms = xip + wip
        wms = max(52.0, la_w * 0.12)
        xst = xms + wms
        wst = max(44.0, la.right() - 14 - xst)
        hy = la.top() + 32
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(xh, hy, wh, 16), Qt.AlignLeft | Qt.AlignVCenter, "域名")
        p.drawText(QRectF(xip, hy, wip, 16), Qt.AlignLeft | Qt.AlignVCenter, "优选 IP")
        p.drawText(QRectF(xms, hy, wms, 16), Qt.AlignLeft | Qt.AlignVCenter, "延迟")
        p.drawText(QRectF(xst, hy, wst, 16), Qt.AlignRight | Qt.AlignVCenter, "状态")
        rows_area = QRectF(la.left(), hy + 19, la.width(),
                           max(10.0, la.bottom() - (hy + 19) - 4))
        self._accel_rows = rows_area
        rh, gap = 27.0, 3.0
        content_h = len(nodes) * (rh + gap)
        self._accel_scroll_max = max(0.0, content_h - rows_area.height())
        if self._accel_scroll > self._accel_scroll_max:
            self._accel_scroll = self._accel_scroll_max
        top = rows_area.top() - self._accel_scroll

        p.save()
        p.setClipRect(rows_area)
        if not nodes:
            p.setFont(sf)
            p.setPen(PAGE_DESC)
            if state in ("starting", "probing"):
                ph = "正在并发测试加速节点，请稍候…"
            elif state == "failed":
                ph = msg or "没有通过复验的可用节点（未修改 hosts）"
            elif sel_n == 0:
                ph = "未选择加速项目：请先勾选 GitHub 或 Steam（都不选无法加速）"
            else:
                ph = "尚未测速：打开右上角开关开始 hosts 直连加速"
            p.drawText(rows_area, Qt.AlignCenter,
                       p.fontMetrics().elidedText(ph, Qt.ElideRight,
                                                  int(rows_area.width() - 24)))
        else:
            rf = QFont("Microsoft YaHei")
            rf.setPixelSize(max(10, int(rect.height() * 0.0175)))
            mf = QFont("Consolas")
            mf.setPixelSize(max(9, int(rect.height() * 0.0165)))
            state_map = {
                "GOOD": ("可用", QColor(46, 160, 90)),
                "WEAK": ("受限", QColor(200, 130, 30)),
                "BAD": ("不可用", QColor(210, 70, 70)),
                "FAIL": ("失败", QColor(210, 70, 70)),
                "--": ("待测", PAGE_DESC),
            }
            for i, n in enumerate(nodes):
                r = QRectF(la.left() + 8, top + i * (rh + gap), la.width() - 16, rh)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(248, 249, 252))
                p.drawRoundedRect(r, 6, 6)
                host = str(n.get("host", ""))
                ip = str(n.get("ip", "")) or "—"
                ms = int(n.get("ms", 0) or 0)
                stt = str(n.get("state", "--"))
                label, col = state_map.get(stt, (stt, PAGE_DESC))
                p.setFont(rf)
                p.setPen(PAGE_TITLE)
                p.drawText(QRectF(xh, r.top(), wh - 8, rh),
                           Qt.AlignLeft | Qt.AlignVCenter,
                           p.fontMetrics().elidedText(host, Qt.ElideRight, int(wh - 10)))
                p.setFont(mf)
                p.setPen(QColor(70, 74, 86) if ip != "—" else PAGE_DESC)
                p.drawText(QRectF(xip, r.top(), wip - 6, rh),
                           Qt.AlignLeft | Qt.AlignVCenter, ip)
                p.setFont(rf)
                p.setPen(PAGE_DESC)
                p.drawText(QRectF(xms, r.top(), wms - 4, rh),
                           Qt.AlignLeft | Qt.AlignVCenter,
                           ("%d ms" % ms) if ms > 0 else "—")
                p.setPen(col)
                p.drawText(QRectF(xst, r.top(), wst, rh),
                           Qt.AlignRight | Qt.AlignVCenter, label)
        p.restore()
        if self._accel_scroll_max > 1:
            self._draw_scrollbar(p, rows_area, self._accel_scroll_max, self._accel_scroll)

    def _paint_lan(self, p, rect):
        """异地联机（1.1.9）：上=房间设置；下左=在线成员；下右=链路日志。"""
        content = self._page_frame(p, rect, 6, "Yuhub · 异地联机")
        self._lan_content = content
        self._lan_menu_items = []
        self._lan_member_copy = []
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.019))
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(rect.height() * 0.021))
        tf.setWeight(QFont.DemiBold)
        vf = QFont("Microsoft YaHei")
        vf.setPixelSize(int(rect.height() * 0.026))
        vf.setWeight(QFont.Bold)
        # ---------- 上：房间设置（三行，宽度自适应）----------
        top = QRectF(content.left(), content.top(), content.width(), content.height() * 0.60)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(top, 12, 12)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(top.left() + 16, top.top() + 8, 140, 22),
                   Qt.AlignLeft | Qt.AlignVCenter, "跨网房间")
        p.setFont(sf)
        p.setPen(QColor(90, 200, 140) if self._lan_on else PAGE_DESC)
        p.drawText(QRectF(top.right() - 120, top.top() + 8, 104, 22),
                   Qt.AlignRight | Qt.AlignVCenter,
                   "● 已进入" if self._lan_on else "● 未进入")
        pad = 16.0
        W = top.width() - 2 * pad
        rh = 28.0
        y = top.top() + 34
        # 行1：昵称 / 房间码 / 随机
        x = top.left() + pad
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(x, y, 40, rh), Qt.AlignLeft | Qt.AlignVCenter, "昵称")
        x += 40
        nw = (W - 40 * 2 - 44 - 20) * 0.44
        nk = QRectF(x, y, nw, rh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(nk, 7, 7)
        p.setPen(PAGE_TITLE)
        p.drawText(nk.adjusted(8, 0, -8, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   self._nickname or "未设置")
        x += nw + 20
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(x, y, 44, rh), Qt.AlignLeft | Qt.AlignVCenter, "房间码")
        x += 44
        cw2 = W - (x - top.left() - pad) - 48
        ri = QRectF(x, y, cw2, rh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(ri, 7, 7)
        p.setPen(PAGE_TITLE if self._room_code else PAGE_DESC)
        p.drawText(ri.adjusted(8, 0, -8, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   self._room_code or "填写或随机")
        self._lan_room_input = ri
        gi = QRectF(ri.right() + 6, y + 3, 40, rh - 6)
        p.setPen(QPen(RING_SKY, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(gi, 6, 6)
        p.setPen(RING_SKY_INK)
        p.drawText(gi, Qt.AlignCenter, "随机")
        self._lan_gen = gi
        # 行2：密码 / 节点 / 端口
        y2 = y + rh + 8
        x = top.left() + pad
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(x, y2, 40, rh), Qt.AlignLeft | Qt.AlignVCenter, "密码")
        x += 40
        pw = W * 0.24
        pi = QRectF(x, y2, pw, rh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(pi, 7, 7)
        p.setPen(PAGE_TITLE if self._lan_pwd_val else PAGE_DESC)
        p.drawText(pi.adjusted(8, 0, -8, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   ("•" * min(10, len(self._lan_pwd_val))) if self._lan_pwd_val else "必填，至少 4 位")
        self._lan_pwd = pi
        x += pw + 18
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(x, y2, 34, rh), Qt.AlignLeft | Qt.AlignVCenter, "节点")
        x += 34
        nw2 = W * 0.30
        nb = QRectF(x, y2, nw2, rh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(nb, 7, 7)
        try:
            from etier import NODE_CHOICES
            _nm = "自动" if self._lan_node == "auto" else dict(
                (k, l) for k, l, _a in NODE_CHOICES).get(self._lan_node, "自动")
        except Exception:                              # noqa: BLE001
            _nm = "自动"
        p.setPen(PAGE_TITLE)
        p.drawText(nb.adjusted(8, 0, -22, 0), Qt.AlignLeft | Qt.AlignVCenter, _nm)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(nb.right() - 18, y2, 16, rh), Qt.AlignCenter, "▾")
        self._lan_node_btn = nb
        x += nw2 + 10
        pb = QRectF(x, y2, top.right() - pad - x, rh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(pb, 7, 7)
        p.setPen(PAGE_TITLE)
        p.drawText(pb.adjusted(8, 0, -20, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   "%s" % ("纯IP" if not self._lan_port_val else self._lan_port_val))
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(pb.right() - 18, y2, 16, rh), Qt.AlignCenter, "▾")
        self._lan_port_btn = pb
        # 行3：进入/退出 + 本机地址 + 复制
        y3 = y2 + rh + 8
        jb = QRectF(top.left() + pad, y3, min(110.0, W * 0.24), rh)
        p.setPen(Qt.NoPen)
        p.setBrush(DANGER if self._lan_on else RING_SKY)
        p.drawRoundedRect(jb, 8, 8)
        p.setPen(QColor(255, 255, 255))
        p.drawText(jb, Qt.AlignCenter, "退出房间" if self._lan_on else "进入房间")
        self._lan_join_btn = jb
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(jb.right() + 14, y3, top.right() - 90 - jb.right() - 14, rh),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "本机 %s:%s" % (self._lan_ip, self._lan_port_val or ""))
        cp = QRectF(top.right() - pad - 64, y3 + 2, 64, rh - 4)
        p.setPen(QPen(RING_SKY, 1))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(cp, 6, 6)
        p.setPen(RING_SKY_INK)
        p.drawText(cp, Qt.AlignCenter, "复制")
        self._lan_copy_btn = cp
        # ---------- 下：左成员 / 右日志 ----------
        by = top.bottom() + 10
        bh = content.bottom() - by
        mw = content.width() * 0.60
        mc = QRectF(content.left(), by, mw, bh)
        lc = QRectF(content.left() + mw + 10, by, content.width() - mw - 10, bh)
        # 成员
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(mc, 12, 12)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(mc.left() + 14, mc.top() + 8, 130, 22),
                   Qt.AlignLeft | Qt.AlignVCenter, "在线成员")
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(mc.right() - 70, mc.top() + 8, 56, 22),
                   Qt.AlignRight | Qt.AlignVCenter, "%d 人" % len(self._lan_members))
        p.save()
        p.setClipRect(mc.adjusted(0, 32, 0, 0))
        yy = mc.top() + 34 - self._lan_scroll
        if not self._lan_members:
            p.setFont(sf)
            p.setPen(PAGE_DESC)
            p.drawText(QRectF(mc.left(), mc.top() + 44, mc.width(), 30),
                       Qt.AlignCenter, "进入房间后，这里显示同房间成员（每 0.5 秒刷新）")
        for m in self._lan_members:
            r = QRectF(mc.left() + 10, yy, mc.width() - 20, 34)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(246, 247, 250))
            p.drawRoundedRect(r, 8, 8)
            # 头像：昵称首字 + 按名字稳定取色
            av = 24.0
            ar = QRectF(r.left() + 8, r.center().y() - av / 2, av, av)
            nm0 = m.get("name", "?")
            h = sum(ord(c) for c in nm0) % 6
            p.setBrush(QColor(*[(90, 150, 235), (110, 190, 140), (235, 150, 90),
                                (200, 120, 200), (235, 190, 90), (120, 170, 235)][h]))
            p.drawEllipse(ar)
            p.setFont(sf)
            p.setPen(QColor(255, 255, 255))
            p.drawText(ar, Qt.AlignCenter, nm0[:1])
            tx = ar.right() + 10
            p.setFont(tf)
            p.setPen(PAGE_TITLE)
            p.drawText(QRectF(tx, r.top() + 3, r.width() - 170, 16),
                       Qt.AlignLeft | Qt.AlignVCenter, nm0)
            # 异地联机成员列表不显示任何备注标签（备注只在虚拟房间页出现）。
            p.setFont(sf)
            p.setPen(PAGE_DESC)
            p.drawText(QRectF(tx, r.top() + 18, r.width() - 150, 14),
                       Qt.AlignLeft | Qt.AlignVCenter, m.get("ip", ""))
            p.setPen(PAGE_DESC)
            p.drawText(QRectF(r.right() - 118, r.top(), 56, 34),
                       Qt.AlignRight | Qt.AlignVCenter, m.get("ping", "—"))
            cpb = QRectF(r.right() - 52, r.top() + 9, 42, 16)
            p.setPen(QPen(RING_SKY, 1))
            p.setBrush(QColor(255, 255, 255))
            p.drawRoundedRect(cpb, 5, 5)
            p.setPen(RING_SKY_INK)
            p.drawText(cpb, Qt.AlignCenter, "复制")
            self._lan_member_copy.append((m.get("ip", ""), cpb))
            if int(m.get("ss") or 0) > 0:
                wb = QRectF(r.right() - 98, r.top() + 9, 42, 16)
                p.setPen(Qt.NoPen)
                p.setBrush(RING_SKY)
                p.drawRoundedRect(wb, 5, 5)
                p.setPen(QColor(255, 255, 255))
                p.drawText(wb, Qt.AlignCenter, "观看")
                self._lan_member_view.append(
                    (m.get("ip", ""), int(m.get("ss") or 0), m.get("token", ""), wb))
            yy += 38
        p.restore()
        ch_ = len(self._lan_members) * 38
        self._lan_scroll_max = max(0.0, ch_ - (mc.height() - 34))
        self._lan_scroll = min(self._lan_scroll, self._lan_scroll_max)
        # 日志
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(lc, 12, 12)
        p.setFont(tf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(lc.left() + 14, lc.top() + 8, lc.width() - 28, 22),
                   Qt.AlignLeft | Qt.AlignVCenter, "链路日志")
        p.setFont(sf)
        yy = lc.top() + 34
        rows = self._lan_log[-9:] or ["进入房间后显示 EasyTier 链路日志"]
        for row in rows:
            p.setPen(QColor(150, 154, 164) if not self._lan_on else PAGE_DESC)
            p.drawText(QRectF(lc.left() + 14, yy, lc.width() - 28, 16),
                       Qt.AlignLeft | Qt.AlignVCenter, str(row)[:60])
            yy += 17
        # 节点菜单打开 → 每 5s 测一次；关闭 → 停测，保留上一次结果
        try:
            if self._lan_menu == "node":
                if not self._node_timer.isActive():
                    self._node_timer.start()
                    self._probe_nodes()
            elif self._node_timer.isActive():
                self._node_timer.stop()
        except Exception:                              # noqa: BLE001
            pass
        # 下拉列表浮层（节点/端口）
        if self._lan_menu in ("node", "port"):
            anchor = self._lan_node_btn if self._lan_menu == "node" else self._lan_port_btn
            if self._lan_menu == "node":
                opts = ["自动（选延迟最低的中继）"]
                try:
                    from etier import NODE_CHOICES
                    try:
                        import warmup
                        _rtt = warmup.STATE.get("nodes") or {}
                    except Exception:                  # noqa: BLE001
                        _rtt = {}
                    for _k, _l, _a in NODE_CHOICES:
                        if _k == "auto":
                            continue
                        _r = _rtt.get(_k)
                        opts.append(("%s（%dms）" % (_l, _r)) if isinstance(_r, (int, float))
                                    else _l)
                except Exception:                      # noqa: BLE001
                    pass
            else:
                opts = [game_label(n, pv) for n, pv in GAME_PORTS]
            ih2 = 20.0
            n = len(opts)
            cols = 2 if n > 6 else 1
            rows = (n + cols - 1) // cols
            mw2 = 210.0 if cols == 2 else 190.0
            av = content.bottom() - (anchor.bottom() + 12)
            mx = min(anchor.left(), content.right() - mw2 - 10)   # 右边贴页时左移，防裁
            mb = QRectF(mx, anchor.bottom() + 4, mw2,
                        min(ih2 * rows + 8, av))
            p.setPen(QPen(QColor(90, 92, 104), 1))
            p.setBrush(QColor(255, 255, 255))
            p.drawRoundedRect(mb, 8, 8)
            cw3 = (mb.width() - 8) / cols
            for k, t in enumerate(opts):
                col, row = k // rows, k % rows
                r = QRectF(mb.left() + 4 + col * cw3, mb.top() + 4 + row * ih2,
                           cw3 - 2, ih2 - 2)
                if r.bottom() > mb.bottom():
                    continue
                p.setFont(sf)
                p.setPen(PAGE_TITLE)
                txt = t if len(t) <= 13 else t[:12] + "…"
                if self._lan_menu == "node":
                    if k == 0:
                        if not self._lan_nodes:
                            txt = "● " + txt      # 自动只一个：未选具体时勾自动
                    else:
                        try:
                            from etier import NODE_CHOICES
                            _keys = [kk for kk, _l, _a in NODE_CHOICES if kk != "auto"]
                            _kk = _keys[k - 1] if k - 1 < len(_keys) else ""
                        except Exception:          # noqa: BLE001
                            _kk = ""
                        if _kk in self._lan_nodes:
                            txt = "● " + txt
                p.drawText(r.adjusted(6, 0, -6, 0), Qt.AlignLeft | Qt.AlignVCenter, txt)
                self._lan_menu_items.append((k, r))

    def _paint_share(self, p, rect):
        """虚拟房间：满屏画面 + 悬浮工具条 + 聊天/云盘/成员浮层。"""
        if getattr(self, "_is_fullscreen", False):
            # 全屏：不画页面标题栏/卡片边框，用整块 rect 作为画面区
            content = QRectF(rect.left(), rect.top(), rect.width(), rect.height())
        else:
            content = self._page_frame(p, rect, 5, "Yuhub · 虚拟房间")
        self._share_content = content
        self._share_btns = []
        self._share_q_items = []
        self._disk_dl_btns = []
        self._drawer_btns = {}
        self._disk_add = None
        self._drawer_close = None
        self._content_btns = []
        self._content_refresh = None
        self._share_member_view = []
        # 每帧重建：不清空会导致打开成员云盘后命中区无限增长（内存泄漏 + 遍历变慢）
        self._disk_member_btns = []
        self._disk_member_dl = []
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.017))
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(rect.height() * 0.020))
        tf.setWeight(QFont.DemiBold)
        video = QRectF(content.left(), content.top(), content.width(), content.height())
        self._share_video = video
        p.setPen(QPen(QColor(30, 30, 36), 1))
        p.setBrush(QColor(10, 10, 13))
        p.drawRoundedRect(video, 12, 12)
        p.setFont(tf)
        p.setPen(QColor(110, 114, 126))
        p.drawText(video, Qt.AlignCenter,
                   ("● 正在共享 · 房间 %s" % (self._room_code or "—")) if self._share_on
                   else "虚拟房间画面")
        # 画面优先级：观看端帧 > 自己共享的本地预览
        _wimg = getattr(self, "_watch_img", None)
        if _wimg is not None and not _wimg.isNull():
            p.drawImage(video, _wimg)
        elif getattr(self, "_share_on", False):
            _prev = getattr(self, "_share_prev", None)
            if _prev is not None and not _prev.isNull():
                p.drawImage(video, _prev)
        # 顶部条
        th = 34.0
        tb = QRectF(video.left() + 10, video.top() + 10, video.width() - 20, th)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 26, 180))
        p.drawRoundedRect(tb, 8, 8)
        p.setFont(sf)
        p.setPen(QColor(90, 200, 140) if self._share_on else QColor(170, 172, 182))
        p.drawText(QRectF(tb.left() + 10, tb.top(), 120, th),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "● 共享中" if self._share_on else "● 未共享")
        bh, gp = 22.0, 6.0
        bw = 74.0
        x = tb.right() - 10 - bw
        btn = QRectF(x, tb.top() + (th - bh) / 2, bw, bh)
        p.setPen(Qt.NoPen)
        p.setBrush(DANGER if self._share_on else RING_SKY)
        p.drawRoundedRect(btn, 6, 6)
        p.setFont(sf)
        p.setPen(QColor(255, 255, 255))
        p.drawText(btn, Qt.AlignCenter, "关闭房间" if self._share_on else "开启房间")
        self._share_start_btn = btn
        x -= 84 + gp
        qb = QRectF(x, tb.top() + (th - bh) / 2, 84, bh)
        p.setPen(QPen(QColor(90, 92, 104), 1))
        p.setBrush(QColor(38, 38, 46))
        p.drawRoundedRect(qb, 6, 6)
        p.setPen(QColor(220, 222, 230))
        try:
            from screenshare import QUALITY_PRESETS
            qname = QUALITY_PRESETS[self._share_quality % len(QUALITY_PRESETS)][0]
        except Exception:                              # noqa: BLE001
            qname = ["1080p", "720p", "540p", "360p"][self._share_quality % 4]
        p.drawText(qb, Qt.AlignCenter, qname + " ▾")
        self._share_q_btn = qb
        x -= 56 + gp
        fb = QRectF(x, tb.top() + (th - bh) / 2, 56, bh)
        p.setPen(QPen(QColor(90, 92, 104), 1))
        p.setBrush(QColor(38, 38, 46))
        p.drawRoundedRect(fb, 6, 6)
        p.setPen(QColor(220, 222, 230))
        p.drawText(fb, Qt.AlignCenter,
                   "退出" if getattr(self, "_is_fullscreen", False) else "全屏")
        self._share_full = fb
        if self._share_q_menu:
            names = ["1080p", "720p", "540p", "360p"]
            try:
                from screenshare import QUALITY_PRESETS
                names = [q[0] for q in QUALITY_PRESETS]
            except Exception:                          # noqa: BLE001
                pass
            mh = len(names) * 20 + 8
            mb = QRectF(qb.left(), qb.bottom() + 4, 84, mh)
            p.setPen(QPen(QColor(90, 92, 104), 1))
            p.setBrush(QColor(30, 30, 38, 245))
            p.drawRoundedRect(mb, 7, 7)
            for k, n in enumerate(names):
                it = QRectF(mb.left() + 4, mb.top() + 4 + k * 20, mb.width() - 8, 18)
                if k == self._share_quality % len(names):
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(60, 90, 150))
                    p.drawRoundedRect(it, 5, 5)
                p.setFont(sf)
                p.setPen(QColor(230, 232, 238))
                p.drawText(it, Qt.AlignCenter, n)
                self._share_q_items.append((k, it))
        # 底部条
        bb = QRectF(video.left() + 10, video.bottom() - 10 - 32, video.width() - 20, 32)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 20, 26, 180))
        p.drawRoundedRect(bb, 8, 8)
        p.setFont(sf)
        p.setPen(QColor(190, 194, 204))
        p.drawText(QRectF(bb.left() + 10, bb.top(), max(40.0, bb.width() - 252), 32),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "房间 %s · 端口 %s" % (self._room_code or "—", self._share_port))
        defs = [("内容", "content"), ("成员", "members"), ("云盘", "disk"), ("聊天", "chat")]
        bw2 = 36.0
        bx = bb.right() - 8
        r2 = QRectF(bx - bw2, bb.top() + (32 - bh) / 2, bw2, bh)
        p.setPen(QPen(QColor(90, 92, 104), 1))
        p.setBrush(QColor(38, 38, 46))
        p.drawRoundedRect(r2, 6, 6)
        p.setPen(QColor(220, 222, 230))
        p.drawText(r2, Qt.AlignCenter, "停止" if self._watch_on else "观看")
        self._watch_host = r2
        bx -= bw2 + 5
        rp = QRectF(bx - bw2, bb.top() + (32 - bh) / 2, bw2, bh)
        p.setPen(QPen(QColor(90, 92, 104), 1))
        p.setBrush(QColor(38, 38, 46))
        p.drawRoundedRect(rp, 6, 6)
        p.setPen(QColor(220, 222, 230))
        p.drawText(rp, Qt.AlignCenter, "复制")
        self._copy_port = rp
        bx -= bw2 + 5
        for label, key in reversed(defs):
            r3 = QRectF(bx - bw2, bb.top() + (32 - bh) / 2, bw2, bh)
            p.setPen(QPen(QColor(90, 92, 104), 1))
            p.setBrush(QColor(38, 38, 46))
            p.drawRoundedRect(r3, 6, 6)
            p.setPen(QColor(220, 222, 230))
            p.drawText(r3, Qt.AlignCenter, label)
            self._drawer_btns[key] = r3
            bx -= bw2 + 5
        # 浮层
        if self._share_drawer:
            dw = min(320.0, video.width() * 0.46)
            dh = 300.0 if self._share_drawer == "content" else 236.0
            dh = min(dh, max(120.0, video.height() - 70.0))
            dr = QRectF(video.left() + 10, video.bottom() - 10 - 32 - 8 - dh, dw, dh)
            self._drawer_rect = dr
            p.setPen(QPen(QColor(60, 62, 72), 1))
            p.setBrush(QColor(24, 24, 30, 242))
            p.drawRoundedRect(dr, 10, 10)
            title = {"chat": "聊天", "disk": "临时云盘", "members": "成员", "content": "共享内容"}[self._share_drawer]
            p.setFont(tf)
            p.setPen(QColor(235, 238, 244))
            p.drawText(QRectF(dr.left() + 12, dr.top() + 8, dr.width() - 50, 22),
                       Qt.AlignLeft | Qt.AlignVCenter, title)
            xr = QRectF(dr.right() - 28, dr.top() + 6, 20, 20)
            self._drawer_close = xr
            p.setFont(sf)
            p.setPen(QColor(150, 154, 164))
            p.drawText(xr, Qt.AlignCenter, "×")
            body = QRectF(dr.left() + 10, dr.top() + 34, dr.width() - 20, dr.height() - 44)
            if self._share_drawer == "chat":
                p.setFont(sf)
                yy = body.top()
                for nm, msg in self._chat_msgs[-6:]:
                    p.setPen(QColor(120, 180, 250))
                    p.drawText(QRectF(body.left(), yy, body.width(), 16),
                               Qt.AlignLeft | Qt.AlignVCenter, nm)
                    p.setPen(QColor(210, 214, 222))
                    p.drawText(QRectF(body.left(), yy + 15, body.width(), 16),
                               Qt.AlignLeft | Qt.AlignVCenter, msg)
                    yy += 34
                ir = QRectF(body.left(), dr.bottom() - 36, body.width() - 56, 26)
                p.setPen(QPen(QColor(70, 72, 82), 1))
                p.setBrush(QColor(40, 40, 48))
                p.drawRoundedRect(ir, 6, 6)
                p.setPen(QColor(150, 154, 164))
                p.drawText(ir.adjusted(8, 0, -8, 0), Qt.AlignLeft | Qt.AlignVCenter, "输入消息…")
                self._chat_input = ir
                sb = QRectF(ir.right() + 6, ir.top(), 50, 26)
                p.setPen(Qt.NoPen)
                p.setBrush(RING_SKY)
                p.drawRoundedRect(sb, 6, 6)
                p.setPen(QColor(255, 255, 255))
                p.drawText(sb, Qt.AlignCenter, "发送")
                self._chat_send = sb
            elif self._share_drawer == "content":
                rb = QRectF(dr.right() - 78, dr.top() + 8, 70, 20)
                p.setPen(QPen(RING_SKY, 1))
                p.setBrush(QColor(255, 255, 255))
                p.drawRoundedRect(rb, 5, 5)
                p.setFont(sf)
                p.setPen(RING_SKY_INK)
                p.drawText(rb, Qt.AlignCenter, "刷新")
                self._content_refresh = rb
                self._load_windows(False)
                yy = body.top()
                if not self._share_windows:
                    # 列表下方不再画那行提示文字；空时静默后台重试一次
                    if not getattr(self, "_win_loading", False):
                        self._load_windows(True)
                _items = [{"title": "整个桌面（Desktop）", "hwnd": 0}] + list(self._share_windows[:8])
                for idx, w in enumerate(_items):
                    r4 = QRectF(body.left(), yy, body.width(), 22)
                    if self._share_target == idx:
                        p.setPen(Qt.NoPen)
                        p.setBrush(QColor(60, 90, 150))
                        p.drawRoundedRect(r4, 5, 5)
                    p.setFont(sf)
                    p.setPen(QColor(225, 228, 236))
                    nm = (w.get("title", "") if isinstance(w, dict) else str(w))[:40]
                    p.drawText(QRectF(r4.left() + 8, r4.top(), r4.width() - 16, 22),
                               Qt.AlignLeft | Qt.AlignVCenter, nm or "（无标题）")
                    self._content_btns.append((idx, r4))
                    yy += 24
            elif self._share_drawer == "disk":
                ab = QRectF(dr.right() - 78, dr.top() + 8, 70, 20)
                p.setPen(Qt.NoPen)
                p.setBrush(RING_SKY)
                p.drawRoundedRect(ab, 5, 5)
                p.setFont(sf)
                p.setPen(QColor(255, 255, 255))
                p.drawText(ab, Qt.AlignCenter, "添加文件")
                self._disk_add = ab
                yy = body.top()
                for idx, (nm, sz) in enumerate(self._disk_files):
                    r4 = QRectF(body.left(), yy, body.width(), 22)
                    p.setFont(sf)
                    p.setPen(QColor(225, 228, 236))
                    p.drawText(QRectF(r4.left(), r4.top(), r4.width() - 96, 22),
                               Qt.AlignLeft | Qt.AlignVCenter, nm)
                    p.setPen(QColor(150, 154, 164))
                    p.drawText(QRectF(r4.right() - 92, r4.top(), 46, 22),
                               Qt.AlignRight | Qt.AlignVCenter, sz)
                    dl = QRectF(r4.right() - 42, r4.top() + 3, 42, 16)
                    p.setPen(QPen(QColor(90, 92, 104), 1))
                    p.setBrush(QColor(40, 40, 48))
                    p.drawRoundedRect(dl, 4, 4)
                    p.setPen(QColor(200, 204, 214))
                    p.drawText(dl, Qt.AlignCenter, "下载")
                    self._disk_dl_btns.append((idx, dl))
                    yy += 26
                # ---- 成员云盘（lan_share ShareClient，真拉取）----
                yy += 4
                p.setFont(sf)
                p.setPen(QColor(150, 154, 164))
                p.drawText(QRectF(body.left(), yy, body.width(), 18),
                           Qt.AlignLeft | Qt.AlignVCenter, "成员云盘")
                yy += 20
                if getattr(self, "_room_files", None):
                    yy += 2
                    p.setFont(sf)
                    p.setPen(QColor(150, 154, 164))
                    p.drawText(QRectF(body.left(), yy, body.width(), 18),
                               Qt.AlignLeft | Qt.AlignVCenter, "房间历史文件")
                    yy += 20
                    _has_src = bool(getattr(self, "_room_files_src", ("", 0))[0])
                    for _ri, (_rn, _rs) in enumerate(self._room_files[:4]):
                        _r = QRectF(body.left(), yy, body.width(), 18)
                        p.setPen(QColor(225, 228, 236) if _has_src else QColor(140, 144, 154))
                        p.drawText(QRectF(_r.left(), _r.top(), _r.width() - 58, 18),
                                   Qt.AlignLeft | Qt.AlignVCenter, str(_rn)[:18])
                        p.setPen(QColor(150, 154, 164))
                        p.drawText(QRectF(_r.right() - 56, _r.top(), 56, 18),
                                   Qt.AlignRight | Qt.AlignVCenter,
                                   "可下载" if _has_src else "不可下载")
                        yy += 20
                _mems = [m for m in self._lan_members
                         if int(m.get("share") or 0) > 0 and m.get("kind") in ("lan", "remote")]
                if not _mems:
                    p.setPen(QColor(110, 114, 126))
                    p.drawText(QRectF(body.left(), yy, body.width(), 18),
                               Qt.AlignLeft | Qt.AlignVCenter, "暂无（对方未开云盘）")
                    yy += 20
                for _m in _mems[:4]:
                    _r = QRectF(body.left(), yy, body.width(), 20)
                    p.setPen(QColor(225, 228, 236))
                    p.drawText(QRectF(_r.left(), _r.top(), _r.width() - 52, 20),
                               Qt.AlignLeft | Qt.AlignVCenter,
                               (str(_m.get("name", ""))[:16] + " 的云盘"))
                    _vb = QRectF(_r.right() - 48, _r.top() + 2, 48, 16)
                    p.setPen(QPen(RING_SKY, 1))
                    p.setBrush(QColor(40, 40, 48))
                    p.drawRoundedRect(_vb, 4, 4)
                    p.setPen(RING_SKY)
                    p.drawText(_vb, Qt.AlignCenter, "查看")
                    self._disk_member_btns.append(
                        (_m.get("ip", ""), int(_m.get("share") or 0),
                         _m.get("token", ""), str(_m.get("name", "")), _vb))
                    yy += 22
                if self._disk_member and self._disk_member_files is not None:
                    p.setPen(QColor(150, 154, 164))
                    p.drawText(QRectF(body.left(), yy, body.width(), 18),
                               Qt.AlignLeft | Qt.AlignVCenter,
                               "%s 的文件" % (self._disk_member[3] if len(self._disk_member) > 3 else ""))
                    yy += 20
                    for _fi, (_fid, _fn, _fsz) in enumerate(self._disk_member_files[:6]):
                        _r = QRectF(body.left(), yy, body.width(), 20)
                        p.setPen(QColor(225, 228, 236))
                        p.drawText(QRectF(_r.left(), _r.top(), _r.width() - 52, 20),
                                   Qt.AlignLeft | Qt.AlignVCenter, str(_fn)[:20])
                        _db = QRectF(_r.right() - 48, _r.top() + 2, 48, 16)
                        p.setPen(QPen(QColor(90, 92, 104), 1))
                        p.setBrush(QColor(40, 40, 48))
                        p.drawRoundedRect(_db, 4, 4)
                        p.setPen(QColor(200, 204, 214))
                        p.drawText(_db, Qt.AlignCenter, "下载")
                        self._disk_member_dl.append((_fi, _db))
                        yy += 22
            else:
                # 虚拟房间成员列表：名字 + 备注标签（局域网/异地联机/他人局域网）。
                # 浮层较窄，改成两行：上行名字+标签，下行 IP·ping。
                yy = body.top()
                for m in self._lan_members:
                    r4 = QRectF(body.left(), yy, body.width(), 36)
                    p.setFont(sf)
                    p.setPen(QColor(225, 228, 236))
                    p.drawText(QRectF(r4.left() + 2, r4.top(), r4.width() * 0.52, 18),
                               Qt.AlignLeft | Qt.AlignVCenter, m.get("name", ""))
                    _tags = self._member_tags(m)
                    _tx = r4.right() - 2
                    _lf = QFont("Microsoft YaHei")
                    _lf.setPixelSize(max(9, int(rect.height() * 0.012)))
                    for _tl, _tb, _tf in reversed(_tags):
                        _tw = 46
                        _lr = QRectF(_tx - _tw, r4.top() + 2, _tw, 14)
                        p.setPen(Qt.NoPen)
                        p.setBrush(_tb)
                        p.drawRoundedRect(_lr, 4, 4)
                        p.setFont(_lf)
                        p.setPen(_tf)
                        p.drawText(_lr, Qt.AlignCenter, _tl)
                        _tx -= _tw + 4
                    p.setFont(sf)
                    p.setPen(QColor(150, 154, 164))
                    p.drawText(QRectF(r4.left() + 2, r4.top() + 17, r4.width() - 4, 16),
                               Qt.AlignLeft | Qt.AlignVCenter,
                               "%s · %s" % (m.get("ip", ""), m.get("ping", "")))
                    self._share_member_view.append(
                        (m.get("ip", ""), int(m.get("ss") or 0),
                         m.get("token", ""), str(m.get("name", "")), r4))
                    yy += 38
        else:
            self._chat_input = None
            self._chat_send = None

    @staticmethod
    def _member_tags(m):
        """成员备注标签（仅虚拟房间用）：本机=局域网(+异地联机)，他人按来源分色。"""
        kd = m.get("kind", "")
        if kd == "self":
            tags = [("局域网", QColor(160, 215, 240), QColor(50, 60, 70))]
            if m.get("lan_on"):
                tags.append(("异地联机", QColor(190, 225, 190), QColor(40, 65, 45)))
            return tags
        if kd == "lan":
            return [("局域网", QColor(160, 215, 240), QColor(50, 60, 70))]
        if kd == "remote":
            return [("异地联机", QColor(190, 225, 190), QColor(40, 65, 45))]
        if kd == "relay":
            return [("他人局域网", QColor(214, 180, 245), QColor(62, 34, 88))]
        return []

    def _draw_icon_btn(self, p, r, kind, active):
        """聊天右上角图标按钮：share=投屏（显示器+上箭头）、member=两个人形。"""
        p.setPen(Qt.NoPen)
        p.setBrush(RING_SKY if active else QColor(255, 255, 255))
        p.drawEllipse(r)
        fg = QColor(255, 255, 255) if active else RING_SKY
        pen = QPen(fg, max(1.2, r.width() * 0.052))
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        g = r.adjusted(r.width() * 0.26, r.height() * 0.26,
                       -r.width() * 0.26, -r.height() * 0.26)
        w, h = g.width(), g.height()
        if kind == "share":
            cx = g.center().x()
            top = g.top() + h * 0.04
            bot = g.bottom() - h * 0.24
            p.drawLine(QPointF(cx, bot), QPointF(cx, top))
            p.drawLine(QPointF(cx, top), QPointF(cx - w * 0.30, top + h * 0.28))
            p.drawLine(QPointF(cx, top), QPointF(cx + w * 0.30, top + h * 0.28))
            p.drawLine(QPointF(g.left() + w * 0.10, g.bottom()),
                       QPointF(g.right() - w * 0.10, g.bottom()))
        else:
            hr = w * 0.185
            hx, hy = g.left() + w * 0.32, g.top() + h * 0.30
            p.drawEllipse(QPointF(hx, hy), hr, hr)
            p.drawArc(QRectF(hx - hr * 1.75, hy + hr * 0.55, hr * 3.5, hr * 2.7),
                      18 * 16, 144 * 16)
            hr2 = w * 0.15
            hx2, hy2 = g.left() + w * 0.70, g.top() + h * 0.25
            p.drawEllipse(QPointF(hx2, hy2), hr2, hr2)
            p.drawArc(QRectF(hx2 - hr2 * 1.7, hy2 + hr2 * 0.5, hr2 * 3.4, hr2 * 2.4),
                      22 * 16, 136 * 16)

    # ---- 软件卸载：Geek 风格列表 + 卸载按钮（可滚动）----
    def _paint_uninstall(self, p, rect):
        content = self._page_frame(p, rect, 3, "Yuhub · 已安装程序")
        self._uninst_content = content
        if not self._apps_loaded:
            self._load_apps_async()
        self._uninst_btns = []
        # 搜索栏
        sh = content.height() * 0.10
        bw2 = 34.0
        sr = QRectF(content.left(), content.top(), content.width() - bw2 - 10, sh)
        p.setPen(QPen(PAGE_LINE, 1))
        p.setBrush(CARD_BG)
        p.drawRoundedRect(sr, 10, 10)
        qf = QFont("Microsoft YaHei")
        qf.setPixelSize(int(rect.height() * 0.024))
        p.setFont(qf)
        p.setPen(PAGE_TITLE if self._uninst_query else PAGE_DESC)
        p.drawText(sr.adjusted(14, 0, -14, 0), Qt.AlignLeft | Qt.AlignVCenter,
                   self._uninst_query or "搜索程序名称或发布者…")
        # 刷新：纯图标圆按钮，放在搜索框右侧（刷新中蓝底白图标 + 旋转动画）
        rr = QRectF(content.right() - bw2, content.top() + (sh - bw2) / 2, bw2, bw2)
        if self._apps_scanning:
            p.setPen(Qt.NoPen)
            p.setBrush(RING_SKY)
            p.drawEllipse(rr)
            ic = QRectF(rr.center().x() - 8, rr.center().y() - 8, 16, 16)
            p.save()
            p.translate(rr.center())
            p.rotate((self._clock * 0.25) % 360.0)
            p.translate(-rr.center())
            self._draw_refresh(p, ic, color=QColor(255, 255, 255))
            p.restore()
        else:
            p.setPen(QPen(RING_SKY, 1.2))
            p.setBrush(QColor(232, 240, 255))
            p.drawEllipse(rr)
            self._draw_refresh(p, QRectF(rr.center().x() - 8, rr.center().y() - 8, 16, 16))
        self._uninst_refresh = rr
        self._uninst_search = sr
        # 状态行：正在刷新 / 上次刷新完成时间与数量（点了必须有回馈）
        _st = self._apps_status or ""
        st_h = 0.0
        if _st:
            st_h = 18.0
            sf0 = QFont("Microsoft YaHei")
            sf0.setPixelSize(max(9, int(rect.height() * 0.018)))
            p.setFont(sf0)
            p.setPen(RING_SKY if self._apps_scanning else PAGE_DESC)
            p.drawText(QRectF(content.left() + 4, sr.bottom() + 3,
                              content.width() - 8, st_h),
                       Qt.AlignLeft | Qt.AlignVCenter,
                       p.fontMetrics().elidedText(_st, Qt.ElideRight,
                                                  int(content.width() - 8)))
        # 列表（按关键词过滤）
        q = (self._uninst_query or "").strip().lower()
        apps = [a for a in self._apps
                if not q or q in (str(a.get("name", ""))
                                  + str(a.get("publisher", ""))).lower()]
        p.save()
        clip_top = sr.bottom() + 6 + st_h
        clip = QRectF(content.left(), clip_top, content.width(),
                      content.bottom() - clip_top)
        p.setClipRect(clip)
        top = clip.top() - self._uninst_scroll
        if not apps:
            p.setPen(PAGE_DESC)
            p.drawText(clip, Qt.AlignCenter,
                       "正在扫描软件列表…" if self._apps_scanning
                       else "未找到已安装软件")
        gap = 8.0
        rh = content.height() * 0.145
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(int(rect.height() * 0.032))
        nf.setWeight(QFont.DemiBold)
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(rect.height() * 0.022))
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(int(rect.height() * 0.026))
        bf.setWeight(QFont.DemiBold)
        bw = content.width() * 0.13
        brh = rh * 0.62
        for i, a in enumerate(apps):
            r = QRectF(content.left(), top + i * (rh + gap), content.width(), rh)
            p.setPen(Qt.NoPen)
            p.setBrush(CARD_BG)
            p.drawRoundedRect(r, 10, 10)
            # 软件图标（Shell 提取；取不到用首字母色块）
            isz = rh * 0.60
            ir = QRectF(r.left() + 12, r.center().y() - isz / 2, isz, isz)
            pm_icon = self._app_icon(a.get("icon_path", ""), int(isz))
            if pm_icon is not None:
                p.drawPixmap(ir, pm_icon, QRectF(pm_icon.rect()))
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(90, 150, 235))
                p.drawRoundedRect(ir, 8, 8)
                f0 = QFont("Microsoft YaHei")
                f0.setPixelSize(int(isz * 0.5))
                f0.setWeight(QFont.Bold)
                p.setFont(f0)
                p.setPen(QColor(255, 255, 255))
                p.drawText(ir, Qt.AlignCenter, (a.get("name", "?") or "?")[:1])
            tx0 = ir.right() + 10
            p.setFont(nf)
            p.setPen(PAGE_TITLE)
            p.drawText(QRectF(tx0, r.top() + 6, r.width() - tx0 - bw - 12, rh * 0.46),
                       Qt.AlignLeft | Qt.AlignVCenter, a.get("name", ""))
            p.setFont(sf)
            p.setPen(PAGE_DESC)
            meta = "    ".join(x for x in (a.get("version", ""), a.get("publisher", ""),
                                           a.get("size", "")) if x)
            p.drawText(QRectF(tx0, r.top() + rh * 0.52,
                              r.width() - tx0 - bw - 12, rh * 0.38),
                       Qt.AlignLeft | Qt.AlignTop, meta)
            br = QRectF(r.right() - bw - 10, r.center().y() - brh / 2, bw, brh)
            ok = a.get("removable", True)
            p.setBrush(DANGER if ok else QColor(150, 152, 160))
            p.drawRoundedRect(br, 8, 8)
            p.setFont(bf)
            p.setPen(QColor(255, 255, 255) if ok else QColor(226, 228, 232))
            p.drawText(br, Qt.AlignCenter, "卸载")
            self._uninst_btns.append((i, br))
        content_h = len(apps) * (rh + gap)
        self._uninst_scroll_max = max(
            0.0, content_h - (content.bottom() - (sr.bottom() + 6 + st_h)))
        self._uninst_scroll = min(self._uninst_scroll, self._uninst_scroll_max)
        p.restore()
        if self._uninst_scroll_max > 1:
            self._draw_scrollbar(p, content, self._uninst_scroll_max, self._uninst_scroll)

    def _paint_confirm(self, p):
        """卸载确认框（遮罩 + 对话框）。"""
        idx = self._confirm_idx
        if idx is None or idx >= len(self._apps):
            return
        a = self._apps[idx]
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRect(self.rect())
        w = self.width() * 0.34
        h = self.height() * 0.28
        r = QRectF(self._cx - w / 2, self._cy - h / 2, w, h)
        p.setBrush(QColor(252, 252, 253))
        p.setPen(QPen(PAGE_LINE, 1))
        p.drawRoundedRect(r, 16, 16)
        pad = 22.0
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(h * 0.14))
        tf.setWeight(QFont.Bold)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + pad, r.top() + 14, r.width() - 2 * pad, h * 0.18),
                   Qt.AlignLeft | Qt.AlignVCenter, "确认卸载")
        nf = QFont("Microsoft YaHei")
        nf.setPixelSize(int(h * 0.105))
        p.setFont(nf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + pad, r.top() + h * 0.26, r.width() - 2 * pad, h * 0.14),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "确定要卸载「%s」吗？" % a.get("name", ""))
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(h * 0.075))
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(r.left() + pad, r.top() + h * 0.42, r.width() - 2 * pad, h * 0.20),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                   "将调用软件自带的卸载程序，可能会弹出厂商的卸载向导。")
        bw = (r.width() - 2 * pad - 12) / 2
        bh = h * 0.24
        by = r.bottom() - pad - bh
        cancel = QRectF(r.left() + pad, by, bw, bh)
        ok = QRectF(r.left() + pad + bw + 12, by, bw, bh)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(cancel, 10, 10)
        p.setBrush(DANGER)
        p.drawRoundedRect(ok, 10, 10)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(int(bh * 0.5))
        bf.setWeight(QFont.DemiBold)
        p.setFont(bf)
        p.setPen(PAGE_TITLE)
        p.drawText(cancel, Qt.AlignCenter, "取消")
        p.setPen(QColor(255, 255, 255))
        p.drawText(ok, Qt.AlignCenter, "卸载")
        self._confirm_btns = (cancel, ok)

    def _do_uninstall(self, i):
        if i is None or i >= len(self._apps):
            return
        app = self._apps[i]
        obj = app.get("obj")
        self._confirm_idx = None
        self._confirm_btns = None
        if obj is None or not app.get("removable", True):
            self._set_toast("该软件不支持自动卸载")
            self.update()
            return
        try:
            import subprocess
            from uninstaller import build_uninstall_command
            res = build_uninstall_command(obj, silent=False)   # 返回 (argv, 说明)
            argv = res[0] if isinstance(res, tuple) else res
            if not argv:
                self._set_toast("没有可用的卸载命令")
                self.update()
                return
            if isinstance(argv, str):
                argv = [argv]
            subprocess.Popen(argv)
            self._set_toast("已启动 %s 的卸载程序" % app.get("name", ""))
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("卸载启动失败：%s" % exc)
            self.update()
            return
        del self._apps[i]
        self._uninst_scroll = max(0.0, min(self._uninst_scroll,
                                           getattr(self, "_uninst_scroll_max", 0.0)))
        self.update()
        # 卸载向导跑完后重新扫描列表
        import threading

        def rescan():
            import time as _t
            _t.sleep(5)

            def _apply():
                self._apps_loaded = False
                self._load_apps_async()
            # 扫完列表的状态改动回到主线程做
            self._post_ui(_apply)

        threading.Thread(target=rescan, daemon=True).start()

    def _do_clean(self):
        """一键清理：CleanerWorker 逐条真删 + 实时进度，结束后自动重扫。

        旧版在点确认后就把所有选中项的字节数直接写成 0，然后再慢慢删 ——
        界面数字先"清完"、文件还在，看起来跟假的一样。现在只有引擎真正
        删除完并回报 freed 才更新数字，随后自动重新扫描核对。
        """
        if getattr(self, "_cln_cleaning", False):
            self._set_toast("正在清理，请稍候")
            return
        if self._cln_scanning:
            self._set_toast("扫描进行中，请先停止扫描再清理")
            return
        rules = [it["rule"] for it in self._cln
                 if it["on"] and it.get("rule") and it.get("available", False)]
        if not rules:
            self._set_toast("没有选中可清理的项目")
            self.update()
            return
        try:
            from cleaner import CleanerWorker
        except Exception as exc:                          # noqa: BLE001
            self._set_toast("清理组件不可用：%s" % exc)
            return
        self._cln_cleaning = True
        worker = CleanerWorker()
        self._cln_cleaner = worker
        self._cln_status = "正在清理（逐条删除，实时统计）…"
        ok = worker.start(
            rules,
            on_rule_done=lambda res: self._cln_clean_note.emit(
                "已清理 %s · 释放 %s" % (
                    getattr(res, "name", ""),
                    self._fmt_gb(int(getattr(res, "freed", 0) or 0)))),
            on_status=lambda r, text: self._cln_clean_note.emit(
                "正在清理 %s · %s" % (getattr(r, "name", ""), text)),
            on_done=lambda results: self._cln_clean_done.emit(results))
        if not ok:
            self._cln_cleaning = False
            self._cln_cleaner = None
            self._cln_status = "清理未能启动"
        else:
            self._set_toast("开始清理 %d 项" % len(rules))
        self.update()

    def _start_clean_scan(self):
        """DISM++ 式扫描：并行只读统计，每条完成/当前路径都实时反馈给界面。

        旧版在 paintEvent 里起一条无名线程顺序扫 6 条，既没有逐条进度、
        也不把 cleaner 自带的 CleanerScanner/note 回调接出来，扫得飞快、
        数字一次性蹦出来 —— 用户自然觉得"像假扫描"。现在走引擎自己的
        并行扫描器 + Qt 信号，扫描过程、耗时、当前路径全部可见。
        """
        if self._cln_scanning:
            return
        if self._cln_scan_started and self._cln_scanned_count >= self._cln_total_rules:
            return                          # 已经扫完这一轮，别在每帧 paint 里重启
        try:
            from cleaner import CleanerScanner
        except Exception as exc:                          # noqa: BLE001
            self._cln_status = "扫描组件不可用：%s" % exc
            return
        rules = []
        for it in self._cln:
            r = it.get("rule")
            if r is None:
                continue
            r.size = 0
            r.file_count = 0
            r.scanned = False
            r.available = False
            r.partial = False
            it.update(bytes=0, files=0, partial=False, available=False, scanned=False)
            rules.append(r)
        if not rules:
            self._cln_status = "没有可扫描的规则"
            return
        scanner = CleanerScanner()
        self._cln_scanner = scanner
        self._cln_total_rules = len(rules)
        self._cln_scanned_count = 0
        self._cln_scanning = True
        self._cln_scan_started = True
        self._cln_scan_t0 = time.monotonic()
        self._cln_last_note = ""
        self._cln_status = "正在扫描（只统计体积，不会删除任何文件）"
        ok = scanner.start(
            rules,
            on_progress=lambda r: self._cln_scanned.emit(r),
            on_done=lambda total, rs: self._cln_scan_done.emit(total, rs),
            on_fast_done=lambda total, rs: self._cln_fast_done.emit(total, rs),
            on_note=lambda r, text: self._cln_scan_note.emit(r.key, text))
        if not ok:
            self._cln_scanning = False
            self._cln_scanner = None
            self._cln_status = "扫描未能启动（已有扫描在进行）"
        self.update()

    def _force_clean_scan(self):
        """「重新扫描」按钮：正在扫则停止，否则重来一轮。"""
        if self._cln_scanning:
            self._cancel_clean_scan()
        else:
            self._cln_scan_started = False
            self._start_clean_scan()

    def _cancel_clean_scan(self):
        if self._cln_scanner is not None:
            self._cln_scanner.cancel()
        self._cln_status = "正在停止扫描…"
        self.update()

    def _on_cln_scan_note(self, key, text):
        """逐路径进度；信号已在引擎侧限流，这里再按 200ms 压一次。"""
        now = time.monotonic()
        if now - self._cln_last_note_ts < 0.2:
            return
        self._cln_last_note_ts = now
        name = key
        for it in self._cln:
            r = it.get("rule")
            if r is not None and r.key == key:
                name = it["name"]
                break
        short = text if len(text) <= 64 else "…" + text[-62:]
        self._cln_last_note = "%s · %s" % (name, short)
        self._cln_status = "扫描中：" + self._cln_last_note
        self.update()

    def _on_cln_rule_scanned(self, rule):
        for it in self._cln:
            r = it.get("rule")
            if r is None or r.key != rule.key:
                continue
            it["bytes"] = int(getattr(rule, "size", 0) or 0)
            it["files"] = int(getattr(rule, "file_count", 0) or 0)
            it["partial"] = bool(getattr(rule, "partial", False))
            it["scanned"] = True
            it["available"] = bool(getattr(rule, "available", False))
            # 扫完发现不可清理时取消勾选，避免"勾了却清不了"
            if not it["available"]:
                it["on"] = False
            else:
                _mode = getattr(self, "_cln_sel_mode", None)
                if _mode == "all":
                    it["on"] = True
                elif _mode == "safe":
                    it["on"] = self._cln_safe(it)
            break
        self._cln_scanned_count += 1
        self._cln_status = "已扫 %d / %d 项 · %s" % (
            self._cln_scanned_count, self._cln_total_rules,
            getattr(rule, "name", ""))
        self.update()

    def _on_cln_fast_done(self, total, rules):
        try:
            from cleaner import human_bytes
            h = human_bytes(int(total or 0))
        except Exception:                                  # noqa: BLE001
            h = "%d B" % int(total or 0)
        found = sum(1 for r in rules if int(getattr(r, "size", 0) or 0) > 0)
        self._cln_status = "已扫完 %d / %d 项，约 %s" % (found, len(rules), h)
        if any(getattr(r, "slow_scan", False) and not getattr(r, "scanned", False)
               for r in rules):
            self._cln_status += "；正在分析组件存储（较慢，可先清理已扫出的项）"
        self.update()

    def _on_cln_scan_done(self, total, rules):
        self._cln_scanning = False
        self._cln_scanner = None
        self._cln_sel_mode = None
        # 关键：本轮已终结（正常完成或用户取消）。把进度拉满让守卫成立，
        # 否则取消时 count<total，_paint_cleaner 每帧会立刻重扫，"停止"失效。
        # 手动重扫走 _force_clean_scan，会先清 _cln_scan_started，不受影响。
        self._cln_scanned_count = self._cln_total_rules
        try:
            from cleaner import human_bytes
            h = human_bytes(int(total or 0))
        except Exception:                                  # noqa: BLE001
            h = "%d B" % int(total or 0)
        secs = max(1, int(time.monotonic() - self._cln_scan_t0))
        found = sum(1 for r in rules if int(getattr(r, "size", 0) or 0) > 0)
        self._cln_status = "扫描完成：%d / %d 项可清理，共约 %s（用时 %d 秒）" % (
            found, len(rules), h, secs)
        parts = [r.name for r in rules if getattr(r, "partial", False)]
        if parts:
            self._cln_status += "；%d 项超大目录只统计了一部分" % len(parts)
        self._set_toast("扫描完成，发现约 %s 可清理" % h)
        self.update()

    def _on_cln_clean_note(self, text):
        self._cln_status = str(text)
        self.update()

    def _on_cln_clean_done(self, results):
        self._cln_cleaning = False
        self._cln_cleaner = None
        try:
            freed = sum(int(getattr(r, "freed", 0) or 0) for r in results)
            failed = sum(int(getattr(r, "failed", 0) or 0) for r in results)
        except Exception:                                  # noqa: BLE001
            freed, failed = 0, 0
        self._set_toast("清理完成，实际释放 %s" % self._fmt_gb(freed))
        self._cln_scan_started = False     # 自动重扫：用磁盘真值核对，不靠估算
        self._start_clean_scan()
        self.update()

    def _do_mem_release(self):
        """内存释放：后台调用 memopt.optimize，进度/结果用信号回主线程。

        以前只有一个裸线程调 optimize()，不接 progress、不看返回值、不发任何
        提示 —— 点「立即优化」后界面毫无变化，用户不知道开始没有、结束没有。
        现在：按钮文字变「优化中…」+ 状态行显示当前阶段，结束给出回收量与
        可用内存变化，并弹 toast。
        """
        if self._mem_optimizing:
            self._set_toast("正在优化内存，请稍候…")
            return
        self._mem_optimizing = True
        self._mem_opt_status = "准备优化内存…"
        self._set_toast("正在优化内存…")
        import threading

        def work():
            try:
                from memopt import optimize
                res = optimize(progress=lambda t: self._mem_opt_progress.emit(str(t)))
            except Exception as exc:               # noqa: BLE001
                res = {"ok": False, "error": str(exc)}
            self._mem_opt_done.emit(res)

        threading.Thread(target=work, name="YuhubMemOpt", daemon=True).start()
        self.update()

    def _on_mem_opt_progress(self, text):
        if not self._mem_optimizing:
            return
        if text:
            self._mem_opt_status = str(text)
        self.update()

    def _on_mem_opt_done(self, res):
        self._mem_optimizing = False
        try:
            ok = bool(isinstance(res, dict) and res.get("ok"))
        except Exception:                          # noqa: BLE001
            ok = False
        if not ok:
            err = ""
            if isinstance(res, dict):
                err = str(res.get("error") or "")
            self._mem_opt_status = "优化失败：%s" % (err or "未知错误")
            self._set_toast("内存优化失败：%s" % (err or "未知错误"))
            self.update()
            return
        freed_ws = int(res.get("freed_ws", 0) or 0)
        freed_av = int(res.get("freed_avail", 0) or 0)
        emptied = int(res.get("emptied", 0) or 0)
        targets = int(res.get("targets", 0) or 0)
        sign = "+" if freed_av >= 0 else "-"
        self._mem_opt_status = (
            "完成：回收 %s · 可用 %s%s（%s）"
            % (self._fmt_gb(freed_ws), sign, self._fmt_gb(abs(freed_av)),
               time.strftime("%H:%M:%S")))
        self._set_toast("内存优化完成，回收工作集 %s，可用内存 %s%s"
                        % (self._fmt_gb(freed_ws), sign,
                           self._fmt_gb(abs(freed_av))))
        self.update()

    def _pick_avatar(self):
        r"""选择一张图片作为头像（存 %LOCALAPPDATA%\Yuhub\avatar.png）。"""
        try:
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getOpenFileName(
                self, "选择头像图片", "",
                "图片 (*.png *.jpg *.jpeg *.bmp *.webp)")
            if not path:
                return
            import os as _os
            img = QImage(path)
            if img.isNull():
                self._set_toast("无法读取这张图片")
                return
            img = img.scaled(160, 160, Qt.KeepAspectRatioByExpanding,
                             Qt.SmoothTransformation)
            d = _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"), "Yuhub")
            _os.makedirs(d, exist_ok=True)
            out = _os.path.join(d, "avatar.png")
            if img.save(out):
                self._avatar_img = img
                self._set_toast("头像已更新")
                self.update()
            else:
                self._set_toast("头像保存失败")
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("选择头像失败：%s" % exc)

    def _draw_avatar(self, p, r, name, col=None):
        """默认字母头像：圆形底色 + 名字首字母。"""
        _av = getattr(self, "_avatar_img", None)
        if _av is not None and not _av.isNull() and col is None:
            p.save()
            _pp = QPainterPath()
            _pp.addEllipse(r)
            p.setClipPath(_pp)
            img2 = _av.scaled(int(r.width()), int(r.height()),
                              Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.drawImage(int(r.center().x() - img2.width() / 2),
                        int(r.center().y() - img2.height() / 2), img2)
            p.restore()
            return
        ch = (name or "我")[:1].upper()
        if col is None:
            h = sum(ord(c) for c in (name or "我"))
            palette = [(56, 189, 248), (168, 120, 255), (52, 199, 120),
                       (245, 166, 66), (232, 90, 90), (90, 160, 240)]
            col = QColor(*palette[h % len(palette)])
        p.setPen(Qt.NoPen)
        p.setBrush(col)
        p.drawEllipse(r)
        f = QFont("Microsoft YaHei")
        f.setPixelSize(int(r.height() * 0.55))
        f.setWeight(QFont.Bold)
        p.setFont(f)
        p.setPen(QColor(255, 255, 255))
        p.drawText(r, Qt.AlignCenter, ch)

    def _scan_procs(self):
        """用 tasklist 取真实进程内存（MB），按占用排序取前 10。"""
        try:
            import csv
            import io
            import subprocess
            kw = {"capture_output": True, "text": True, "timeout": 8}
            if hasattr(subprocess, "CREATE_NO_WINDOW"):
                kw["creationflags"] = subprocess.CREATE_NO_WINDOW
            txt = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], **kw).stdout
            rows = list(csv.reader(io.StringIO(txt)))
            procs = []
            for r in rows:
                if len(r) < 5:
                    continue
                m = r[4].replace("K", "").replace(",", "").strip()
                try:
                    kb = int(m)
                except ValueError:
                    continue
                procs.append((r[0], kb // 1024))
            procs.sort(key=lambda x: -x[1])
            if procs:
                top = procs[:10]

                def _apply():
                    self._mem_procs = top
                    self.update()
                # 后台线程只读 tasklist，结果切回主线程再改界面状态
                self._post_ui(_apply)
        except Exception:                              # noqa: BLE001
            pass

    def _dl_save_dir(self):
        """当前下载保存位置（没设过就回落默认 Downloads）。"""
        d = getattr(self, "_dl_dir", "") or ""
        if not d:
            d = _load_dl_dir()
            self._dl_dir = d
        return d

    def _pick_dl_dir(self):
        """选择下载保存位置：目录可写性校验通过后持久化到用户配置。"""
        try:
            from PySide6.QtWidgets import QFileDialog
            d = QFileDialog.getExistingDirectory(
                self, "选择下载保存位置", self._dl_save_dir())
            if not d:
                return
            d = os.path.abspath(d)
            try:
                os.makedirs(d, exist_ok=True)
                probe = os.path.join(d, ".yuhub_write_test")
                with open(probe, "w", encoding="utf-8") as f:
                    f.write("ok")
                os.remove(probe)
            except Exception as exc:                   # noqa: BLE001
                self._set_toast("该目录不可写入：%s" % exc)
                return
            self._dl_dir = d
            if _save_dl_dir(d):
                self._set_toast("下载保存位置已改为：%s" % d)
            else:
                self._set_toast("已切换保存位置（写入配置失败，重启后需重选）")
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("选择目录失败：%s" % exc)

    def _start_download(self, url):
        """后台真实下载（downloader），进度回填到任务列表。"""
        try:
            import threading
            name = url.rstrip("/").split("/")[-1].split("?")[0] or "download.bin"
            try:
                from downloader import sanitize_filename
                name = sanitize_filename(name) or "download.bin"
            except Exception:                          # noqa: BLE001
                pass
            save_dir = self._dl_save_dir()
            os.makedirs(save_dir, exist_ok=True)
            path = _unique_path(os.path.join(save_dir, name))
            tk = {"name": os.path.basename(path), "size": "…", "frac": 0.0,
                  "speed": "…", "state": "下载中", "_cancel": False,
                  "dir": save_dir}
            self._dl_tasks.insert(0, tk)
            self.update()

            def work():
                # 后台线程不直接碰 QWidget：进度/完成都经 _ui_call 排队回主线程
                import time as _mt
                _last = [0.0]

                def repaint(force=False):
                    now = _mt.monotonic()
                    if force or now - _last[0] >= 0.05:
                        _last[0] = now
                        self._post_ui(self.update)

                try:
                    from downloader import download, human_bytes, human_speed

                    def prog(s):
                        tot = s.get("total") or 0
                        dl = s.get("downloaded") or 0
                        if tot:
                            tk["frac"] = min(1.0, dl / tot)
                            tk["size"] = human_bytes(tot)
                        sp = s.get("speed") or 0
                        if sp:
                            tk["speed"] = human_speed(sp)
                        repaint()

                    ok, _msg = download(url, path, on_progress=prog,
                                        cancel=lambda: tk["_cancel"])
                    tk["state"] = "已完成" if ok else ("已取消" if tk["_cancel"] else "失败")
                    if ok:
                        tk["frac"] = 1.0
                    tk["speed"] = "—"
                except Exception as exc:               # noqa: BLE001
                    tk["state"] = "失败"
                    tk["speed"] = str(exc)[:24]
                repaint(True)

            threading.Thread(target=work, name="YuhubDownload",
                             daemon=True).start()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("下载启动失败：%s" % exc)

    def _app_icon(self, path, size):
        """取软件图标（Shell 提取，带缓存）；取不到返回 None。"""
        try:
            if not path or not os.path.isfile(path):
                return None
            cache = self.__dict__.setdefault("_icon_cache", {})
            key = (path.lower(), int(size))
            if key in cache:
                return cache[key]
            from PySide6.QtCore import QFileInfo
            from PySide6.QtGui import QIcon
            from PySide6.QtWidgets import QFileIconProvider
            pm = None
            if os.path.splitext(path)[1].lower() in (".ico", ".png", ".jpg", ".bmp"):
                pm = QIcon(path).pixmap(size, size)
            if pm is None or pm.isNull():
                pm = QFileIconProvider().icon(QFileInfo(path)).pixmap(size, size)
            if pm is not None and pm.isNull():
                pm = None
            cache[key] = pm
            return pm
        except Exception:                              # noqa: BLE001
            return None

    def _probe_nodes(self):
        """后台并发探测各中继延迟（菜单打开时每 5 秒触发一次）。"""
        import threading

        def work():
            out = {}
            try:
                from node_probe import probe
                from etier import NODE_CHOICES

                def one(it):
                    k, l, a = it
                    try:
                        r = probe(k, l, a, timeout=2.5)
                        if r and r.get("ok") and r.get("ms") is not None:
                            out[k] = r["ms"]
                    except Exception:                  # noqa: BLE001
                        pass

                items = [it for it in NODE_CHOICES if it[0] != "auto"]
                ths = [threading.Thread(target=one, args=(it,), daemon=True)
                       for it in items]
                for t in ths:
                    t.start()
                for t in ths:
                    t.join(3.0)
                import warmup
                warmup.STATE["nodes"] = dict(out)
            except Exception:                          # noqa: BLE001
                pass
            self._post_ui(self.update)

        threading.Thread(target=work, daemon=True).start()

    def _refresh_members(self):
        """500ms 刷新成员：本机 + 局域网（UDP）+ 异地联机（可选）+ 中转。

        ⚠️ 不能因为没有开异地联机就直接 return：局域网发现（LanPeers）在软件
        启动时就一直在跑，虚拟房间页的成员列表必须照样显示"我"和同网段用户。
        """
        t = getattr(self, "_lan_tracker", None)
        rows = []
        if t is not None:
            try:
                rows = t.snapshot() or []
            except Exception:                          # noqa: BLE001
                rows = []
        # 本机 IP：未开异地联机时 _lan_ip 只是占位（10.144.0.3），要用真实局域网 IP
        _self_ip = self._lan_ip if getattr(self, "_lan_on", False) else ""
        if not _self_ip:
            _self_ip = getattr(getattr(self, "_lan_disc", None), "my_ip", "") or ""
        if not _self_ip:
            try:
                import screenshare as _ss0
                _self_ip = _ss0.primary_lan_ip() or ""
            except Exception:                          # noqa: BLE001
                pass
        _self_ip = _self_ip or self._lan_ip
        _ss_port = (int(getattr(self, "_share_port", 0) or 0)
                    if getattr(self, "_share_on", False) else 0)
        try:
            _disk_port = int(getattr(getattr(self, "_disk_srv", None),
                                     "port", 0) or 0)
        except Exception:                              # noqa: BLE001
            _disk_port = 0
        # 本机这一行必须自己兜住，否则第一拍刷新就把"我"覆盖没了
        members = [{"name": (self._nickname or "我") + "（我）",
                    "ip": _self_ip, "ping": "0 ms", "kind": "self",
                    "lan_on": bool(getattr(self, "_lan_on", False)),
                    "ss": _ss_port, "share": _disk_port,
                    "token": getattr(self, "_share_token", "") or ""}]
        seen = {_self_ip}
        for r in rows:
            ip = r.get("ip", "")
            if ip in seen:
                continue
            seen.add(ip)
            name = (r.get("name") or "").strip() or "未识别昵称"
            lat = r.get("lat_ms")
            _tk = ""
            try:
                from screenshare import make_token
                _tk = make_token(self._room_code or "", "")
            except Exception:                      # noqa: BLE001
                pass
            members.append({"name": name, "ip": ip,
                            "ping": ("%d ms" % lat) if lat else "—",
                            "kind": "remote", "ss": int(r.get("ss") or 0),
                            "share": int(r.get("share") or 0),
                            "token": _tk})
        # 经朋友转发的成员（他人局域网，紫标）
        import time as _t
        for _ip, _rp in list(getattr(self, "_relay_peers", {}).items()):
            if _ip in seen or not _ip:
                continue
            if _t.monotonic() - _rp.get("ts", 0) > 10.0:
                continue
            seen.add(_ip)
            members.append({"name": _rp.get("name", "异地成员"), "ip": _ip,
                            "ping": "中转", "kind": "relay",
                            "ss": int(_rp.get("ss") or 0), "share": 0,
                            "token": ""})
        # 局域网成员（同 Wi-Fi，UDP 发现；备注"局域网"）
        for p in getattr(self, "_lan_peers", []) or []:
            ip = p.get("ip", "")
            if not ip or ip in seen:
                continue
            seen.add(ip)
            members.append({"name": p.get("name", "局域网用户"), "ip": ip,
                            "ping": "LAN", "kind": "lan",
                            "ss": int(p.get("ss") or 0),
                            "share": int(p.get("share") or 0),
                            "token": p.get("tk", "")})
        if members != self._lan_members:
            self._lan_members = members
            self.update()

    def _load_windows(self, force=True):
        """加载可共享窗口（真实 list_windows，后台）。

        content 抽屉每帧都会调 _load_windows(False)，必须节流，否则列表为空时
        会每帧起一条后台线程反复全量枚举窗口 —— 既卡又让刷新按钮看似失效。
        """
        import time as _time
        now = _time.monotonic()
        if getattr(self, "_win_loading", False):
            return
        if not force:
            # 非强制：有列表就别扫；没列表也至少隔 1.5s 才重试一次
            if self._share_windows:
                return
            if now - getattr(self, "_win_last_ts", 0.0) < 1.5:
                return
        self._win_loading = True
        self._win_last_ts = now
        self._win_gen += 1
        gen = self._win_gen
        import threading

        def work():
            try:
                import screenshare as ss
                ws = ss.list_windows()
                out = []
                for w in ws:
                    out.append({"title": getattr(w, "title", "") or "",
                                "hwnd": int(getattr(w, "hwnd", 0) or 0)})
                if gen == self._win_gen:               # 只采纳最新一次扫描的结果
                    self._share_windows = out
                    self._win_err = ""
            except Exception as exc:                   # noqa: BLE001
                if gen == self._win_gen:
                    self._win_err = str(exc)
            finally:
                if gen == self._win_gen:
                    self._win_loading = False
            # 不在这里调 self.update()：后台线程碰 QWidget 是线程不安全的。
            # 主线程的 _tick 每帧都在 update()，列表数据换了自然会被重绘。

        threading.Thread(target=work, daemon=True).start()

    def _draw_refresh(self, p, r, color=None):
        """刷新图标（圆箭头）。"""
        _c = color or RING_SKY
        pen = QPen(_c, max(1.6, r.width() * 0.09))
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        arc = QRectF(r.center().x() - r.width() * 0.28,
                     r.center().y() - r.height() * 0.28,
                     r.width() * 0.56, r.height() * 0.56)
        p.drawArc(arc, 55 * 16, 280 * 16)
        a = r.center().x() + r.width() * 0.30
        b = r.center().y() - r.height() * 0.16
        s = r.width() * 0.17
        p.setPen(Qt.NoPen)
        p.setBrush(_c)
        p.drawPolygon(QPolygonF([QPointF(a - s, b - s * 0.9),
                                 QPointF(a + s, b + s * 0.4),
                                 QPointF(a - s * 0.9, b + s)]))

    def _refresh_apps(self):
        """软件卸载页「刷新」按钮：真的重扫，并显示进行中/完成状态。"""
        if self._apps_scanning:
            self._set_toast("正在刷新软件列表，请稍候…")
            return
        self._apps_loaded = False
        self._apps_status = "正在刷新软件列表…（扫描注册表与程序目录）"
        self._set_toast("正在刷新软件列表…")
        self._load_apps_async(force=True)
        self.update()

    def _set_toast(self, msg, kind=None):
        self._toast = msg
        self._toast_start = self._clock
        self._toast_until = self._clock + 3200
        if kind is None:
            # 由文案推断语义色，避免改动所有调用点
            m = (msg or "")
            if any(k in m for k in ("失败", "错误", "异常", "不可用", "无法")):
                kind = "error"
            elif any(k in m for k in ("完成", "成功", "已就绪", "已清理", "已优化", "已是最新")):
                kind = "success"
            else:
                kind = "info"
        self._toast_kind = kind
        self.update()

    def _invoke_ui(self, fn):
        """在主线程执行后台线程投递的 UI 回调（异常不外抛，避免打断事件循环）。"""
        try:
            if callable(fn):
                fn()
        except Exception:                              # noqa: BLE001
            pass

    def _post_ui(self, fn):
        """线程安全地请求主线程执行 fn（从主线程调用也无害，只是延后一轮事件）。"""
        try:
            self._ui_call.emit(fn)
        except Exception:                              # noqa: BLE001
            pass

    def _sync_opt_states(self, instant=False):
        """把首页选项的开关同步成系统真实状态（SAC / 开机自启）。

        之前 _opt_on 写死且从不更新 → 点开关只弹 toast，开关不动（"有反应没动画"）。
        instant=True 时动画进度直接到位（进入页面/启动时用）；
        False 则交给 _tick 从当前进度平滑滑过去（切换后播放动画）。
        """
        try:
            import sac
            st, _err, _kind = sac.read_state_ex()
            if st is not None:
                self._opt_on[2] = (st == sac.STATE_ON)
        except Exception:                              # noqa: BLE001
            pass
        try:
            import autostart
            self._opt_on[3] = bool(autostart.is_enabled())
        except Exception:                              # noqa: BLE001
            pass
        # 4 = 允许后台运行（关闭到托盘），本地配置
        self._opt_on[4] = bool(getattr(self, "_bg_enabled", True))
        if instant:
            for k in HOME_TOGGLE_ROWS:
                self._opt_anim[k] = 1.0 if self._opt_on[k] else 0.0

    def _toggle_sac(self):
        try:
            import sac
            st, err, _kind = sac.read_state_ex()
            if st is None:
                self._set_toast(err or "读取 SAC 失败")
                return
            target = sac.STATE_OFF if st == sac.STATE_ON else sac.STATE_ON
            _ok, msg = sac.set_state(target)
            self._sync_opt_states()
            self._set_toast(msg or "已切换 SAC")
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("SAC 操作失败：%s" % exc)

    def _toggle_autostart(self):
        try:
            import autostart
            cur = autostart.is_enabled()
            ok, info = autostart.set_enabled(not cur)
            self._sync_opt_states()
            if ok:
                if cur:
                    self._set_toast("开机自启已关闭")
                else:
                    self._set_toast("开机自启已开启：登录后自动驻留托盘")
            else:
                self._set_toast("自启设置失败：%s" % (info or "未知错误"))
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("自启操作失败：%s" % exc)

    # ---------------- 后台托盘运行 ----------------
    def _tray_qicon(self):
        """托盘图标（注意别叫 _app_icon：会遮蔽同名软件图标提取方法）。"""
        try:
            import sys as _sys
            from PySide6.QtGui import QIcon
            base = getattr(_sys, "_MEIPASS", HERE)
            for p in (os.path.join(base, "resources", "app.ico"),
                      os.path.join(HERE, "resources", "app.ico")):
                if os.path.isfile(p):
                    ic = QIcon(p)
                    if not ic.isNull():
                        return ic
            return self.windowIcon()
        except Exception:                              # noqa: BLE001
            return self.windowIcon()

    def _build_tray(self):
        """创建系统托盘图标 + 菜单。无托盘环境（无头测试）直接跳过。"""
        if self._tray is not None:
            return
        try:
            from PySide6.QtWidgets import QSystemTrayIcon, QMenu
            from PySide6.QtGui import QAction
            avail = QSystemTrayIcon.isSystemTrayAvailable()
            _tray_log("build_tray: available=%s" % avail)
            if not avail:
                return
            tray = QSystemTrayIcon(self._tray_qicon(), self)
            tray.setToolTip("Yuhub")
            menu = QMenu()
            act_show = QAction("显示主界面", menu)
            act_hide = QAction("隐藏到托盘", menu)
            act_quit = QAction("退出 Yuhub", menu)
            act_show.triggered.connect(self.restore_from_tray)
            act_hide.triggered.connect(self.hide)
            act_quit.triggered.connect(self.request_quit)
            menu.addAction(act_show)
            menu.addAction(act_hide)
            menu.addSeparator()
            menu.addAction(act_quit)
            tray.setContextMenu(menu)
            tray.activated.connect(self._on_tray_activated)
            self._tray = tray
            self._tray_menu = menu
            self._apply_tray_visibility()
            _tray_log("build_tray: ok visible=%s" % tray.isVisible())
        except Exception as exc:                       # noqa: BLE001
            _tray_log("build_tray: FAIL %r" % (exc,))
            self._tray = None

    def _show_tray_hint(self, title, body, msecs=4500):
        """托盘气泡提示（失败不影响主流程，但落日志）。"""
        try:
            if self._tray is not None:
                self._tray.showMessage(title, body, self._tray.icon(), msecs)
        except Exception as exc:                       # noqa: BLE001
            _tray_log("showMessage FAIL %r" % (exc,))

    def _can_background(self):
        """当前是否应该「收进托盘继续运行」（而不是真退出）。"""
        if getattr(self, "_quitting", False):
            return False
        if not getattr(self, "_bg_enabled", True):
            return False
        if getattr(self, "_tray", None) is None:
            self._build_tray()
        return getattr(self, "_tray", None) is not None

    def _hide_to_tray(self, title="Yuhub 已收进系统托盘",
                      body="仍在后台运行，点击托盘图标可重新打开"):
        self._tray_hint_shown = True
        self.hide()
        _tray_log("hide_to_tray: state=%s" % getattr(self, "_state", ""))
        self._show_tray_hint(title, body)

    def _reset_after_exit(self):
        """退出动画后收进托盘：把界面复位回 8 球环，下次打开不是空白/退出帧。"""
        try:
            self._state = "ring"
            self._intro_t = SPLIT_MS + ZOOM_MS + ICON_PLAY_MS
            self._exit_t = 0.0
            self._exit_to_tray = False
            self._exit_flight_started = False
            self._close_hold = False
            self._close_hold_ms = 0.0
            self._input_active = None
            self._input_buf = ""
            self._input_sel_all = False
            self._about = False
            self.update()
        except Exception:                              # noqa: BLE001
            pass

    def _finish_exit_action(self):
        """退出动画播完：开启后台运行且有托盘 → 收进托盘；否则真退出。"""
        if getattr(self, "_exit_flight_started", False):
            return
        if self._can_background():
            self._reset_after_exit()
            self._hide_to_tray("Yuhub 已收进系统托盘",
                               "仍在后台运行；右键托盘图标可退出，左键点击可打开")
            return
        self._quitting = True
        _tray_log("finish_exit: real quit")
        self.close()

    # ---------------- 光球 ⇄ 水滴托盘飞行动画 ----------------
    def _cancel_flight(self):
        ov = getattr(self, "_flight", None)
        self._flight = None
        self._flight_mode = None
        if ov is not None:
            try:
                ov.stop()
            except Exception:                          # noqa: BLE001
                pass

    def _start_flight(self, mode, start, end, radius, on_done):
        self._cancel_flight()
        try:
            ov = TrayFlightOverlay(start, end, radius, mode, on_done)
            self._flight = ov
            self._flight_mode = mode
            ov.start()
            _tray_log("flight %s start: %s -> %s" %
                      (mode, (int(start.x()), int(start.y())),
                       (int(end.x()), int(end.y()))))
            return True
        except Exception as exc:                       # noqa: BLE001
            _tray_log("flight %s FAIL %r" % (mode, exc))
            self._flight = None
            self._flight_mode = None
            return False

    def _launch_exit_flight(self):
        """长按关闭：光球聚拢完成后，交给全屏层变水滴飞向任务栏托盘。"""
        self._exit_flight_started = True
        try:
            start = self.mapToGlobal(QPoint(int(round(self._cx)),
                                            int(round(self._cy))))
            end = _tray_icon_point()
            r0 = self._S * BALL_CENTER_R
            ok = self._start_flight("hide", start, end, r0,
                                    self._on_hide_flight_done)
            if not ok:
                self._exit_flight_started = False
                self._finish_exit_action()
                return
            self.hide()             # 主窗先隐去，由透明飞行层无缝合接光球
        except Exception as exc:                       # noqa: BLE001
            _tray_log("exit flight FAIL %r" % (exc,))
            self._exit_flight_started = False
            self._finish_exit_action()

    def _on_hide_flight_done(self):
        """水滴已飞进托盘消失：复位主界面并给出托盘气泡。"""
        self._flight = None
        self._flight_mode = None
        self._reset_after_exit()
        self._hide_to_tray("Yuhub 已收进系统托盘",
                           "仍在后台运行；右键托盘图标可退出，左键点击可打开")

    def _screen_center_target(self):
        """返回 (屏幕中心全局坐标, 窗口居中后的左上角 x, y)。"""
        from PySide6.QtWidgets import QApplication
        if getattr(self, "_is_fullscreen", False):
            p = self.mapToGlobal(QPoint(int(round(self._cx)),
                                        int(round(self._cy))))
            return QPointF(p), self.x(), self.y()
        scr = QApplication.primaryScreen().availableGeometry()
        gx = scr.x() + scr.width() / 2.0
        gy = scr.y() + scr.height() / 2.0
        left = int(round(gx - self._cx))
        top = int(round(gy - self._cy))
        return QPointF(gx, gy), left, top

    def _on_show_flight_done(self):
        """水滴飞回显示器中心变成光球：主窗以 rejoin 从光球展开 8 球环。"""
        self._flight = None
        self._flight_mode = None
        try:
            _center, lx, ly = self._screen_center_target()
            if not getattr(self, "_is_fullscreen", False):
                self.move(lx, ly)
            self._sel = 0
            self._state = "rejoin"
            self._intro_t = 0.0
            self._exit_t = 0.0
            self._exit_to_tray = False
            self._exit_flight_started = False
            self._close_hold = False
            self._close_hold_ms = 0.0
            self._input_active = None
            self._input_buf = ""
            self._input_sel_all = False
            self._about = False
            self._return_from = None
            self._hover = -1
            self.update()
        except Exception as exc:                       # noqa: BLE001
            _tray_log("show flight done FAIL %r" % (exc,))
        self.show_main()

    def restore_from_tray(self):
        """托盘点击「打开」：播水滴飞回中心→变光球→展开菜单动画。"""
        if self.isVisible() and not self.isMinimized():
            if self._state == "exit":
                self._cancel_flight()
                self._reset_after_exit()
            self.show_main()
            return
        if self._flight is not None and self._flight_mode == "show":
            return                      # 已经在飞回来的路上，勿重复启动
        # 取消可能还在进行的「隐藏飞行 / 退出动画」，复位界面
        self._cancel_flight()
        if self._state == "exit" or getattr(self, "_exit_to_tray", False):
            self._reset_after_exit()
        try:
            center, _lx, _ly = self._screen_center_target()
            start = _tray_icon_point()
            r0 = self._S * BALL_CENTER_R
            ok = self._start_flight("show", start, center, r0,
                                    self._on_show_flight_done)
            if ok:
                return
        except Exception as exc:                       # noqa: BLE001
            _tray_log("show flight FAIL %r" % (exc,))
        self.show_main()

    def _apply_tray_visibility(self):
        if self._tray is None:
            return
        try:
            if getattr(self, "_bg_enabled", True):
                self._tray.show()
            else:
                self._tray.hide()
        except Exception:                              # noqa: BLE001
            pass

    def _on_tray_activated(self, reason):
        try:
            from PySide6.QtWidgets import QSystemTrayIcon
            if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
                if (self.isVisible() and not self.isMinimized()
                        and self._state != "exit"):
                    self.hide()
                else:
                    self.restore_from_tray()
        except Exception:                              # noqa: BLE001
            pass

    def show_main(self):
        """立即恢复主窗口到前台（托盘恢复动画由 restore_from_tray 承担）。"""
        self._cancel_flight()
        try:
            self.setWindowState((self.windowState() & ~Qt.WindowMinimized)
                                | Qt.WindowActive)
            self.show()
            self.raise_()
            self.activateWindow()
        except Exception:                              # noqa: BLE001
            pass

    def start_in_background(self):
        """--minimized 开机自启：直接驻留托盘，不弹窗口。返回是否成功隐藏。"""
        self._build_tray()
        if self._tray is not None and getattr(self, "_bg_enabled", True):
            self._apply_tray_visibility()
            self._show_tray_hint("Yuhub 正在后台运行",
                                 "点击托盘图标可打开主界面（可能在右下角 ^ 里）", 4000)
            return True
        self.show()
        return False

    def request_quit(self):
        """托盘菜单「退出 Yuhub」：真正退出（跳过收进托盘）。"""
        _tray_log("request_quit")
        self._quitting = True
        self._cancel_flight()
        try:
            self.close()
        except Exception:                              # noqa: BLE001
            pass
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.quit()
        except Exception:                              # noqa: BLE001
            pass

    def _toggle_background(self):
        """首页「允许后台运行」开关：切换后立即生效并持久化。"""
        target = not bool(getattr(self, "_bg_enabled", True))
        if target and getattr(self, "_tray", None) is None:
            self._build_tray()
            if getattr(self, "_tray", None) is None:
                self._bg_enabled = False
                _save_bg_enabled(False)
                self._sync_opt_states()
                self._set_toast("系统托盘不可用，无法开启后台运行")
                self.update()
                return
        self._bg_enabled = target
        _save_bg_enabled(self._bg_enabled)
        self._sync_opt_states()
        self._apply_tray_visibility()
        if self._bg_enabled:
            self._set_toast("已开启后台运行：关闭窗口会收进系统托盘")
            self._show_tray_hint(
                "Yuhub 后台运行已开启",
                "关闭窗口后会收进任务栏托盘（若看不到，点右下角 ^ 查看）")
        else:
            self._set_toast("已关闭后台运行：关闭窗口将直接退出")
        self.update()

    # ------------------------------------------------------------ 自动更新
    def _on_periodic_update_tick(self):
        """每 30 分钟运行期自动复查（与 1.1.9 一致）。"""
        if self._update_pending is not None or self._update_busy:
            return
        if not self.isVisible():
            return
        self._check_update_silent(source="periodic")

    def _check_update_silent(self, source="startup"):
        """静默检查：只在发现新版本时弹窗；失败仅记日志，不打扰用户。"""
        if self._update_busy:
            return
        self._update_busy = True
        self._update_check_source = source
        try:
            import updater
            from version import VERSION
            label = {"startup": "启动", "periodic": "定时",
                     "manual": "手动"}.get(source, source)
            updater.log_event("%s检查更新开始（当前 %s）" % (label, VERSION))
        except Exception:                              # noqa: BLE001
            pass
        try:
            from update_ui import UpdateChecker
            from version import VERSION
            th = UpdateChecker(VERSION)
            th.found.connect(self._on_update_found)
            if source == "manual":
                th.failed.connect(self._on_update_failed_manual)
                th.finished_.connect(self._on_update_check_done_manual)
            else:
                th.finished_.connect(self._on_update_check_done)
            self._updater_thread = th
            th.start()
        except Exception as exc:                       # noqa: BLE001
            self._update_busy = False
            self._update_check_source = None
            try:
                import updater
                updater.log_event("启动检查更新线程失败：%r" % (exc,))
            except Exception:                          # noqa: BLE001
                pass
            if source == "manual":
                self._set_toast("检查失败：%s" % exc)

    def _on_update_check_done(self):
        self._update_busy = False

    def _on_update_failed_manual(self, err):
        self._upd_manual_err = err or "未知错误"
        self._set_toast("检查失败：%s" % self._upd_manual_err)

    def _on_update_check_done_manual(self):
        self._update_busy = False
        if self._upd_manual_result is None and not self._upd_manual_err:
            self._set_toast("已是最新版本")

    def _on_update_found(self, info):
        """后台线程发现新版 → 主线程弹窗（窗口收在托盘时先挂起）。"""
        source = self._update_check_source
        self._update_check_source = None
        if source == "manual":
            self._upd_manual_result = info
        tag = getattr(info, "tag", "") or ""
        try:
            import updater
            updater.log_event("检测到可更新版本 %s（检查来源：%s）"
                              % (tag, source or "?"))
        except Exception:                              # noqa: BLE001
            pass
        # 自动检查对同一版本只提示一次（用户点过「稍后提醒」后不再重复弹）
        if source in ("startup", "periodic") and tag \
                and tag == self._update_last_prompted:
            return
        if source in ("startup", "periodic"):
            self._update_last_prompted = tag
        # 收在托盘（或还在加载界面）时不弹窗打扰，等窗口显示后再补弹
        if not self.isVisible():
            self._update_pending = info
            try:
                import updater
                updater.log_event("窗口尚未显示，已挂起新版本 %s 的更新提示" % tag)
            except Exception:                          # noqa: BLE001
                pass
            return
        self._prompt_update(info)

    def show_update_if_pending(self):
        """窗口显示出来时，把静默/后台期间挂起的更新提示补上。"""
        info = getattr(self, "_update_pending", None)
        if info is not None:
            self._update_pending = None
            QTimer.singleShot(450, lambda i=info: self._prompt_update(i))

    def _prompt_update(self, info):
        """弹出「发现新版本」弹窗；选「立即更新」才进入下载。"""
        try:
            import updater
            from update_ui import UpdateAvailableDialog
            from version import VERSION_LABEL
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("更新界面不可用：%s" % exc)
            return
        tag = getattr(info, "tag", "") or ""
        try:
            updater.log_event("弹出更新弹窗：新版本 %s（当前 %s）"
                              % (tag, VERSION_LABEL))
        except Exception:                              # noqa: BLE001
            pass
        try:
            dlg = UpdateAvailableDialog(info, VERSION_LABEL, parent=self)
            dlg.exec()
            action = getattr(dlg, "action", "later")
        except Exception as exc:                       # noqa: BLE001
            try:
                updater.log_event("更新弹窗异常：%r" % (exc,))
            except Exception:                          # noqa: BLE001
                pass
            self._set_toast("打开更新提示失败：%s" % exc)
            return
        try:
            updater.log_event("更新弹窗选择：%s"
                              % ("立即更新" if action == "update" else "稍后提醒"))
        except Exception:                              # noqa: BLE001
            pass
        if action == "update":
            self._start_update_download(info)

    def _start_update_download(self, info, mode="update"):
        """下载更新/平刷包（后台线程），完成后交给两步改名替换器。"""
        import threading
        from PySide6.QtCore import QObject
        try:
            import updater
            from update_ui import UpdateProgressDialog
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("更新组件不可用：%s" % exc)
            return

        tag = getattr(info, "tag", "") or ""
        label = "平刷" if mode == "refresh" else "更新"
        try:
            updater.log_event("开始下载%s包：%s（%s，%s 字节）"
                              % (label, tag, getattr(info, "asset_name", ""),
                                 getattr(info, "asset_size", 0)))
        except Exception:                              # noqa: BLE001
            pass
        prog = UpdateProgressDialog(info, parent=self)
        self._dl_cancel = False
        self._upd_result = None

        class _Bridge(QObject):
            probing = Signal(str)
            status = Signal(str)
            progress = Signal(object)
            finished = Signal(bool, str, str)      # ok, msg, path

        bridge = _Bridge()
        bridge.probing.connect(prog.set_probing)
        bridge.status.connect(prog.set_status)
        bridge.progress.connect(prog.set_progress)

        def cancel():
            return bool(self._dl_cancel)

        def emit_progress(snap):
            try:
                s = dict(snap)
                if s.get("phase") == "probing":
                    s.pop("phase", None)
                    bridge.probing.emit(s.pop("status_text", "")
                                        or "正在连接更新源…")
                    return
                text = s.pop("status_text", None)
                if text:
                    bridge.status.emit(text)
                if s:
                    bridge.progress.emit(s)
            except RuntimeError:
                pass

        def work():
            try:
                ok, msg, path = updater.download_update(
                    info, on_progress=emit_progress, cancel=cancel)
            except Exception as e:                 # noqa: BLE001
                ok, msg, path = False, "下载异常：%s" % (e,), ""
            bridge.finished.emit(bool(ok), str(msg), str(path or ""))

        def on_finished(ok, msg, path):
            self._upd_result = (ok, msg, path)
            if ok:
                prog.finish_ok("更新包已就绪")
            elif msg == "已取消":
                prog.finish_fail("已取消下载")
            else:
                prog.finish_fail("下载失败：%s" % msg)

        def on_cancel():
            self._dl_cancel = True

        bridge.finished.connect(on_finished)
        prog.cancelled.connect(on_cancel)
        try:
            threading.Thread(target=work, name="YuhubUpdateDownload",
                             daemon=True).start()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("启动下载失败：%s" % exc)
            return
        prog.exec()

        r = self._upd_result
        self._upd_result = None
        if r and r[0] and r[2]:
            try:
                updater.log_event("更新包下载完成：%s" % r[2])
            except Exception:                          # noqa: BLE001
                pass
            self._apply_update(info, r[2])
        elif r and r[1] == "已取消":
            try:
                updater.log_event("用户取消下载更新包 %s" % tag)
            except Exception:                          # noqa: BLE001
                pass
        elif r:
            try:
                updater.log_event("更新包下载失败：%s" % r[1])
            except Exception:                          # noqa: BLE001
                pass
            self._set_toast("下载失败：%s" % r[1])

    def _apply_update(self, info, package):
        """把更新交给替换器：体检 → 拷自己当替换器 → 拉起 → 等暗号才退出。"""
        import sys
        try:
            import updater
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("更新模块不可用：%s" % exc)
            return
        tag = getattr(info, "tag", "") or ""

        def _log(msg):
            try:
                updater.log_event(msg)
            except Exception:                          # noqa: BLE001
                pass

        if not getattr(sys, "frozen", False):
            _log("源码运行模式，跳过自动替换")
            self._set_toast("源码运行模式不支持自动替换，请用打包后的 "
                            "Yuhub.exe 测试")
            return

        fine, why = updater.check_package_runnable(package)
        if not fine:
            _log("更新包体检不合格：%s（%s）" % (why, package))
            self._set_toast("更新包有问题：%s" % why)
            return

        try:
            payload = updater.build_request(
                package, updater.sys_executable(), os.getpid(),
                new_version=tag)
            staged = updater.stage_updater(payload)
            # 副本带 requireAdministrator 清单：必须传 staged 判提权，
            # 否则桌面/下载目录会被误判为免提权 → WinError 740 静默失败
            need_admin = updater.needs_elevation(payload["target_exe"],
                                                 updater_exe=staged)
            ok, msg = updater.launch_updater(staged, payload,
                                             elevated=need_admin)
        except Exception as e:                         # noqa: BLE001
            _log("启动更新程序异常：%r" % (e,))
            self._set_toast("启动更新失败：%s" % (e,))
            return

        if not ok:
            _log("启动更新程序失败：%s" % msg)
            self._set_toast(msg)
            return

        _log("已拉起替换器：target=%s need_admin=%s staged=%s ack=%s"
             % (payload.get("target_exe"), need_admin, staged,
                payload.get("ack_file", "")))
        self._set_toast("正在启动更新程序（如弹出 UAC 请点「是」）…")
        self._await_updater_ack_then_quit(payload.get("ack_file") or "")

    def _await_updater_ack_then_quit(self, ack_file, timeout=None):
        """轮询替换器启动暗号，拿到了才退出自己；超时不退出并提示。"""
        try:
            import updater
        except Exception:                              # noqa: BLE001
            updater = None
        limit = (getattr(updater, "ACK_TIMEOUT", 45) if timeout is None
                 else float(timeout))
        deadline = time.time() + limit

        def _log(msg):
            try:
                if updater is not None:
                    updater.log_event(msg)
            except Exception:                          # noqa: BLE001
                pass

        def tick():
            if (not ack_file) or os.path.exists(ack_file):
                _log("替换器已确认启动（ack=%s），程序即将退出以完成更新"
                     % ack_file)
                self._set_toast("正在更新，程序即将重启…")
                QTimer.singleShot(600, self.request_quit)
                return
            if time.time() >= deadline:
                _log("等待替换器启动超时（%ss，ack=%s）；程序保持运行，"
                     "详见 %%LOCALAPPDATA%%\\Yuhub\\update\\replace.log"
                     % (limit, ack_file))
                self._set_toast(
                    "更新程序未能启动，程序不会关闭。请重试；"
                    "详情见 %LOCALAPPDATA%\\Yuhub\\update\\replace.log")
                return
            QTimer.singleShot(250, tick)

        QTimer.singleShot(250, tick)

    def _check_update(self):
        """首页「检查更新」：手动检查（发现新版必弹窗，无新版/失败有提示）。"""
        if self._update_busy:
            self._set_toast("正在检查更新…")
            return
        self._upd_manual_result = None
        self._upd_manual_err = ""
        self._set_toast("正在检查更新…")
        self._check_update_silent(source="manual")

    def _repair_current_version(self):
        """首页「平刷当前版本」：从 GitHub 取同 tag 的 exe 覆盖安装。

        与「检查更新」的区别：这里按当前版本号精确取 release/tags/<tag>，
        不会升级也不会降级；用于修复文件损坏、组件缺失或更新后异常。
        远端 tag/size/sha256 任一不满足就拒绝，不让用户平刷到不明文件。
        """
        import threading
        from PySide6.QtCore import QObject
        try:
            import updater
            from version import VERSION, VERSION_LABEL
            from update_ui import RefreshCurrentDialog
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("更新组件不可用：%s" % exc)
            return

        tag = "v" + str(VERSION).lstrip("v")
        try:
            updater.log_event("首页触发平刷当前版本：%s" % tag)
        except Exception:                              # noqa: BLE001
            pass
        self._set_toast("正在查询 %s 的官方安装包…" % tag)

        class _Bridge(QObject):
            found = Signal(object)
            failed = Signal(str)

        bridge = _Bridge()
        state = {"done": False, "info": None, "err": ""}

        def on_found(i):
            state["info"] = i
            state["done"] = True

        def on_failed(e):
            state["err"] = e
            state["done"] = True

        bridge.found.connect(on_found)
        bridge.failed.connect(on_failed)

        def work():
            try:
                info, err = updater.fetch_release_by_tag(tag)
                if err:
                    bridge.failed.emit("查询失败：" + err)
                elif info is None:
                    bridge.failed.emit("GitHub 上没有找到 %s 的发布包" % tag)
                elif (getattr(info, "tag", "") or "") != tag:
                    bridge.failed.emit("远端版本 %s 与本机 %s 不一致，已拒绝平刷"
                                       % (getattr(info, "tag", ""), tag))
                elif not getattr(info, "asset_url", ""):
                    bridge.failed.emit("该版本没有可下载的 Yuhub.exe")
                elif not getattr(info, "sha256", ""):
                    bridge.failed.emit("该版本的发布包没有 sha256 摘要，已拒绝平刷")
                else:
                    bridge.found.emit(info)
            except Exception as exc:                   # noqa: BLE001
                bridge.failed.emit("查询异常：%s" % exc)

        threading.Thread(target=work, name="YuhubRepairLookup",
                         daemon=True).start()

        timer = QTimer(self)
        t0 = time.time()

        def poll():
            if not state["done"] and time.time() - t0 < 30.0:
                return
            timer.stop()
            self._repair_lookup = None          # 允许 GC
            if state["err"]:
                try:
                    updater.log_event("平刷查询失败：%s" % state["err"])
                except Exception:                # noqa: BLE001
                    pass
                self._set_toast(state["err"])
                return
            info = state["info"]
            if info is None:
                self._set_toast("平刷查询超时，请稍后重试")
                return
            try:
                dlg = RefreshCurrentDialog(info, VERSION_LABEL, parent=self)
                dlg.exec()
                action = getattr(dlg, "action", "cancel")
            except Exception as exc:               # noqa: BLE001
                self._set_toast("平刷确认框失败：%s" % exc)
                return
            try:
                updater.log_event("平刷确认框选择：%s"
                                  % ("立即平刷" if action == "refresh" else "取消"))
            except Exception:                      # noqa: BLE001
                pass
            if action == "refresh":
                self._start_update_download(info, mode="refresh")

        timer.timeout.connect(poll)
        timer.start(100)
        self._repair_lookup = (timer, bridge, state)   # 防 GC

    def _accel_exe(self):
        for p in (os.path.join(HERE, "accel", "YuhubAccel.exe"),
                  os.path.join(HERE, "accel-framework", "out", "YuhubAccel.exe")):
            if os.path.isfile(p):
                return p
        return None

    def _stop_accel(self, toast=True):
        """停止加速内核并还原 hosts（幂等）。"""
        exe = self._accel_exe()
        p = self._accel_proc
        self._accel_proc = None
        if p is not None:
            try:
                p.terminate()
            except Exception:
                pass
            try:
                p.wait(timeout=3)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        if exe:
            try:
                import subprocess
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.run([exe, "hosts-clean"], capture_output=True,
                               timeout=15, creationflags=flags)
            except Exception:
                pass
        self._accel_on = False
        self._accel_status = {"state": "stopped",
                              "message": "加速已停止，hosts 已还原"}
        self._accel_nodes = []
        if toast:
            self._set_toast("加速已关闭，hosts 已还原")
        self.update()

    def _accel_targets_arg(self):
        """当前选择的加速项目，转成内核参数（github / steam / github,steam）。"""
        tgt = getattr(self, "_accel_targets", None)
        if not isinstance(tgt, dict):
            tgt = {"github": True, "steam": True}
        keys = []
        if tgt.get("github", True):
            keys.append("github")
        if tgt.get("steam", True):
            keys.append("steam")
        return ",".join(keys)

    def _toggle_accel_target(self, key):
        """切换 GitHub / Steam 加速项目：持久化；运行中切换则按新目标重启。"""
        if key not in ("github", "steam"):
            return
        tgt = getattr(self, "_accel_targets", None)
        if not isinstance(tgt, dict):
            tgt = {"github": True, "steam": True}
            self._accel_targets = tgt
        tgt[key] = not bool(tgt.get(key, True))
        _save_accel_targets(tgt)
        any_t = bool(tgt.get("github", True)) or bool(tgt.get("steam", True))
        running = (bool(getattr(self, "_accel_on", False))
                   or getattr(self, "_accel_proc", None) is not None)
        label = "GitHub" if key == "github" else "Steam"
        if not any_t:
            if running:
                self._stop_accel(toast=False)
            self._accel_status = {
                "state": "stopped",
                "message": "未选择加速项目：请先选择 GitHub 或 Steam，未选择时无法加速"}
            self._set_toast("未选择加速项目，无法加速")
            self.update()
            return
        msg = ("已选择 " + label) if tgt.get(key) else ("已取消 " + label)
        if running:
            # 运行中切换项目：停掉旧引擎并还原 hosts，再按新目标重新测速
            self._stop_accel(toast=False)
            self._start_accel_proc(msg + "，正在按新项目重新测试节点…")
        else:
            self._accel_status = {"state": "stopped",
                                  "message": msg + "；打开开关后按所选项目加速"}
            self._set_toast(msg)
            self.update()

    def _start_accel_proc(self, toast_text):
        exe = self._accel_exe()
        if not exe:
            self._set_toast("未找到加速内核 YuhubAccel.exe")
            return False
        arg = self._accel_targets_arg()
        if not arg:
            self._set_toast("未选择加速项目：请先勾选 GitHub 或 Steam")
            self.update()
            return False
        import subprocess
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self._accel_proc = subprocess.Popen(
                [exe, "serve", "--targets", arg], creationflags=flags,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._accel_on = True
            self._accel_status = {"state": "starting",
                                  "message": "正在启动并测试加速节点…"}
            self._accel_nodes = []
            self._accel_last_poll = time.monotonic()
            self._set_toast(toast_text)
            self.update()
            return True
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("加速启动失败：%s" % exc)
            self.update()
            return False

    def _toggle_accel(self):
        if self._accel_on:
            self._stop_accel(toast=True)
            return
        if not self._accel_targets_arg():
            self._set_toast("未选择加速项目：请先勾选 GitHub 或 Steam")
            self.update()
            return
        self._start_accel_proc("正在测试加速节点并写入 hosts…")

    def _retest_accel(self):
        """重新测速：停掉当前引擎（还原 hosts）后再拉起新的一轮。"""
        exe = self._accel_exe()
        if not exe:
            self._set_toast("未找到加速内核 YuhubAccel.exe")
            return
        if not self._accel_targets_arg():
            self._set_toast("未选择加速项目：请先勾选 GitHub 或 Steam")
            self.update()
            return
        self._stop_accel(toast=False)
        self._start_accel_proc("正在重新测试加速节点…")

    def _toggle_share(self):
        if not self._nickname:
            self._open_input("nick")
            return
        if self._share_on or getattr(self, "_share_opening", False):
            self._share_on = False
            self._share_opening = False
            self._share_open_seq += 1       # 作废正在后台准备的那次结果
            self._share_prepared = None
            self._share_token = ""
            self._stop_chat()
            self._stop_disk()
            self._stop_share_engine()
            self._set_toast("已关闭虚拟房间")
            self.update()
            return
        # H.264 编解码 DLL 已随 exe 内置（resources/ffmpeg，LGPL 极简构建约 7.6MB），
        # 不再首次开启时去网上拉 77MB 的完整 FFmpeg 包。
        try:
            import h264codec
            if not h264codec.available():
                self._set_toast("H.264 内置组件不可用：%s；请检查安装包完整性"
                                % h264codec.describe())
                return
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("H.264 内置组件加载失败：%s" % exc)
            return
        try:
            from screenshare import make_token
            self._share_token = make_token(self._room_code or "", "")
        except Exception:                              # noqa: BLE001
            self._share_token = "共享码"
        # H264 初始化(~300ms) + 云盘/共享服务端口绑定(可达数秒)全是阻塞活，
        # 放后台线程做，UI 立即显示「正在开启」；_tick 轮询结果后在主线程收尾。
        self._share_opening = True
        self._share_prepared = None
        self._share_open_seq += 1
        seq = self._share_open_seq
        self._set_toast("正在开启虚拟房间…")
        import threading
        threading.Thread(target=self._prepare_share_async,
                         args=(seq,), daemon=True).start()
        self.update()

    def _prepare_share_async(self, seq):
        """后台线程：完成开房的全部阻塞准备（H264 初始化、各服务端口绑定）。
        结果写入 self._share_prepared，由主线程 _tick 轮询并收尾。"""
        res = {"seq": seq, "ok": False, "msg": "", "srv": None, "enc": None,
               "port": 0, "w": 0, "h": 0}
        try:
            import screenshare as _ss
            from h264codec import H264Encoder
            from PySide6.QtWidgets import QApplication as _QA

            # 编码尺寸跟随清晰度预设（后台线程只读 primaryScreen 的几何，不碰 QWidget）
            scr = _QA.primaryScreen()
            g = scr.geometry()
            sw, sh = int(g.width()), int(g.height())
            _bitrate = 2_500_000
            try:
                from screenshare import QUALITY_PRESETS
                _q = QUALITY_PRESETS[self._share_quality % len(QUALITY_PRESETS)]
                w = max(160, int(_q[1]) // 2 * 2)
                _bitrate = int(_q[2])
                h = max(120, int(round(w * sh / max(1, sw))) // 2 * 2)
            except Exception:                          # noqa: BLE001
                scale = min(1.0, 960.0 / max(1, sw))
                w = max(160, int(sw * scale) // 2 * 2)
                h = max(120, int(sh * scale) // 2 * 2)

            # 共享推流服务：绑 0.0.0.0，端口占用自动挑空闲口。
            # 端口绝不能落到 EasyTier 的监听口（11010）上：先开共享会把它
            # 占住，之后异地联机的 easytier-core 直接起不来（见
            # _reserved_share_ports）。老值/异常值一律拉回默认口重挑。
            srv = _ss.ShareServer(self._share_token)
            ip = "0.0.0.0"
            _reserved = _reserved_share_ports()
            port = int(getattr(self, "_share_port", 0) or 0) or int(_ss.DEFAULT_PORT)
            if port in _reserved:
                port = int(_ss.DEFAULT_PORT)
            ok, detail = srv.start(ip, port, name=(self._room_code or ""))
            if not ok:
                port = _ss.pick_port(port + 1, ip=ip)
                if port in _reserved:
                    port = _ss.pick_port(int(_ss.DEFAULT_PORT), ip=ip)
                ok, detail = srv.start(ip, port, name=(self._room_code or ""))
            if not ok:
                res["msg"] = "共享服务启动失败：%s" % detail
                self._share_prepared = res
                return
            res["srv"] = srv
            res["port"] = port
            # ⚠️ H264Encoder 用 Media Foundation(COM)，有线程亲和性：必须在
            # 使用它的 capture_loop 线程里创建。这里只把参数带过去，绝不创建。
            res["w"], res["h"] = w, h
            res["bitrate"] = _bitrate
            # 云盘 / 聊天也在这里起（纯 socket + 文件，回调只写 list，不碰 QWidget）。
            # 切清晰度重建时它们一直在跑，不要重启（否则会短暂断连+清 session）。
            if getattr(self, "_share_finish_mode", "open") != "quality":
                self._start_chat()
                self._start_disk()
            res["ok"] = True
        except Exception as exc:                       # noqa: BLE001
            res["msg"] = "共享引擎初始化失败：%s" % exc
        # seq 已变（用户中途关闭/重开）→ 丢弃这次结果，避免串房
        if seq != self._share_open_seq:
            try:
                if res.get("enc") is not None:
                    res["enc"].close()
                if res.get("srv") is not None:
                    res["srv"].stop()
            except Exception:                          # noqa: BLE001
                pass
            self._stop_chat()
            self._stop_disk()
            return
        self._share_prepared = res

    def _finish_share_open(self, res):
        """主线程：后台准备完成后收尾——挂引擎对象、起 30fps 推送定时器、开聊天/云盘。"""
        self._share_opening = False
        self._share_prepared = None
        was_quality = getattr(self, "_share_finish_mode", "open") == "quality"
        self._share_finish_mode = "open"
        if not res.get("ok"):
            if res.get("srv") is not None:
                try:
                    res["srv"].stop()
                except Exception:                      # noqa: BLE001
                    pass
            self._share_token = ""
            self._set_toast(res.get("msg") or "开启房间失败")
            self.update()
            return
        # 引擎对象已在后台就绪，主线程只做挂载 + 建定时器
        self._share_srv = res["srv"]
        w, h = res["w"], res["h"]
        bitrate = res.get("bitrate", 2_500_000)
        self._share_port = str(res["port"])
        if getattr(self, "_lan_disc", None) is not None:
            self._lan_disc.ss_port = int(res["port"])
            self._lan_disc.token = self._share_token
        self._share_on = True
        self._start_share_ticker(w, h, bitrate=bitrate)
        if not was_quality:
            # 聊天 / 云盘已在后台准备线程启动（_prepare_share_async）
            self._room_log_save()
            try:
                if getattr(self, "_relay", None) is not None:
                    self._relay.send_raw("sync_req", {"room": self._room_code or ""})
                    self._relay.add_broadcast("10.126.126.255")
                    self._relay.nick = self._nickname or "我"
            except Exception:                      # noqa: BLE001
                pass
            self._set_toast("虚拟房间已开启（共享中）")
        else:
            self._set_toast("已切换清晰度并重建共享")
        self.update()

    def _room_log_path(self):
        try:
            import os as _os
            import re as _re
            nm = _re.sub(r"[^A-Za-z0-9_\-]", "_", (self._room_code or "default"))[:40]
            return _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"),
                                 "Yuhub", "rooms", nm + ".json")
        except Exception:                              # noqa: BLE001
            return ""

    def _room_log_save(self):
        """房间里有人（至少 1 人）时保存会话记录：聊天 + 仍存在的云盘文件。"""
        try:
            if not (getattr(self, "_lan_on", False) or getattr(self, "_share_on", False)):
                return
            p = self._room_log_path()
            if not p:
                return
            import json
            import os as _os
            files = []
            if self._disk_srv is not None:
                with self._disk_srv._lock:
                    for e in self._disk_srv._files.values():
                        # 只记元数据（文件名/大小）；不保存用户文件本身，也不存路径
                        files.append({"name": e.get("name", ""),
                                      "size": int(e.get("size") or 0)})
            rec = {"room": self._room_code or "", "ts": __import__("time").time(),
                   "files_available": True,
                   "msgs": [list(m) for m in getattr(self, "_chat_msgs", [])[-100:]],
                   "files": files}
            _os.makedirs(_os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
        except Exception:                              # noqa: BLE001
            pass

    def _room_log_clear(self):
        """房间没人/退出/关软件：保留文字记录（聊天 + 文件名），但文件不可下载了。

        不保存用户文件本身（不拷贝、不存本地路径）：源一消失（退房/关软件），
        记录还在，只是标记 files_available=False，界面上显示"不可下载"。
        """
        try:
            import json
            import os as _os
            p = self._room_log_path()
            if not p or not _os.path.isfile(p):
                return
            try:
                with open(p, "r", encoding="utf-8") as f:
                    rec = json.load(f)
            except Exception:                          # noqa: BLE001
                rec = {}
            rec["files_available"] = False
            rec["files"] = [{"name": str(e.get("name", "")),
                             "size": int(e.get("size") or 0)}
                            for e in (rec.get("files") or [])
                            if isinstance(e, dict)]
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
        except Exception:                              # noqa: BLE001
            pass

    def _room_log_load(self):
        """新成员进房：读本机已有记录（若存在）。"""
        try:
            import json
            import os as _os
            p = self._room_log_path()
            if not p or not _os.path.isfile(p):
                return None
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:                              # noqa: BLE001
            return None

    @staticmethod
    def _disk_session_path():
        try:
            import os as _os
            return _os.path.join(_os.path.expandvars(r"%LOCALAPPDATA%"),
                                 "Yuhub", "disk_session.json")
        except Exception:                              # noqa: BLE001
            return ""

    def _disk_save_session(self):
        """房间开着时把云盘记录写盘（房间会话内保存）；关房/关软件清。"""
        try:
            import json
            p = self._disk_session_path()
            if not p or not self._disk_srv:
                return
            rec = {"room": self._room_code or "", "files": []}
            if self._disk_srv is not None:
                with self._disk_srv._lock:
                    for e in self._disk_srv._files.values():
                        rec["files"].append({"name": e.get("name", ""),
                                             "size": int(e.get("size") or 0),
                                             "path": e.get("path", "")})
            import os as _os
            _os.makedirs(_os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(rec, f, ensure_ascii=False)
        except Exception:                              # noqa: BLE001
            pass

    def _disk_clear_session(self):
        try:
            import os as _os
            p = self._disk_session_path()
            if p and _os.path.isfile(p):
                _os.remove(p)
        except Exception:                              # noqa: BLE001
            pass

    def _disk_refresh(self):
        try:
            if self._disk_srv is None:
                self._disk_files = []
                return
            from lan_share import human_size
            items = self._disk_srv.list_files() or []
            self._disk_files = [(it.get("name", "") or "",
                                 human_size(int(it.get("size") or 0)))
                                for it in items]
            self._disk_save_session()
        except Exception:                              # noqa: BLE001
            self._disk_files = []

    def _start_disk(self):
        """进虚拟房间：起 lan_share 云盘服务端（真实 HTTP 分享）。"""
        self._stop_disk()
        try:
            import lan_share as _ls
            _ip = "0.0.0.0"          # 云盘只走异地联机虚拟网（绑定所有网卡，虚拟网 IP 可达）
            from screenshare import make_token
            _tk = make_token(self._room_code or "", "")
            srv = _ls.ShareServer(_ip, _tk, nick=self._nickname or "我")
            # 绑 0.0.0.0 不存在虚拟网卡 DAD 阶段，无需 8×0.5s 长重试
            srv.start(attempts=3, delay=0.15)
            self._disk_srv = srv
            if getattr(self, "_lan_disc", None) is not None:
                self._lan_disc.share_port = int(srv.port)
            self._disk_refresh()
        except Exception as exc:                       # noqa: BLE001
            self._disk_srv = None
            self._lan_log.append("云盘启动失败：%s" % exc)

    def _stop_disk(self):
        try:
            if self._disk_srv is not None:
                self._disk_srv.stop()
        except Exception:                              # noqa: BLE001
            pass
        self._disk_srv = None
        self._disk_files = []
        self._disk_member = None
        self._disk_member_files = []
        self._disk_clear_session()
        if getattr(self, "_lan_disc", None) is not None:
            self._lan_disc.share_port = 0

    def _disk_open_member(self, ip, port, tk, name):
        """查看成员云盘清单（ShareClient.list_files 真拉取）。"""
        try:
            from lan_share import ShareClient
            ok, res = ShareClient(ip, int(port), tk or "").list_files()
            if ok:
                self._disk_member = (ip, int(port), tk or "", name or "")
                self._disk_member_files = [(f.get("id", ""), f.get("name", ""),
                                            int(f.get("size") or 0)) for f in (res or [])]
                self._set_toast("已读取 %s 的云盘（%d 个文件）" % (name or ip, len(self._disk_member_files)))
            else:
                self._disk_member_files = []
                self._set_toast("读取云盘失败：%s" % res)
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("读取云盘失败：%s" % exc)

    def _disk_download_member(self, idx):
        """下载成员云盘里的文件（ShareClient.download 到下载目录）。"""
        try:
            if not self._disk_member or not (0 <= idx < len(self._disk_member_files)):
                return
            from lan_share import ShareClient, download_dir
            ip, port, tk, _nm = self._disk_member
            fid, fn, _sz = self._disk_member_files[idx]
            ok, res = ShareClient(ip, port, tk).download(fid, dest_dir=download_dir())
            self._set_toast(("已下载到 %s" % res) if ok else ("下载失败：%s" % res))
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("下载失败：%s" % exc)

    def _disk_add_files(self):
        """选文件加入云盘分享（真实 add_paths）。"""
        if self._disk_srv is None:
            self._set_toast("云盘未启动（先开启房间）")
            return
        try:
            from PySide6.QtWidgets import QFileDialog
            files, _ = QFileDialog.getOpenFileNames(self, "选择要分享的文件")
            if not files:
                return
            _ok, _skipped = self._disk_srv.add_paths(files)
            self._disk_refresh()
            self._room_log_save()
            self._set_toast("已加入 %d 个文件" % len(files))
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("添加文件失败：%s" % exc)

    def _disk_download(self, idx):
        """下载本机云盘列表里的一项到 Downloads（复制）。"""
        try:
            if self._disk_srv is None or not (0 <= idx < len(self._disk_files)):
                return
            name = self._disk_files[idx][0]
            # 从 ShareServer 的条目里找本地路径
            with self._disk_srv._lock:
                ent = next((e for e in self._disk_srv._files.values()
                            if e.get("name") == name), None)
            if not ent or not ent.get("path"):
                self._set_toast("找不到源文件")
                return
            import shutil
            from lan_share import download_dir
            d = download_dir()
            os.makedirs(d, exist_ok=True)
            dst = os.path.join(d, os.path.basename(ent["path"]))
            shutil.copy2(ent["path"], dst)
            self._set_toast("已下载到 %s" % dst)
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("下载失败：%s" % exc)

    def _relay_msg(self, kind, src, data):
        """收到跨网转发包（聊天 / 成员公告）。在 relay 线程里回调。"""
        try:
            if kind == "chat":
                self._chat_inbox.append({"kind": "text",
                                         "nick": data.get("nick", ""),
                                         "text": data.get("text", ""),
                                         "from_ip": src})
            elif kind == "sync_req":
                # 有人进房要历史：回发我的聊天记录 + 仍存在的云盘文件 + 云盘端口
                if str(data.get("room") or "") == (self._room_code or ""):
                    msgs = [list(m) for m in getattr(self, "_chat_msgs", [])[-80:]]
                    files = []
                    if self._disk_srv is not None:
                        with self._disk_srv._lock:
                            for e in self._disk_srv._files.values():
                                files.append([e.get("name", ""), int(e.get("size") or 0)])
                    shp = int(self._disk_srv.port) if self._disk_srv is not None else 0
                    if getattr(self, "_relay", None) is not None:
                        self._relay.send_raw("sync_reply", {
                            "room": self._room_code or "", "msgs": msgs,
                            "files": files, "share": shp, "ip": self._lan_ip})
            elif kind == "sync_reply":
                if str(data.get("room") or "") == (self._room_code or ""):
                    have = set(tuple(m) for m in self._chat_msgs)
                    for m in data.get("msgs") or []:
                        try:
                            t = (str(m[0]), str(m[1]))
                            if t not in have:
                                self._chat_msgs.append(t)
                                have.add(t)
                        except Exception:                  # noqa: BLE001
                            pass
                    if data.get("files"):
                        self._room_files = [(str(f[0]), int(f[1]))
                                            for f in data.get("files") or []]
                        if data.get("share"):
                            self._room_files_src = (data.get("ip", ""),
                                                    int(data.get("share") or 0))
                        else:
                            self._room_files_src = ("", 0)   # 源不在了 → 不可下载
                    self.update()
            elif kind == "member":
                ip = str(data.get("ip") or src or "")
                if not ip or ip == self._lan_ip:
                    return
                import time as _t
                self._relay_peers[ip] = {"name": data.get("name", "") or ("成员 %s" % ip),
                                         "ts": _t.monotonic(),
                                         "ss": int(data.get("ss") or 0)}
        except Exception:                              # noqa: BLE001
            pass

    def _drain_chat(self):
        """主线程取走 room_chat 收到的消息并刷新聊天浮层。"""
        if not self._chat_inbox:
            return
        items = self._chat_inbox[:]
        del self._chat_inbox[:]
        for rec in items:
            try:
                kind = rec.get("kind", "text")
                if kind == "text":
                    msg = rec.get("text", "")
                else:
                    msg = "[文件] %s" % rec.get("name", "")
                nm = rec.get("nick", "") or rec.get("from_ip", "")
                self._chat_msgs.append((nm, msg))
                if not (getattr(self, "_state", "") == "page" and self._sel == 5):
                    self._unread = int(getattr(self, "_unread", 0)) + 1
            except Exception:                          # noqa: BLE001
                pass
        self._room_log_save()
        self.update()

    def _start_chat(self):
        self._stop_chat()
        try:
            import room_chat as _rc
            ip = None
            bcast = ""
            try:
                if getattr(self, "_lan_on", False):
                    ip = self._lan_ip
                    bcast = "10.126.126.255"        # 异地联机虚拟网段广播
                else:
                    import screenshare as _ss4
                    ip = _ss4.primary_lan_ip() or ""
                    if ip.count(".") == 3:
                        bcast = ip.rsplit(".", 1)[0] + ".255"   # 纯局域网定向广播
            except Exception:                          # noqa: BLE001
                pass
            self._chat = _rc.RoomChat(ip or "", self._nickname or "我",
                                      on_message=lambda rec: self._chat_inbox.append(rec),
                                      bcast=bcast)
            self._chat.start()
        except Exception as exc:                       # noqa: BLE001
            self._chat = None
            self._lan_log.append("聊天启动失败：%s" % exc)

    def _stop_chat(self):
        try:
            if self._chat is not None:
                self._chat.stop()
        except Exception:                              # noqa: BLE001
            pass
        self._chat = None

    def _send_chat(self, text):
        if self._chat is None:
            self._set_toast("聊天未连接（先进入房间）")
            return
        try:
            if getattr(self, "_relay", None) is not None:
                try:
                    self._relay.send_chat(self._nickname or "我", text)
                except Exception:                  # noqa: BLE001
                    pass
            rec = self._chat.send_text(text)
            if isinstance(rec, dict) and rec.get("error"):
                self._set_toast("发送失败：%s" % rec.get("error"))
            elif isinstance(rec, dict):
                self._chat_inbox.append(rec)
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("发送失败：%s" % exc)

    def _stop_watch(self):
        try:
            if getattr(self, "_watch_client", None) is not None:
                self._watch_client.stop()
        except Exception:                              # noqa: BLE001
            pass
        self._watch_client = None
        self._watch_on = False
        self._watch_img = None

    def _start_watch(self, host, port, token):
        """直连观看（只对局域网/异地联机成员开放，不走转发）。"""
        self._stop_watch()
        try:
            from screenshare import FrameClient
            from h264codec import H264Decoder
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("观看组件不可用：%s" % exc)
            return
        dec_box = {"d": None}

        def on_frame(typ, seq, w, h, payload):
            try:
                d = dec_box["d"]
                if d is None:
                    d = dec_box["d"] = H264Decoder()
                r = d.decode(payload)
                if r:
                    dw, dh, bgra = r
                    img = QImage(bgra, dw, dh, dw * 4,
                                 QImage.Format_ARGB32).copy()
                    self._watch_img = img
                    self.update()
            except Exception:                          # noqa: BLE001
                pass

        try:
            c = FrameClient(host, int(port), token or "", on_frame)
            c.start()
            self._watch_client = c
            self._watch_on = True
            self._set_toast("正在观看 %s:%s" % (host, port))
            self.update()
        except Exception as exc:                       # noqa: BLE001
            self._set_toast("观看失败：%s" % exc)

    def _stop_share_engine(self):
        self._share_prev = None
        try:
            if getattr(self, "_lan_disc", None) is not None:
                self._lan_disc.ss_port = 0
                self._lan_disc.token = ""
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_share_timer", None) is not None:
                self._share_timer.stop()
                self._share_timer = None
        except Exception:                              # noqa: BLE001
            pass
        # 停后台抓屏线程（GdiCapture 对象在线程内创建，这里只发停止信号）
        try:
            if getattr(self, "_share_cap_stop", None) is not None:
                self._share_cap_stop.set()
        except Exception:                              # noqa: BLE001
            pass
        try:
            import threading as _th
            th = getattr(self, "_share_cap_thread", None)
            if th is not None and th.is_alive() and th is not _th.current_thread():
                th.join(timeout=1.0)
        except Exception:                              # noqa: BLE001
            pass
        self._share_cap_thread = None
        self._share_cap_stop = None
        self._share_frame_q = None
        self._share_q_lock = None
        # _share_enc 由 capture_loop 线程自己 close（MF COM 线程亲和，不能在主线程关）
        try:
            if getattr(self, "_share_srv", None) is not None:
                self._share_srv.stop()
        except Exception:                              # noqa: BLE001
            pass
        self._share_srv = None
        self._share_enc = None
        self._share_cap = None

    def _start_share_ticker(self, w, h, scr=None, bitrate=2_500_000):
        """起共享推送。抓屏+编码全在后台线程，主线程只 push（微秒级），不卡 UI。

        旧实现把 grabWindow(整屏 16MB 回读 ~47ms)+缩放+编码塞进主线程 QTimer，
        单帧 60ms+ 直接把 16ms 的动画主循环拖垮 —— 表现为"一开共享整个软件
        超级卡、画面还只有 15fps"。改成：
          后台线程 GdiCapture(StretchBlt 一次抓+缩 ~16ms) → H264 编码(~5ms)
          → 结果丢进有界队列；主线程一个轻量 QTimer 只做 push + 取本地预览。
        """
        import threading
        import collections
        import time

        stop = threading.Event()
        q = collections.deque()
        lock = threading.Lock()
        self._share_cap_stop = stop
        self._share_frame_q = q
        self._share_q_lock = lock
        self._share_cap_err = ""
        self._share_cap_frames = 0
        enc = None                      # capture_loop 线程内创建（MF COM 线程亲和）
        cap = None
        # 主线程取屏幕尺寸；后台线程只用这个数值，不碰 Qt
        try:
            from PySide6.QtWidgets import QApplication as _QA0
            _gs = _QA0.primaryScreen().geometry()
            sw, sh = int(_gs.width()), int(_gs.height())
        except Exception:                              # noqa: BLE001
            sw, sh = w, h

        def capture_loop():
            nonlocal cap, enc
            import time as _time
            try:
                from screenshare import GdiCapture, capture_window
                from h264codec import H264Encoder
                cap = GdiCapture()
                # H264Encoder 必须在本线程创建：Media Foundation 的 COM 对象
                # 跨线程用会死锁（实测只有一个线程创建、另一个线程 encode 时
                # 抓屏线程只产出 1 帧就永久卡住，画面冻结）。
                enc = H264Encoder(w, h, fps=30, bitrate=bitrate)
                self._share_enc = enc
            except Exception as exc:                   # noqa: BLE001
                self._share_cap_err = "init: %s" % exc
                return
            # sw/sh 由调用方（主线程）传入，后台线程绝不碰 Qt GUI 类
            frame_ms = 1.0 / 30.0       # 秒（next_t 是 perf_counter 秒，别用 1000/30！）
            next_t = _time.perf_counter()
            frames = 0
            stat_t = next_t
            while not stop.is_set():
                try:
                    hwnd = int(getattr(self, "_share_hwnd", 0) or 0)
                    bgra = None
                    if hwnd:
                        # 单窗口：PrintWindow 抓窗口自身，GDI 内直接缩放到 w×h
                        r = capture_window(hwnd, w, h)
                        if r:
                            bgra, _ww, _wh = r
                    else:
                        # 桌面：GDI 一次抓+缩，纯 ctypes，全程不占主线程
                        bgra = cap.grab((0, 0, sw, sh), w, h)
                    if bgra and enc is not None and not enc._closed:
                        pkts = enc.encode(bgra, w * 4)
                        # 只传纯 bytes 出线程；QImage 一律留到主线程构造
                        with lock:
                            q.clear()                   # 只保留最新帧，避免堆积
                            q.append((pkts, bytes(bgra)))
                        frames += 1
                    now = _time.perf_counter()
                    if now - stat_t >= 1.0:
                        self._share_cap_fps = frames / (now - stat_t)  # 抓屏帧率
                        frames = 0
                        stat_t = now
                except Exception as exc:                # noqa: BLE001
                    # 记录一次错误（抓屏线程静默失败会让画面冻结，必须留痕）
                    self._share_cap_err = "%s: %s" % (type(exc).__name__, exc)
                next_t += frame_ms
                delay = next_t - _time.perf_counter()
                if delay > 0:
                    stop.wait(delay)
                else:
                    next_t = _time.perf_counter()      # 落后太多就重置节拍，不追帧
            # 同线程关闭编码器（MF COM 不能跨线程 close）
            try:
                if enc is not None:
                    enc.close()
            except Exception:                          # noqa: BLE001
                pass
            try:
                if cap is not None:
                    cap.close()
            except Exception:                          # noqa: BLE001
                pass

        self._share_cap_thread = threading.Thread(
            target=capture_loop, name="ShareCapture", daemon=True)
        self._share_cap_thread.start()

        self._share_recv_frames = 0
        self._share_recv_t0 = time.monotonic()

        def tick():
            # 主线程：只取队列里的最新帧 push + 更新预览，绝不抓屏/编码
            if not self._share_on or self._share_srv is None:
                return
            item = None
            with lock:
                if q:
                    item = q.popleft()
            if item is None:
                return
            pkts, bgra = item
            try:
                # QImage 只在主线程构造（后台线程构造会 segfault——Qt GUI 线程亲和）
                self._share_prev = QImage(bgra, w, h, w * 4,
                                          QImage.Format_ARGB32).copy()
                for pkt, key in pkts:
                    self._share_srv.push(pkt, w, h,
                                         kind="h264_key" if key else "h264")
                # 真实推出帧率（每秒更新）
                self._share_recv_frames += 1
                _now = time.monotonic()
                if _now - self._share_recv_t0 >= 1.0:
                    self._share_fps = self._share_recv_frames / (_now - self._share_recv_t0)
                    self._share_recv_frames = 0
                    self._share_recv_t0 = _now
            except Exception:                          # noqa: BLE001
                pass

        self._share_timer = QTimer(self)
        self._share_timer.setInterval(16)      # 主线程轻量轮询，跟动画同频
        self._share_timer.timeout.connect(tick)
        self._share_timer.start()

    def closeEvent(self, ev):
        """关闭窗口：允许后台运行时收进托盘；真退出才停服务并清理。"""
        if self._can_background():
            ev.ignore()
            try:
                self._hide_to_tray(
                    "Yuhub 已收进系统托盘",
                    "仍在后台运行，点击托盘图标可重新打开（若看不到，点右下角 ^ 查看）")
            except Exception:                          # noqa: BLE001
                pass
            return
        self._quitting = True
        self._cancel_flight()
        _tray_log("closeEvent: real quit")
        try:
            self._lan_seq += 1          # 作废还在后台加入房间的回调
            self._lan_joining = False
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_tray", None) is not None:
                self._tray.hide()
        except Exception:                              # noqa: BLE001
            pass
        # 作废正在后台准备的开房线程，避免它晚于关闭完成又拉起 socket
        self._share_opening = False
        self._share_open_seq += 1
        self._share_prepared = None
        try:
            self._stop_watch()
        except Exception:                              # noqa: BLE001
            pass
        try:
            self._stop_disk()
        except Exception:                              # noqa: BLE001
            pass
        try:
            self._stop_chat()
        except Exception:                              # noqa: BLE001
            pass
        try:
            self._stop_share_engine()
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_lan_disc", None) is not None:
                self._lan_disc.stop()
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_relay", None) is not None:
                self._relay.stop()
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_lan_tracker", None) is not None:
                self._lan_tracker.stop()
        except Exception:                              # noqa: BLE001
            pass
        try:
            if getattr(self, "_tier", None) is not None:
                self._tier.stop()
        except Exception:                              # noqa: BLE001
            pass
        try:
            if (getattr(self, "_accel_on", False)
                    or getattr(self, "_accel_proc", None) is not None
                    or os.path.isfile(self._accel_dirty_path())):
                self._stop_accel(toast=False)
        except Exception:                              # noqa: BLE001
            pass
        self._disk_clear_session()
        self._room_log_clear()
        try:
            super().closeEvent(ev)
        except Exception:                              # noqa: BLE001
            pass
        # 主入口设置了 setQuitOnLastWindowClosed(False)（托盘常驻），
        # 因此真退出必须显式 quit，否则进程会隐匿残留。
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.instance().quit()
        except Exception:                              # noqa: BLE001
            pass

    def _toggle_lan(self):
        if self._lan_on:
            self._lan_seq += 1
            self._lan_joining = False
            try:
                if self._tier is not None:
                    self._tier.stop()
            except Exception:                          # noqa: BLE001
                pass
            self._tier = None
            try:
                if self._lan_tracker is not None:
                    self._lan_tracker.stop()
            except Exception:                          # noqa: BLE001
                pass
            try:
                if getattr(self, "_lan_beacon", None) is not None:
                    self._lan_beacon.stop()
            except Exception:                          # noqa: BLE001
                pass
            self._lan_tracker = None
            self._lan_beacon = None
            self._lan_feed = None
            self._lan_on = False
            self._lan_members = []
            self._room_log_clear()          # 退出房间：房间记录不保留
            self._set_toast("已退出房间")
            return
        if getattr(self, "_lan_joining", False):
            self._set_toast("正在加入房间，请稍候…")
            return
        if not self._nickname:
            self._open_input("nick")
            return
        if not self._room_code:
            self._open_input("room")
            return
        # 房间码 + 密码 缺一不可（旧 1.1.9 联机页的硬规则：密码至少 4 个字符）。
        # 之前漏了这步，且启动时用 (密码 or 房间码) 当 secret 回退 —— 空密码拿
        # 房间码当密钥，所以空密码也能进房。这里先拦住，并直接弹密码输入框。
        if len(self._lan_pwd_val.strip()) < 4:
            self._open_input("roompwd")
            self._set_toast("房间密码至少 4 个字符（所有人填同一个）")
            return
        import threading
        self._lan_seq += 1
        seq = self._lan_seq
        self._lan_joining = True
        self._set_toast("正在加入房间…")

        def work():
            try:
                from etier import EasyTier
                # 把 etier 的阶段日志接进链路日志（回调可能来自等联内核线程，
                # 一律经 _post_ui 回主线程改界面）
                def _elog(m):
                    self._post_ui(lambda m=m: (self._lan_log.append(str(m)),
                                               self.update()))
                t = EasyTier(on_log=_elog)
                _node = ""
                _servers = None
                try:
                    from etier import NODE_CHOICES, node_address
                    _keys = [kk for kk, _l, _a in NODE_CHOICES if kk != "auto"]
                except Exception:                  # noqa: BLE001
                    _keys = []
                    node_address = None
                if self._lan_nodes:
                    # 具体服务器：可多选（官方 -p a -p b 的等价写法）
                    try:
                        _servers = tuple(node_address(k) for k in self._lan_nodes)
                    except Exception:              # noqa: BLE001
                        _servers = None
                elif _keys and node_address is not None:
                    # 自动：只挑延迟最低的那一个中继
                    try:
                        import warmup
                        _rtt = warmup.STATE.get("nodes") or {}
                    except Exception:              # noqa: BLE001
                        _rtt = {}
                    _best = None
                    _best_ms = None
                    for k in _keys:
                        ms = _rtt.get(k)
                        if isinstance(ms, (int, float)) and (_best_ms is None or ms < _best_ms):
                            _best, _best_ms = k, ms
                    if _best is None:
                        _best = "cn_bak" if "cn_bak" in _keys else _keys[0]
                    try:
                        _servers = (node_address(_best),)
                    except Exception:              # noqa: BLE001
                        _servers = None
                _net = "yuhub-" + self._room_code      # 官方建议：网络名要独特，加前缀防撞网
                ok, ip = t.start(_net,
                                 self._lan_pwd_val,   # 只用密码当 secret，不再回退房间码
                                 hostname=self._nickname, node=_node,
                                 servers=_servers)
                if not ok:
                    self._post_ui(lambda ip=ip: (self._lan_log.append(
                        "联机失败：%s" % ip), self._finish_join_fail(seq, ip)))
                    return
                beacon = None
                feed = None
                tracker = None
                try:
                    import etier as _et
                    _log = lambda m: self._post_ui(           # noqa: E731
                        lambda m=m: (self._lan_log.append(str(m)), self.update()))
                    # 必须用本次实际分配的 rpc 端口（不是常量），否则 core 成员表连不上
                    try:
                        _rp = int(t.rpc_port())
                    except Exception:              # noqa: BLE001
                        _rp = int(getattr(_et, "RPC_PORT", 0) or 0)
                    beacon = _et.NickBeacon(ip if ip else self._lan_ip,
                                            self._nickname or "我",
                                            on_log=_log)
                    beacon.start()
                    feed = _et.CorePeerFeed(rpc_port=_rp, on_log=_log)
                    feed.start()                  # 旧页有 start；不启动就永远没成员表
                    tracker = _et.MemberTracker(
                        ip if ip else self._lan_ip, name_lookup=beacon.get_info,
                        on_log=_log,
                        alive_hints=(lambda: (beacon.live_peers() or {}).keys(),
                                     lambda: (feed.by_ip() or {}).keys()),
                        name_hint=feed.hostname_of,
                        quality_hint=feed.quality_map)
                    tracker.start()
                except Exception as exc:           # noqa: BLE001
                    tracker = None
                    self._post_ui(lambda exc=exc: self._lan_log.append(
                        "成员跟踪启动失败：%s" % exc))
                self._post_ui(lambda: self._finish_join_ok(
                    seq, t, ip, beacon, feed, tracker))
            except Exception as exc:               # noqa: BLE001
                self._post_ui(lambda exc=exc: self._finish_join_fail(seq, str(exc)))

        threading.Thread(target=work, name="YuhubLanJoin", daemon=True).start()

    def _finish_join_fail(self, seq, msg):
        """主线程：加入失败收尾（过期代号忽略）。"""
        if seq != self._lan_seq:
            return
        self._lan_joining = False
        self._set_toast("加入失败：%s" % msg)
        self.update()

    def _finish_join_ok(self, seq, tier, ip, beacon, feed, tracker):
        """主线程：加入成功，把后台创建的对象挂到界面状态并提示。"""
        if seq != self._lan_seq or getattr(self, "_quitting", False):
            # 用户在加入过程中退出了房间/关了软件：停掉刚起来的链路，不留孤儿进程
            for obj in (tracker, beacon, tier):
                try:
                    if obj is not None:
                        obj.stop()
                except Exception:                  # noqa: BLE001
                    pass
            return
        self._lan_joining = False
        if ip:
            self._lan_ip = ip            # 用真实的虚拟 IP（不是写死的 10.144.0.3）
        self._tier = tier
        self._lan_on = True
        self._lan_beacon = beacon
        self._lan_feed = feed
        self._lan_tracker = tracker
        self._lan_members = [{"name": (self._nickname or "我") + "（我）",
                              "ip": self._lan_ip, "ping": "0 ms"}]
        self._set_toast("已加入房间 %s" % self._room_code)
        self.update()

    def _paint_about(self, p):
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRect(self.rect())
        from version import VERSION_LABEL
        w = self.width() * 0.62
        h = self.height() * 0.44
        r = QRectF(self._cx - w / 2, self._cy - h / 2, w, h)
        p.setBrush(QColor(252, 252, 253))
        p.setPen(QPen(PAGE_LINE, 1))
        p.drawRoundedRect(r, 16, 16)
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(h * 0.16))
        tf.setWeight(QFont.Bold)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + 22, r.top() + 18, r.width() - 44, h * 0.22),
                   Qt.AlignLeft | Qt.AlignVCenter, "Yuhub")
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(h * 0.075))
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(r.left() + 22, r.top() + h * 0.30, r.width() - 44, h * 0.3),
                   Qt.AlignLeft | Qt.AlignTop,
                   "%s\nWindows 系统工具箱：清理 · 卸载 · 内存 · 下载 · 共享 · 联机 · 加速"
                   % VERSION_LABEL)
        p.drawText(QRectF(r.left() + 22, r.bottom() - h * 0.16, r.width() - 44, h * 0.12),
                   Qt.AlignCenter, "点击任意处关闭")

    # ---- 首页：CPU/GPU 并排 + 内存/磁盘 + 选项列表（可滚动）----
    def _paint_home(self, p, rect):
        content = self._page_frame(p, rect, 0, "Yuhub · 实时概览")
        self._home_content = content
        if self._home_detail is not None:
            self._paint_home_detail(p, content, self._home_detail)
            return
        self._home_cards = []
        self._home_opts = []
        p.save()
        p.setClipRect(content)
        gap = 14.0
        cw = (content.width() - gap) / 2
        ch = content.height() * 0.31
        top = content.top() - self._home_scroll
        specs = [("cpu", "CPU", C_CPU, False), ("gpu", "GPU", C_GPU, False),
                 ("mem", "内存", C_MEM, False), ("disk", "磁盘", C_DISK, True)]
        for j, (kind, label, col, is_bar) in enumerate(specs):
            r = QRectF(content.left() + (j % 2) * (cw + gap),
                       top + (j // 2) * (ch + gap), cw, ch)
            self._draw_stat_card(p, r, kind, label, col, is_bar)
            self._home_cards.append((kind, r))
        oy = top + 2 * (ch + gap) + 6
        oh = content.height() * 0.16
        og = 10.0
        cf = QFont("Microsoft YaHei")
        cf.setPixelSize(int(rect.height() * 0.036))
        cf.setWeight(QFont.DemiBold)
        df = QFont("Microsoft YaHei")
        df.setPixelSize(int(rect.height() * 0.026))
        for k, (title, desc) in enumerate(HOME_OPTIONS):
            r = QRectF(content.left(), oy + k * (oh + og), content.width(), oh)
            hov, prs = self._card_fb(r)
            if k == 0:
                self._draw_option_card(p, r, title,
                                       self._nickname or "点击设置昵称", cf, df,
                                       hover=hov, pressed=prs)
                p.setFont(cf)
                p.setPen(RING_SKY_INK if self._nickname else PAGE_DESC)
                p.drawText(QRectF(r.right() - 190, r.top(), 174, oh),
                           Qt.AlignRight | Qt.AlignVCenter,
                           self._nickname or "未设置")
            elif k == 1:
                self._draw_option_card(p, r, title, desc, cf, df,
                                       hover=hov, pressed=prs)
                av = oh * 0.52
                self._draw_avatar(p, QRectF(r.right() - av - 16,
                                            r.center().y() - av / 2, av, av),
                                  self._nickname)
            else:
                self._draw_option_card(p, r, title, desc, cf, df,
                                       hover=hov, pressed=prs)
                if k in HOME_TOGGLE_ROWS:
                    # 只有 SAC / 开机自启有开关；动画进度用 _opt_anim 插值
                    self._draw_switch(p, QRectF(r.right() - 66, r.top(), 56, oh),
                                      self._opt_on[k], v=self._opt_anim[k])
                else:
                    # 动作行（检查更新 / 关于 Yuhub）：不放开关，用可点的箭头提示
                    p.setFont(cf)
                    p.setPen(PAGE_DESC)
                    p.drawText(QRectF(r.right() - 46, r.top(), 30, oh),
                               Qt.AlignCenter, "›")
            self._home_opts.append((k, r))
        content_h = 2 * (ch + gap) + 6 + len(HOME_OPTIONS) * (oh + og)
        self._home_scroll_max = max(0.0, content_h - content.height())
        self._home_scroll = min(self._home_scroll, self._home_scroll_max)
        p.restore()
        if self._home_scroll_max > 1:
            self._draw_scrollbar(p, content, self._home_scroll_max, self._home_scroll)

    def _draw_scrollbar(self, p, content, s_max, s):
        track = QRectF(content.right() + 6, content.top(), 4, content.height())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(224, 224, 230))
        p.drawRoundedRect(track, 2, 2)
        frac = content.height() / (content.height() + s_max)
        hh = max(18.0, content.height() * frac)
        yy = content.top() + (content.height() - hh) * (s / s_max if s_max else 0)
        p.setBrush(QColor(176, 178, 188))
        p.drawRoundedRect(QRectF(track.left(), yy, 4, hh), 2, 2)

    def _draw_stat_card(self, p, r, kind, label, col, is_bar):
        # 图表色（高饱和）与文字色（加深）分离：数值必须 ≥4.5:1 才清晰
        ink = {"cpu": C_CPU_INK, "gpu": C_GPU_INK, "mem": C_MEM_INK,
               "disk": C_DISK_INK}.get(kind, PAGE_TITLE)
        hov, prs = self._card_fb(r)
        _drop_shadow(p, r, CORNER_CARD, blur=7, dy=3, alpha=15)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_PRESS if prs else (CARD_HOVER if hov else CARD_BG))
        p.drawRoundedRect(r, CORNER_CARD, CORNER_CARD)
        lf = QFont("Microsoft YaHei")
        lf.setPixelSize(int(r.height() * 0.15))
        lf.setWeight(QFont.DemiBold)
        p.setFont(lf)
        p.setPen(PAGE_DESC)
        head = QRectF(r.left() + 12, r.top() + 8, r.width() - 24, r.height() * 0.22)
        p.drawText(head, Qt.AlignLeft | Qt.AlignVCenter, label)
        val = (self._cur.get("disk_used", 0.0) if kind == "disk"
               else self._cur.get(kind, 0.0))
        vf = QFont("Microsoft YaHei")
        vf.setPixelSize(int(r.height() * 0.22))
        vf.setWeight(QFont.Bold)
        p.setFont(vf)
        p.setPen(ink)
        txt = ("已用 %d%%" if kind == "disk" else "%d%%") % int(val * 100)
        p.drawText(head, Qt.AlignRight | Qt.AlignVCenter, txt)
        graph = QRectF(r.left() + 12, r.top() + r.height() * 0.34,
                       r.width() - 24, r.height() * 0.54)
        if is_bar:
            self._draw_bar(p, graph, val, col)
        else:
            self._draw_spark(p, graph, list(self._hist.get(kind, [])), col)

    def _draw_spark(self, p, r, values, col):
        if len(values) < 2:
            return
        n = len(values)
        pts = []
        for i, v in enumerate(values):
            x = r.left() + r.width() * i / (n - 1)
            y = r.bottom() - r.height() * max(0.0, min(1.0, v))
            pts.append(QPointF(x, y))
        area = QPolygonF([QPointF(r.left(), r.bottom())] + pts
                         + [QPointF(r.right(), r.bottom())])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(col.red(), col.green(), col.blue(), 30))
        p.drawPolygon(area)
        pen = QPen(col, 2)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(QPolygonF(pts))

    def _draw_bar(self, p, r, ratio, col):
        bh = r.height() * 0.5
        track = QRectF(r.left(), r.top() + r.height() * 0.25, r.width(), bh)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(220, 221, 228))
        p.drawRoundedRect(track, bh / 2, bh / 2)
        fw = track.width() * max(0.0, min(1.0, ratio))
        if fw > 1:
            p.setBrush(col)
            p.drawRoundedRect(QRectF(track.left(), track.top(), fw, bh), bh / 2, bh / 2)
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(r.height() * 0.20))
        p.setFont(tf)
        p.setPen(PAGE_DESC)
        total = self._cur.get("disk_total", 0)
        used = self._cur.get("disk_used", 0) * total
        p.drawText(QRectF(r.left(), r.bottom() - r.height() * 0.24, r.width(), r.height() * 0.22),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   self._fmt_gb(used) + " / " + self._fmt_gb(total))

    def _fmt_gb(self, n):
        gb = n / (1024 ** 3)
        return ("%.0f GB" % gb) if gb >= 100 else ("%.1f GB" % gb)

    # ---- 首页详情（点卡片进入）----
    def _detail_info(self, kind):
        if kind == "cpu":
            f = ("%d MHz" % self._cpu_mhz) if self._cpu_mhz else "—"
            return [("厂商", self._cpu_vendor or "—"),
                    ("型号", self._cpu_model or "—"),
                    ("频率", f),
                    ("占用", "%d%%" % int(self._cur["cpu"] * 100)),
                    ("温度", "—")]
        if kind == "gpu":
            # 真实厂商传感器（gpu_sensors：NVML/ADL）——温度/功耗/频率/风扇
            try:
                from gpu_sensors import read_sensors
                sn = read_sensors() or {}
            except Exception:                          # noqa: BLE001
                sn = {}
            n = sn.get("name") or self._gpu["name"] or ""
            up = n.upper()
            vendor = ("NVIDIA" if any(x in up for x in ("NVIDIA", "RTX", "GTX", "GEFORCE"))
                      else "AMD" if any(x in up for x in ("AMD", "RADEON"))
                      else "Intel" if "INTEL" in up else "")
            _mem = sn.get("mem_total_mb") or self._gpu.get("vram_mb")
            vr = ("%d MB" % _mem) if _mem else "—"
            _clk = sn.get("clock_sm_mhz") or self._gpu.get("clock")
            cl = ("%d MHz" % _clk) if _clk else "—"
            _t = sn.get("temp")
            if _t is None:
                _t = self._gpu.get("temp")
            tp = ("%d°C" % _t) if _t is not None else "—"
            rows = [("厂商", vendor or "—"), ("型号", n or "—"),
                    ("频率", cl), ("显存", vr),
                    ("占用", "%d%%" % int(self._cur["gpu"] * 100)),
                    ("温度", tp)]
            if sn.get("power_w") is not None:
                lim = sn.get("power_limit_w")
                rows.append(("功耗", ("%.0f W" % sn["power_w"])
                             + ((" / %.0f W" % lim) if lim else "")))
            if sn.get("fan_percent") is not None:
                rows.append(("风扇", "%d%%" % int(sn["fan_percent"])))
            return rows
        total = getattr(self, "_mem_total", 0.0) or 0.0
        used = total * self._cur["mem"]

        def gb(x):
            return "%.1f GB" % (x / 1024 ** 3)

        return [("总量", gb(total)), ("已用", gb(used)),
                ("占用", "%d%%" % int(self._cur["mem"] * 100))]

    def _paint_home_detail(self, p, content, kind):
        self._home_back = None
        label = {"cpu": "CPU 占用", "gpu": "GPU 占用",
                 "mem": "内存占用", "disk": "磁盘使用"}[kind]
        col = {"cpu": C_CPU, "gpu": C_GPU, "mem": C_MEM, "disk": C_DISK}[kind]
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(content.height() * 0.09))
        tf.setWeight(QFont.Bold)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(content.left(), content.top(),
                          content.width() * 0.6, content.height() * 0.1),
                   Qt.AlignLeft | Qt.AlignVCenter, label)
        bh = content.height() * 0.08
        br = QRectF(content.right() - content.width() * 0.22,
                    content.top() + content.height() * 0.01,
                    content.width() * 0.22, bh)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD_BG)
        p.drawRoundedRect(br, bh / 2, bh / 2)
        bf = QFont("Microsoft YaHei")
        bf.setPixelSize(int(bh * 0.5))
        p.setFont(bf)
        p.setPen(PAGE_DESC)
        p.drawText(br, Qt.AlignCenter, "← 返回")
        self._home_back = br
        # 硬件信息行（厂商/型号/频率/显存/温度/占用）
        info = self._detail_info(kind)
        iff = QFont("Microsoft YaHei")
        iff.setPixelSize(int(content.height() * 0.042))
        p.setFont(iff)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(content.left(), content.top() + content.height() * 0.105,
                          content.width(), content.height() * 0.11),
                   Qt.AlignLeft | Qt.AlignTop | Qt.TextWordWrap,
                   "    ".join("%s %s" % (k, v) for k, v in info))
        g = QRectF(content.left(), content.top() + content.height() * 0.24,
                   content.width(), content.height() * 0.44)
        if kind == "disk":
            self._draw_bar(p, g, self._cur["disk_used"], col)
        else:
            self._draw_spark(p, g, list(self._hist.get(kind, [])), col)
            vals = list(self._hist.get(kind, [0])) or [0]
            cur = self._cur.get(kind, 0.0)
            avg = sum(vals) / len(vals)
            pk = max(vals)
            sf = QFont("Microsoft YaHei")
            sf.setPixelSize(int(content.height() * 0.05))
            p.setFont(sf)
            p.setPen(PAGE_TITLE)
            txt = "当前 %d%%    平均 %d%%    峰值 %d%%" % (
                int(cur * 100), int(avg * 100), int(pk * 100))
            p.drawText(QRectF(content.left(), g.bottom() + content.height() * 0.04,
                              content.width(), content.height() * 0.09),
                       Qt.AlignLeft | Qt.AlignVCenter, txt)

    # ---------------- 文本输入 ----------------
    def _open_input(self, kind):
        self._input_active = kind
        self._input_buf = (self._nickname if kind == "nick"
                           else self._room_code if kind == "room" else "")
        self._input_sel_all = False
        self.update()

    def _input_paste(self):
        """Ctrl+V：从系统剪贴板粘贴（多行折成单行，超长截断）。"""
        try:
            from PySide6.QtWidgets import QApplication
            txt = QApplication.clipboard().text() or ""
        except Exception:                              # noqa: BLE001
            return
        if not txt:
            return
        txt = txt.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
        if self._input_sel_all:
            self._input_buf = ""
            self._input_sel_all = False
        room = 4096 - len(self._input_buf)
        if room > 0:
            self._input_buf += txt[:room]
        self.update()

    def _input_copy(self, cut=False):
        """Ctrl+C / Ctrl+X：复制（剪切清空）当前输入内容。"""
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(self._input_buf)
        except Exception:                              # noqa: BLE001
            pass
        if cut:
            self._input_buf = ""
            self._input_sel_all = False
            self.update()

    def _commit_input(self):
        kind = self._input_active
        buf = self._input_buf.strip()
        if kind == "nick" and buf:
            self._nickname = buf
        elif kind == "room" and buf:
            self._room_code = buf
        elif kind == "chat" and buf and self._nickname:
            self._send_chat(buf)
        elif kind == "url" and buf:
            self._start_download(buf)
        elif kind == "uninst":
            self._uninst_query = buf.strip()
        elif kind == "watch":
            self._watch_on = True
            self._set_toast("正在连接观看：%s" % buf)
        elif kind == "netname":
            self._lan_netname = buf.strip()
        elif kind == "netpwd":
            self._lan_pwd_val = buf.strip()
        elif kind == "roompwd":
            self._lan_pwd_val = buf.strip()
        self._input_active = None
        self._input_buf = ""
        self._input_sel_all = False
        self.update()

    def keyPressEvent(self, ev):
        if self._input_active:
            k = ev.key()
            mods = ev.modifiers()
            ctrl = bool(mods & Qt.ControlModifier)
            if k in (Qt.Key_Return, Qt.Key_Enter):
                self._commit_input()
            elif k == Qt.Key_Escape:
                self._input_active = None
                self._input_buf = ""
                self._input_sel_all = False
                self.update()
            elif ctrl and k == Qt.Key_V:
                self._input_paste()
            elif ctrl and k == Qt.Key_C:
                self._input_copy(False)
            elif ctrl and k == Qt.Key_X:
                self._input_copy(True)
            elif ctrl and k == Qt.Key_A:
                self._input_sel_all = bool(self._input_buf)
                self.update()
            elif k in (Qt.Key_Backspace, Qt.Key_Delete):
                if self._input_sel_all:
                    self._input_buf = ""
                    self._input_sel_all = False
                elif self._input_buf:
                    self._input_buf = self._input_buf[:-1]
                self.update()
            elif (not ctrl and not (mods & Qt.AltModifier)
                  and ev.text() and ev.text().isprintable()):
                if self._input_sel_all:
                    self._input_buf = ""
                    self._input_sel_all = False
                if len(self._input_buf) < 4096:
                    self._input_buf += ev.text()
                self.update()
            ev.accept()
            return
        # 共享画面全屏时 Esc 退出（之前独立方法被这里覆盖，键盘 Esc 全屏退出失效）
        if ev.key() == Qt.Key_Escape and getattr(self, "_is_fullscreen", False):
            self._toggle_fullscreen()
            ev.accept()
            return
        super().keyPressEvent(ev)

    def _paint_input_overlay(self, p):
        title = {"nick": "设置我的名字", "room": "输入房间号",
                 "chat": "发送消息", "url": "新建下载", "uninst": "搜索程序", "watch": "观看屏幕", "netname": "网络名", "netpwd": "网络密码", "roompwd": "房间密码", "site": "添加站点"}.get(self._input_active, "")
        w = self.width() * 0.36
        h = self.height() * 0.22
        r = QRectF(self._cx - w / 2, self._cy - h / 2, w, h)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawRect(self.rect())
        p.setBrush(QColor(252, 252, 253))
        p.setPen(QPen(PAGE_LINE, 1))
        p.drawRoundedRect(r, 16, 16)
        pad = 22.0
        tf = QFont("Microsoft YaHei")
        tf.setPixelSize(int(h * 0.16))
        tf.setWeight(QFont.Bold)
        p.setFont(tf)
        p.setPen(PAGE_TITLE)
        p.drawText(QRectF(r.left() + pad, r.top() + 14, r.width() - 2 * pad, h * 0.22),
                   Qt.AlignLeft | Qt.AlignVCenter, title)
        ib = QRectF(r.left() + pad, r.top() + h * 0.42, r.width() - 2 * pad, h * 0.24)
        p.setPen(QPen(RING_SKY, 1.6))
        p.setBrush(QColor(255, 255, 255))
        p.drawRoundedRect(ib, 8, 8)
        f = QFont("Microsoft YaHei")
        f.setPixelSize(int(h * 0.10))
        p.setFont(f)
        ph = {"nick": "输入名字…", "room": "输入房间号…",
              "chat": "输入消息…", "url": "粘贴下载链接…", "uninst": "输入程序名或发布者…", "watch": "输入对方地址…", "netname": "输入网络名…", "netpwd": "输入网络密码…", "roompwd": "输入房间密码…", "site": "输入站点域名（如 example.com）…"}.get(self._input_active, "")
        avail = max(20.0, ib.width() - 24.0)
        if not self._input_buf:
            p.setPen(PAGE_DESC)
            p.drawText(ib.adjusted(12, 0, -12, 0), Qt.AlignLeft | Qt.AlignVCenter, ph)
        else:
            fm = p.fontMetrics()
            if self._input_sel_all:
                # Ctrl+A 全选态：整段蓝底白字高亮，再输入/粘贴会替换
                tw = min(avail, float(fm.horizontalAdvance(self._input_buf)))
                selr = QRectF(ib.left() + 12, ib.top() + 4,
                              max(8.0, tw) + 4, ib.height() - 8)
                p.setPen(Qt.NoPen)
                p.setBrush(RING_SKY)
                p.drawRoundedRect(selr, 4, 4)
                p.setPen(QColor(255, 255, 255))
            else:
                p.setPen(PAGE_TITLE)
            shown = fm.elidedText(self._input_buf + ("" if self._input_sel_all else "▏"),
                                  Qt.ElideLeft, int(avail))
            p.drawText(ib.adjusted(12, 0, -12, 0), Qt.AlignLeft | Qt.AlignVCenter, shown)
        sf = QFont("Microsoft YaHei")
        sf.setPixelSize(int(h * 0.078))
        p.setFont(sf)
        p.setPen(PAGE_DESC)
        p.drawText(QRectF(r.left() + pad, r.top() + h * 0.74, r.width() - 2 * pad, h * 0.16),
                   Qt.AlignLeft | Qt.AlignVCenter,
                   "回车确认 · Esc 取消 · Ctrl+V 粘贴 · Ctrl+C 复制 · Ctrl+A 全选")

    # ---------------- 鼠标 ----------------
    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            self.move(ev.globalPosition().toPoint() - self._drag)
            return
        if self._state != "ring":
            if self._state == "page":
                ppos = ev.position()
                self._mouse_pos = QPointF(ppos)
                # 页面关闭按钮的 hover 反馈
                ch = bool(self._close_rect and self._close_rect.contains(ppos))
                if ch != self._close_hover:
                    self._close_hover = ch
                    self.update()
                hit = ch or any(r.contains(ppos) for r in self._page_hits())
                self.setCursor(Qt.PointingHandCursor if hit else Qt.ArrowCursor)
            else:
                self._mouse_pos = None
                self.setCursor(Qt.ArrowCursor)
            return
        pos = ev.position()
        hit = -1
        for i, (x, y, br) in enumerate(self._ring_balls()):
            if (pos.x() - x) ** 2 + (pos.y() - y) ** 2 <= (br + 8) ** 2:
                hit = i
                break
        if hit != self._hover:
            self._hover = hit
            self.setCursor(Qt.PointingHandCursor if hit >= 0 else Qt.ArrowCursor)
            self.update()

    def _clear_press(self):
        if self._press_rect is not None:
            self._press_rect = None
            self._mouse_down = False
            self.update()

    def mousePressEvent(self, ev):
        pos = ev.position()
        self._mouse_down = True
        self._mouse_pos = QPointF(pos)
        # 命中卡片时记录 press 矩形，150ms 后复位（模拟按下的按压反馈）
        if self._state == "page":
            for r in self._page_hits():
                if r.contains(pos):
                    self._press_rect = QRectF(r)
                    self._press_timer.start(150)
                    self.update()
                    break
        if self._about:
            self._about = False
            self.update()
            return
        if self._state in ("intro", "rejoin"):
            end = SPLIT_MS + ZOOM_MS + ICON_PLAY_MS
            # ① 点中心 → 立即开始长按叉（先响应操作，不等动画）
            dcx, dcy = pos.x() - self._cx, pos.y() - self._cy
            if dcx * dcx + dcy * dcy <= (self._S * 0.07) ** 2:
                self._state = "ring"
                self._intro_t = end
                self._close_hold = True
                self._close_hold_ms = 0.0
                self.update()
                return
            # ② 点球 → 立即进入该分区（先响应操作）
            for i, (x, y, br) in enumerate(self._balls_at(self._intro_t)):
                if (pos.x() - x) ** 2 + (pos.y() - y) ** 2 <= (br + 6) ** 2:
                    self._state = "ring"
                    self._intro_t = end
                    self.click_partition(i)
                    return
            # ③ 点空白 → 剩余图标动画快进到 0.3s 内结束
            if self._intro_t < end - 300:
                self._intro_t = end - 300
            self.update()
            return
        if self._state == "ring":
            if self._center_close and self._center_close.contains(pos):
                # 长按 1 秒才关闭，防误触
                self._close_hold = True
                self._close_hold_ms = 0.0
                return
            for i, (x, y, br) in enumerate(self._ring_balls()):
                if (pos.x() - x) ** 2 + (pos.y() - y) ** 2 <= (br + 6) ** 2:
                    self.click_partition(i)
                    return
        elif self._state == "page":
            if self._close_rect and self._close_rect.contains(pos):
                self.close_page()
                return
            if self._sel == 0:
                if self._home_detail is not None:
                    if self._home_back and self._home_back.contains(pos):
                        self._home_detail = None
                        self.update()
                elif self._home_content and self._home_content.contains(pos):
                    for kind, r in self._home_cards:
                        if r.contains(pos):
                            self._home_detail = kind
                            self._home_scroll = 0.0
                            self.update()
                            return
                    for k, r in self._home_opts:
                        if r.contains(pos):
                            if k == 0:
                                self._open_input("nick")
                            elif k == 1:
                                self._pick_avatar()
                            elif k == 2:
                                self._toggle_sac()
                            elif k == 3:
                                self._toggle_autostart()
                            elif k == 4:
                                self._toggle_background()
                            elif k == 5:
                                self._check_update()
                            elif k == 6:
                                self._repair_current_version()
                            elif k == 7:
                                self._about = True
                                self.update()
                            return
            elif self._sel == 1:
                if self._clean_confirm:
                    if self._clean_confirm_btns:
                        c, o = self._clean_confirm_btns
                        if c.contains(pos):
                            self._clean_confirm = False
                            self._clean_confirm_btns = None
                            self.update()
                        elif o.contains(pos):
                            self._clean_confirm = False
                            self._clean_confirm_btns = None
                            self._do_clean()
                    return
                if self._cln_content and self._cln_content.contains(pos):
                    if self._cln_rescan_btn and self._cln_rescan_btn.contains(pos):
                        self._force_clean_scan()
                        return
                    if self._cln_sel_all_btn and self._cln_sel_all_btn.contains(pos):
                        self._clean_select_all()
                        return
                    if self._cln_sel_safe_btn and self._cln_sel_safe_btn.contains(pos):
                        self._clean_select_safe()
                        return
                    for br in self._cln_btns:
                        if br.contains(pos):
                            self._clean_confirm = True
                            self.update()
                            return
                    for i, cbr in self._cln_checks:
                        if cbr.contains(pos):
                            it = self._cln[i]
                            if it.get("scanned") and not it.get("available"):
                                self._set_toast("该项在本机不可用或没有可清理内容")
                                return
                            it["on"] = not it["on"]
                            self._cln_sel_mode = None
                            self.update()
                            return
            elif self._sel == 2:
                for br in self._mem_btns:
                    if br.contains(pos):
                        self._do_mem_release()
                        return
            elif self._sel == 4:
                if self._dl_input_rect is not None and self._dl_input_rect.contains(pos):
                    self._open_input("url")
                    return
                if self._dl_dir_btn is not None and self._dl_dir_btn.contains(pos):
                    self._pick_dl_dir()
                    return
                if self._dl_clear and self._dl_clear.contains(pos):
                    self._dl_tasks = [t for t in self._dl_tasks
                                      if t.get("state") == "下载中"]
                    self._set_toast("已清空下载记录")
                    self.update()
                    return
                for br in self._dl_btns:
                    if br.contains(pos):
                        self._open_input("url")
                        return
                for i, cbr in self._dl_cancel_btns:
                    if cbr.contains(pos):
                        if 0 <= i < len(self._dl_tasks):
                            tk = self._dl_tasks[i]
                            if tk.get("state") == "下载中":
                                tk["_cancel"] = True      # 下载中 → 中止
                            else:
                                del self._dl_tasks[i]     # 已完成/失败/已取消 → 删记录
                        self.update()
                        return
            elif self._sel == 5:
                if self._share_start_btn and self._share_start_btn.contains(pos):
                    self._toggle_share()
                    return
                if self._share_q_btn and self._share_q_btn.contains(pos):
                    self._share_q_menu = not self._share_q_menu
                    self.update()
                    return
                for k, it in getattr(self, "_share_q_items", []):
                    if it.contains(pos):
                        self._share_quality = k
                        self._share_q_menu = False
                        if getattr(self, "_share_on", False):
                            # 共享中改清晰度：后台按新分辨率/码率重建引擎（不卡 UI）
                            self._share_on = False
                            self._stop_share_engine()
                            self._share_opening = True
                            self._share_prepared = None
                            self._share_finish_mode = "quality"
                            self._share_open_seq += 1
                            self._set_toast("正在切换清晰度…")
                            import threading
                            threading.Thread(target=self._prepare_share_async,
                                             args=(self._share_open_seq,),
                                             daemon=True).start()
                        self.update()
                        return
                if self._share_full and self._share_full.contains(pos):
                    self._toggle_fullscreen()
                    return
                for _ip, _shp, _tk, _nm, _vr in getattr(self, "_disk_member_btns", []):
                    if _vr.contains(pos):
                        self._disk_open_member(_ip, _shp, _tk, _nm)
                        return
                for _fi, _db in getattr(self, "_disk_member_dl", []):
                    if _db.contains(pos):
                        self._disk_download_member(_fi)
                        return
                if getattr(self, "_disk_add", None) and self._disk_add.contains(pos):
                    self._disk_add_files()
                    return
                for _di, _dr in getattr(self, "_disk_dl_btns", []):
                    if _dr.contains(pos):
                        self._disk_download(_di)
                        return
                if getattr(self, "_content_refresh", None) and self._content_refresh.contains(pos):
                    # 强制重扫：清掉旧列表与加载标志（旧后台线程的结果会被 generation 丢弃）
                    self._share_windows = []
                    self._win_loading = False
                    self._win_last_ts = 0.0
                    self._load_windows(True)
                    self._set_toast("已刷新窗口列表")
                    return
                for k, r in getattr(self, "_content_btns", []):
                    if r.contains(pos):
                        self._share_target = k
                        if k == 0:
                            self._share_hwnd = 0
                            nm = "整个桌面（Desktop）"
                        else:
                            _wi = k - 1
                            _w = (self._share_windows[_wi]
                                  if 0 <= _wi < len(self._share_windows) else {})
                            self._share_hwnd = (int(_w.get("hwnd") or 0)
                                                if isinstance(_w, dict) else 0)
                            nm = _w.get("title", "") if isinstance(_w, dict) else ""
                        self._set_toast("共享内容：%s" % (nm or ("窗口 %d" % k)))
                        self.update()
                        return
                # 成员行：点一下直连观看对方的屏幕（ss=0 表示对方没开共享）
                for _ip, _ssp, _tk, _nm, _vr in getattr(self, "_share_member_view", []):
                    if _vr.contains(pos):
                        if not _ssp:
                            self._set_toast("%s 未开启屏幕共享" % (_nm or "该成员"))
                        elif _ip == getattr(getattr(self, "_lan_disc", None), "my_ip", ""):
                            self._set_toast("这是你自己的屏幕")
                        else:
                            self._start_watch(_ip, int(_ssp), _tk)
                        return
                for key, r in getattr(self, "_drawer_btns", {}).items():
                    if r.contains(pos):
                        self._share_drawer = None if self._share_drawer == key else key
                        if self._share_drawer == "content":
                            # 打开内容菜单：立刻同步扫一次窗口（不等后台线程）
                            import time as _t3
                            self._win_gen += 1
                            self._win_last_ts = _t3.monotonic()
                            try:
                                import screenshare as _ss3
                                ws = _ss3.list_windows()
                                self._share_windows = [
                                    {"title": getattr(w, "title", "") or "",
                                     "hwnd": int(getattr(w, "hwnd", 0) or 0)}
                                    for w in ws]
                                self._win_err = ""
                            except Exception as exc:      # noqa: BLE001
                                self._win_err = str(exc)
                        self.update()
                        return
                if self._drawer_close and self._drawer_close.contains(pos):
                    self._share_drawer = None
                    self.update()
                    return
                if getattr(self, "_copy_port", None) and self._copy_port.contains(pos):
                    try:
                        from PySide6.QtWidgets import QApplication as _QA
                        txt = "%s:%s" % (self._lan_ip, self._share_port)
                        if self._share_token:
                            txt += "  观看码 " + self._share_token
                        _QA.clipboard().setText(txt)
                        self._set_toast("已复制房间地址与观看码")
                    except Exception:                  # noqa: BLE001
                        pass
                    return
                if self._watch_host and self._watch_host.contains(pos):
                    if self._watch_on:
                        self._watch_on = False
                        self._set_toast("已停止观看")
                        self.update()
                    else:
                        self._open_input("watch")
                    return
                if self._disk_add and self._disk_add.contains(pos):
                    self._disk_add_files()
                    return
                for idx, r in getattr(self, "_disk_dl_btns", []):
                    if r.contains(pos):
                        self._disk_download(idx)
                        return
                if self._chat_input and self._chat_input.contains(pos):
                    self._open_input("chat" if self._nickname else "nick")
                    return
                if self._chat_send and self._chat_send.contains(pos):
                    self._set_toast("聊天需先进入异地联机房间")
                    return
            elif self._sel == 6:
                if self._lan_join_btn and self._lan_join_btn.contains(pos):
                    if not self._nickname:
                        self._open_input("nick")
                    elif not self._room_code:
                        self._open_input("room")
                    elif len(self._lan_pwd_val.strip()) < 4:
                        self._open_input("roompwd")
                        self._set_toast("房间密码至少 4 个字符（所有人填同一个）")
                    else:
                        self._toggle_lan()
                    return
                if getattr(self, "_lan_gen", None) and self._lan_gen.contains(pos):
                    import random
                    import string
                    alpha = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
                    self._room_code = "%s-%s" % ("".join(random.choice(alpha) for _ in range(3)),
                                                 "".join(random.choice(alpha) for _ in range(3)))
                    self._set_toast("已生成房间码 %s" % self._room_code)
                    self.update()
                    return
                if self._lan_toggle and self._lan_toggle.contains(pos):
                    self._toggle_lan()
                    return
                for _ip, _ssp, _tk, _vr in getattr(self, "_lan_member_view", []):
                    if _vr.contains(pos):
                        self._start_watch(_ip, _ssp, _tk)
                        return
                for _ip, _r in getattr(self, "_lan_member_copy", []):
                    if _r.contains(pos):
                        try:
                            from PySide6.QtWidgets import QApplication as _QA
                            _t = _ip + (":%d" % self._lan_port_val if self._lan_port_val else "")
                            _QA.clipboard().setText(_t)
                            self._set_toast("已复制 %s" % _t)
                        except Exception:              # noqa: BLE001
                            pass
                        return
                if self._lan_room_input and self._lan_room_input.contains(pos):
                    self._open_input("room")
                    return
                if self._lan_join_btn and self._lan_join_btn.contains(pos):
                    if not self._nickname:
                        self._open_input("nick")
                    elif not self._room_code:
                        self._open_input("room")
                    elif len(self._lan_pwd_val.strip()) < 4:
                        self._open_input("roompwd")
                        self._set_toast("房间密码至少 4 个字符（所有人填同一个）")
                    elif not self._lan_on:
                        self._toggle_lan()
                    self.update()
                    return
                if self._lan_copy_btn and self._lan_copy_btn.contains(pos):
                    try:
                        from PySide6.QtWidgets import QApplication as _QA
                        # 异地联机用虚拟网 IP；纯局域网用本机局域网 IP
                        try:
                            from screenshare import primary_lan_ip
                            _lip = primary_lan_ip() or self._lan_ip
                        except Exception:              # noqa: BLE001
                            _lip = self._lan_ip
                        _host = self._lan_ip if getattr(self, "_lan_on", False) else _lip
                        txt = _host
                        if self._lan_port_val:
                            txt += ":%d" % self._lan_port_val
                        _QA.clipboard().setText(txt)
                        self._set_toast("已复制地址 %s" % txt)
                    except Exception:                  # noqa: BLE001
                        pass
                    return
                # 下拉菜单展开时：点选项选中，点别处收起
                if self._lan_menu in ("node", "port"):
                    for k, r in self._lan_menu_items:
                        if r.contains(pos):
                            if self._lan_menu == "node":
                                try:
                                    from etier import NODE_CHOICES
                                    keys = [kk for kk, _l, _a in NODE_CHOICES if kk != "auto"]
                                except Exception:      # noqa: BLE001
                                    keys = []
                                if k == 0:
                                    # 自动只能一个，且与具体互斥
                                    self._lan_nodes.clear()
                                elif k - 1 < len(keys):
                                    key = keys[k - 1]
                                    if key in self._lan_nodes:
                                        self._lan_nodes.discard(key)
                                    else:
                                        self._lan_nodes.add(key)   # 具体可多选；自动随之失效
                                self.update()
                                return
                            else:
                                ports = [pv for _n, pv in GAME_PORTS]
                                if k < len(ports):
                                    self._lan_port_val = ports[k]
                            self._lan_menu = None
                            self.update()
                            return
                    self._lan_menu = None
                    self.update()
                    return
                if self._lan_node_btn and self._lan_node_btn.contains(pos):
                    self._lan_menu = "node"
                    self.update()
                    return
                if self._lan_port_btn and self._lan_port_btn.contains(pos):
                    self._lan_menu = "port"
                    self.update()
                    return
                if self._lan_room_input and self._lan_room_input.contains(pos):
                    self._open_input("room")
                    return
                if self._lan_pwd and self._lan_pwd.contains(pos):
                    self._open_input("roompwd")
                    return
            elif self._sel == 7:
                for _ak, _ar in getattr(self, "_accel_target_btns", {}).items():
                    if _ar.contains(pos):
                        self._toggle_accel_target(_ak)
                        return
                if self._accel_toggle and self._accel_toggle.contains(pos):
                    self._toggle_accel()
                    return
                if (self._accel_retest_btn
                        and self._accel_retest_btn.contains(pos)):
                    self._retest_accel()
                    return
            elif self._sel == 3:
                if self._uninst_refresh and self._uninst_refresh.contains(pos):
                    self._refresh_apps()
                    return
                if self._uninst_search and self._uninst_search.contains(pos):
                    self._open_input("uninst")
                    return
                if self._confirm_idx is not None:
                    if self._confirm_btns:
                        c, o = self._confirm_btns
                        if c.contains(pos):
                            self._confirm_idx = None
                            self._confirm_btns = None
                            self.update()
                        elif o.contains(pos):
                            self._do_uninstall(self._confirm_idx)
                    return
                for _i, br in self._uninst_btns:
                    if br.contains(pos):
                        if (0 <= _i < len(self._apps)
                                and not self._apps[_i].get("removable", True)):
                            self._set_toast("系统稳定性关键组件，已锁定不可卸载")
                            self.update()
                            return
                        self._confirm_idx = _i
                        self.update()
                        return
        # 未命中任何控件 → 拖动无边框窗口
        self._drag = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y() * 0.5
        if self._state == "page":
            if self._sel == 0:
                # 详情页内容固定一屏：吞掉滚轮避免落到 super() 造成误触；
                # 列表页则复用 _home_scroll 滚动。
                if self._home_detail is None:
                    self._home_scroll = max(0.0, min(
                        self._home_scroll - dy, getattr(self, "_home_scroll_max", 0.0)))
                    self.update()
                return
            if self._sel == 1:
                self._cln_scroll = max(0.0, min(
                    self._cln_scroll - dy, getattr(self, "_cln_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 2:
                self._mem_scroll = max(0.0, min(
                    self._mem_scroll - dy, getattr(self, "_mem_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 4:
                self._dl_scroll = max(0.0, min(
                    self._dl_scroll - dy, getattr(self, "_dl_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 5:
                self._share_scroll = max(0.0, min(
                    self._share_scroll - dy, getattr(self, "_share_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 6:
                self._lan_scroll = max(0.0, min(
                    self._lan_scroll - dy, getattr(self, "_lan_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 7:
                self._accel_scroll = max(0.0, min(
                    self._accel_scroll - dy, getattr(self, "_accel_scroll_max", 0.0)))
                self.update()
                return
            if self._sel == 3:
                self._uninst_scroll = max(0.0, min(
                    self._uninst_scroll - dy, getattr(self, "_uninst_scroll_max", 0.0)))
                self.update()
                return
        super().wheelEvent(ev)

    def mouseReleaseEvent(self, ev):
        self._drag = None
        self._mouse_down = False
        self._close_hold = False
        self._close_hold_ms = 0.0

    def leaveEvent(self, ev):
        self._mouse_pos = None
        if self._close_hover:
            self._close_hover = False
            self.update()
        if self._hover != -1:
            self._hover = -1
            self.update()

    def _card_fb(self, r):
        """返回矩形当前的 hover/pressed 布尔值，供各绘制函数统一取用。"""
        mp = self._mouse_pos
        hov = bool(mp is not None and r.contains(mp))
        prs = bool(hov and self._mouse_down and self._press_rect is not None
                   and self._press_rect.intersects(r))
        return hov, prs


if __name__ == "__main__":
    import sys
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    w = MainRing()
    w.show()
    sys.exit(app.exec())
