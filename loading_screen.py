# -*- coding: utf-8 -*-
"""启动加载界面 —— 新前端第一模块。

设计要点（按用户需求落地）
------------------------------------------------------------
1. 屏幕正中一个**透明圆形**区域，圆面积 ≈ 屏幕面积的 1/6，圆外完全透明。
2. 圆外一圈**天蓝色加载环**，弧长即加载进度（"Yuhub 进入市场"）。
3. 圆内播放"刀剑神域启动特效"素材，**裁成圆形**、正好被加载环夹住。
4. 素材（assets/splash.mp4，1920x1080 / 30fps / 5.307s）时间轴：
     前段 0.00~1.70s  纯绿幕（且逐渐变白）→ 开场改成**白色圆盘 alpha 0→100% 渐显**
     中段 1.70~4.81s  绿幕+放射光条 → **抠掉绿幕**，光条悬浮（透明底），入场原速
     后段 4.81~5.31s  纯绿幕       → 改成**收尾光球**：带缓动曲线、柔和聚成一个光球
   （开场渐显 + 入场 + 收尾光球 三段独立计时；总时长取 加载时长，过短则整体加速）
5. 天蓝色加载环**逆时针**增长（从顶部向逆时针方向）。

三段时长（natural = OPEN+ENTRY+OUTRO = 700+3110+1400 = 5210ms）：
   OPEN_MS  = 700   开场白圆渐显 0→100%
   ENTRY    = 素材 1.70→4.81，原速 3110ms
   OUTRO_MS = 1400  收尾光球（用户要求 1~2s）
   - 加载时长 T < natural：整体按 natural/T 加速（T=3s 时收尾仍有 ~0.8s）；
   - 加载时长 T ≥ natural：前两段原速，收尾光球聚成后**保持发光等待**加载完成。

素材是在绿幕上做的特效：光条密时绿幕被盖住，光条稀疏/收尾时绿幕露出，
所以中段要**逐帧抠绿**，只保留彩色光条。

TODO（集成阶段）：
- 解码 159 帧有 1~2s 开销，应挪到后台线程 / 改流式解码，避免开局卡顿；
- 抠绿阈值目前是经验值（双 KEY 距离 45~95），需按实际观感微调。
"""

import bisect
import math
import os

from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QElapsedTimer
from PySide6.QtGui import (
    QColor, QImage, QPainter, QPainterPath, QPen,
)
from PySide6.QtWidgets import QApplication, QWidget

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "assets", "splash.mp4")

SRC_DUR = 5.307        # 素材总时长（s）
ENTRY_SRC_0 = 2.00     # 中间素材起点（跳过绿幕与渐变）
ENTRY_SRC_1 = 4.60     # 中间素材终点（绿幕从 4.67s 起，提前收尾）
ENTRY_MS = int((ENTRY_SRC_1 - ENTRY_SRC_0) * 1000.0)   # 入场原速时长 ≈ 3110ms
OPEN_MS = 700          # 开场：白色圆盘 alpha 0→100% 渐显
OUTRO_MS = 1400        # 收尾：光球柔和聚拢（用户要求 1~2s）
DEC_W = 480            # 解码后内部方形尺寸（圆内渲染分辨率）

RING_COLOR = QColor(56, 189, 248)     # 天蓝 #38BDF8


FRAMES_DIR = os.path.join(HERE, "assets", "splash_frames")


def decode_frames(path=SRC, size=DEC_W):
    """读预解码的 JPEG 帧序列（assets/splash_frames/*.jpg）。

    直接使用 Qt 自带的 QImage 解码（有 qjpeg 插件）——不再依赖 numpy / PIL，
    省掉约 37MB 的打包体积。
    """
    files = []
    if os.path.isdir(FRAMES_DIR):
        files = sorted(os.path.join(FRAMES_DIR, f) for f in os.listdir(FRAMES_DIR)
                       if f.lower().endswith(".jpg"))
    frames = []
    for f in files:
        im = QImage(f)
        if im.isNull():
            continue
        if im.width() != size or im.height() != size:
            im = im.scaled(size, size, Qt.IgnoreAspectRatio,
                           Qt.SmoothTransformation)
        frames.append(im.convertToFormat(QImage.Format_RGB32))
    if not frames:
        blank = QImage(size, size, QImage.Format_RGB32)
        blank.fill(QColor(0, 0, 0))
        frames = [blank]
    times = [i / 30.0 for i in range(len(frames))]
    return frames, times


def ease_out_cubic(t):
    """缓出曲线：先快后慢，收尾停在目标上更柔和。"""
    t = min(1.0, max(0.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t):
    """缓入缓出：适合"聚拢"这种先起势、后定的动作。"""
    t = min(1.0, max(0.0, t))
    return 4.0 * t ** 3 if t < 0.5 else 1.0 - (-2.0 * t + 2.0) ** 3 / 2.0


class LoadingScreen(QWidget):
    """全屏居中的圆形启动加载界面。"""

    def __init__(self, total_ms=5000, screen_size=None, parent=None):
        super().__init__(parent)
        self.total_ms = max(300, int(total_ms))
        # 自然时长（不加速时）：开场渐显 + 入场原速 + 收尾光球
        self._natural_ms = OPEN_MS + ENTRY_MS + OUTRO_MS
        # 加载更短时整体加速（rate>1）；加载更长时 rate=1，多出的时间在收尾光球上停留
        self._rate = (self._natural_ms / self.total_ms
                      if self.total_ms < self._natural_ms else 1.0)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setWindowFlags(Qt.FramelessWindowHint
                            | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose, True)

        if screen_size:
            sw, sh = int(screen_size[0]), int(screen_size[1])
            cx, cy = sw / 2.0, sh / 2.0
        else:
            scr = QApplication.primaryScreen().availableGeometry()
            sw, sh = scr.width(), scr.height()
            cx, cy = scr.center().x(), scr.center().y()

        # 圆面积 ≈ 屏幕面积 / 6  →  半径（再缩到 70%，避免启动画面太大）
        d = 2.0 * math.sqrt((sw * sh) / (6.0 * math.pi)) * 0.70
        self._R = d / 2.0
        self._ring_w = max(6.0, d * 0.014)
        self._margin = self._ring_w * 1.9
        win = int(d + 2.0 * (self._ring_w + self._margin))
        self._win = win
        self._cx = win / 2.0
        self._cy = win / 2.0
        self.setFixedSize(win, win)
        if screen_size:
            self.move(int(sw / 2 - win / 2), int(sh / 2 - win / 2))
        else:
            self.move(int(cx - win / 2), int(cy - win / 2))

        # 预解码（TODO：移到后台线程）
        self._frames, self._times = decode_frames(SRC)
        self._n = len(self._frames)

        self._elapsed = 0.0
        self._external_drive = False      # set_elapsed 外部驱动时不走内部计时
        self._clock = QElapsedTimer()
        self._clock.start()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._timer.start(16)
        self._last = None

    # ---------- 时间轴 ----------
    def set_elapsed(self, ms):
        """供测试/外部驱动：设置已过去的时间（ms）。之后内部计时让位，避免突跳。"""
        self._elapsed = float(ms)
        self._external_drive = True
        self.update()

    def timeline(self):
        """返回 (phase, local, src_time)。

        phase : 'open'（白圆渐显）| 'entry'（光条入场）| 'outro'（光球聚拢）| 'hold'（光球停留）
        local : 该阶段的 0..1 进度
        src   : 仅 'entry' 阶段有效，为对应素材时间；其余 None
        """
        r = self._rate
        open_real = OPEN_MS / r
        entry_real = ENTRY_MS / r
        outro_real = OUTRO_MS / r
        e = self._elapsed
        if e < open_real:
            return "open", e / open_real, None
        e -= open_real
        if e < entry_real:
            local = e / entry_real
            src = ENTRY_SRC_0 + local * (ENTRY_SRC_1 - ENTRY_SRC_0)
            return "entry", local, src
        e -= entry_real
        if e < outro_real:
            return "outro", e / outro_real, None
        return "hold", 1.0, None

    def _frame_index(self, st):
        i = bisect.bisect_right(self._times, st) - 1
        return min(self._n - 1, max(0, i))

    def _tick(self):
        if not self._external_drive:
            # 用真实经过时间而非固定 +16：掉帧/解码阻塞后动画不会与时钟脱节
            self._elapsed = float(self._clock.elapsed())
        self.update()
        if self._elapsed >= self.total_ms:
            self._timer.stop()

    # ---------- 绘制 ----------
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

        cx, cy, R = self._cx, self._cy, self._R
        phase, local, src = self.timeline()

        circle = QPainterPath()
        circle.addEllipse(QPointF(cx, cy), R, R)

        p.save()
        p.setClipPath(circle)
        if phase == "open":
            # 开场：白色圆盘 alpha 0→100% 渐显
            a = ease_out_cubic(local)
            p.fillPath(circle, QColor(255, 255, 255, int(255 * a)))
        elif phase == "entry":
            # 入场：预解码光条帧（原样），原速
            idx = self._frame_index(src)
            img = self._frames[idx]
            p.drawImage(QRectF(cx - R, cy - R, 2 * R, 2 * R), img)
        else:
            # 收尾：带缓动曲线，柔和聚成一个**纯白**光球；聚成后保持（hold）
            k = ease_out_cubic(local) if phase == "outro" else 1.0
            rr = R * (0.72 - (0.72 - 0.16) * k)      # 半径由大到小收束（柔和感来自缓动）
            if phase == "hold":
                # hold 期加极缓呼吸（2.6s 周期，±3%）+ 外圈微光环：
                # 让"还在加载"一眼可见，不再是一个静止白点像卡死。
                breath = 1.0 + 0.03 * math.sin(self._elapsed / 1000.0 * (2 * math.pi / 2.6))
                rr *= breath
                halo = QColor(56, 189, 248, 26)
                p.setPen(Qt.NoPen)
                p.setBrush(halo)
                p.drawEllipse(QPointF(cx, cy), rr * 1.22, rr * 1.22)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255))        # 纯白实心，不要灰色渐变边缘
            p.drawEllipse(QPointF(cx, cy), rr, rr)
        p.restore()

        self._paint_ring(p)
        p.end()

    def _paint_ring(self, p):
        cx, cy = self._cx, self._cy
        rr = self._R + self._ring_w * 0.5 + self._margin * 0.35
        rect = QRectF(cx - rr, cy - rr, 2 * rr, 2 * rr)
        wr = self._ring_w

        # 底环（淡）
        pen = QPen(QColor(120, 170, 215, 46), wr)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, -360 * 16)

        # 进度弧（天蓝，**逆时针**：正 span 从顶部向逆时针方向增长）
        raw = min(1.0, self._elapsed / self.total_ms)
        # 末段缓出：接近 100% 时减速收尾，避免生硬撞线
        prog = ease_out_cubic(raw) if raw > 0.8 else raw
        if prog > 0.002:
            pen2 = QPen(RING_COLOR, wr)
            pen2.setCapStyle(Qt.RoundCap)
            p.setPen(pen2)
            p.drawArc(rect, 90 * 16, int(360 * 16 * prog))
        p.setPen(Qt.NoPen)


if __name__ == "__main__":
    import sys
    app = QApplication(sys.argv)
    w = LoadingScreen(total_ms=5000)
    w.show()
    sys.exit(app.exec())
