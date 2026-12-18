# -*- coding: utf-8 -*-
"""自动更新界面（1.2.0 新版前端）：检查线程 + 发现新版弹窗 + 下载进度弹窗。

对齐 1.1.9 旧版行为：
  * 启动 / 每 30 分钟静默检查，只在发现新版本时弹窗；失败不打扰。
  * 手动「检查更新」未发现新版提示已是最新，发现新版必弹窗。
  * 「立即更新」才下载，下载完成后交给 updater 的两步改名替换器重启更新。
样式使用新版前端的浅色卡片风格（不依赖旧 ui.theme）。
"""

import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QProgressBar,
    QPushButton, QScrollArea, QWidget,
)


_QSS = """
QDialog { background: transparent; }
QFrame#DialogFrame {
    background: #FFFFFF;
    border: 1px solid #E2E4EC;
    border-radius: 18px;
}
QLabel { font-family: "Microsoft YaHei"; color: #2A2D35; }
QLabel#DialogTitle { font-size: 16px; font-weight: 600; color: #181A20; }
QLabel#CardTitle { font-size: 14px; font-weight: 600; color: #181A20; }
QLabel#CardDesc { font-size: 12px; color: #5C5E6E; }
QLabel#GroupTitle { font-size: 12px; font-weight: 600; color: #3D424D; }
QFrame#Card { background: #F3F4F8; border: 1px solid #E6E8F0; border-radius: 12px; }
QPushButton#TitleButton {
    background: transparent; border: none; border-radius: 6px;
    color: #6B7080; font-size: 15px;
}
QPushButton#TitleButton:hover { background: #FCE9E9; color: #B42318; }
QPushButton#PrimaryButton {
    background: #0B6FA4; color: #FFFFFF; border: none;
    border-radius: 8px; padding: 7px 18px; font-size: 12px; font-weight: 600;
}
QPushButton#PrimaryButton:hover { background: #095A85; }
QPushButton#PrimaryButton:disabled { background: #D7DBE3; color: #5F6673; }
QPushButton#GhostButton {
    background: #FFFFFF; color: #4A4F5C; border: 1px solid #D9DCE5;
    border-radius: 8px; padding: 7px 14px; font-size: 12px;
}
QPushButton#GhostButton:hover { background: #F3F4F8; }
QPushButton#GhostButton:disabled { color: #5F6673; }
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QProgressBar {
    background: #E8EBF2; border: none; border-radius: 4px;
}
QProgressBar::chunk { background: #0B6FA4; border-radius: 4px; }
"""


# ================================================================ 后台检查

class UpdateChecker(QObject, threading.Thread):
    """后台检查更新线程；结果经 Qt 信号回到主线程。"""

    found = Signal(object)      # 有新版：ReleaseInfo
    failed = Signal(str)        # 出错（静默检查时调用方忽略）
    finished_ = Signal()        # 无论成败都会发

    def __init__(self, current_version, owner=None, repo=None, timeout=8):
        # QObject 必须在 MRO 前面，否则 Signal 不被元对象接管
        QObject.__init__(self)
        threading.Thread.__init__(self, name="YuhubUpdateCheck", daemon=True)
        self._current = current_version
        self._owner = owner
        self._repo = repo
        self._timeout = timeout
        self.result = None
        self.error = ""

    def run(self):
        try:
            import updater
            kw = {"timeout": self._timeout}
            if self._owner:
                kw["owner"] = self._owner
            if self._repo:
                kw["repo"] = self._repo
            info, err = updater.check_for_update(self._current, **kw)
            if err:
                self.error = err
                try:
                    updater.log_event("检查更新失败：%s" % err)
                except Exception:
                    pass
                self.failed.emit(err)
            elif info is not None:
                self.result = info
                try:
                    updater.log_event(
                        "检测到新版本：%s（当前 %s，asset=%s，size=%s，sha256=%s）"
                        % (getattr(info, "tag", ""), self._current,
                           getattr(info, "asset_name", ""),
                           getattr(info, "asset_size", 0),
                           (getattr(info, "sha256", "") or "")[:16]))
                except Exception:
                    pass
                self.found.emit(info)
            else:
                try:
                    updater.log_event("检查更新完成：已是最新版本 %s" % self._current)
                except Exception:
                    pass
        except Exception as e:                       # noqa: BLE001
            self.error = str(e)
            try:
                import updater
                updater.log_event("检查更新异常：%r" % (e,))
            except Exception:
                pass
            self.failed.emit(str(e))
        finally:
            self.finished_.emit()


# ================================================================ 弹窗基类

class _BaseDialog(QDialog):
    """无边框卡片弹窗（与新版前端浅色卡片风格一致）。"""

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setModal(True)
        self.setWindowTitle(title)
        self._drag = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 14, 14, 14)
        self.frame = QFrame()
        self.frame.setObjectName("DialogFrame")
        outer.addWidget(self.frame)
        # 模态弹窗垫柔和投影，建立比页面更高一级的高度感
        try:
            from PySide6.QtWidgets import QGraphicsDropShadowEffect
            eff = QGraphicsDropShadowEffect(self.frame)
            eff.setBlurRadius(28)
            eff.setOffset(0, 10)
            eff.setColor(QColor(12, 20, 38, 55))
            self.frame.setGraphicsEffect(eff)
        except Exception:                              # noqa: BLE001
            pass

        self.root = QVBoxLayout(self.frame)
        self.root.setContentsMargins(20, 14, 20, 18)
        self.root.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(8)
        t = QLabel(title)
        t.setObjectName("DialogTitle")
        head.addWidget(t)
        head.addStretch(1)
        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("TitleButton")
        self.btn_close.setFixedSize(32, 28)
        self.btn_close.setCursor(Qt.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)
        head.addWidget(self.btn_close)
        self.root.addLayout(head)
        self.setStyleSheet(_QSS)
        self.setFont(self.font())

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.position().y() < 56:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag = None

    def center_on_parent(self):
        parent = self.parentWidget()
        if parent is not None:
            g = parent.frameGeometry()
            self.adjustSize()
            self.move(g.x() + (g.width() - self.width()) // 2,
                      g.y() + (g.height() - self.height()) // 2)


def _notes_view(text, max_height=190):
    """把 Release notes 渲染成可滚动纯文本区域。"""
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setMaximumHeight(max_height)
    area.setFrameShape(QFrame.NoFrame)

    holder = QWidget()
    v = QVBoxLayout(holder)
    v.setContentsMargins(0, 0, 8, 0)
    v.setSpacing(3)

    lines = (text or "（本次更新没有提供说明）").splitlines() or ["（无说明）"]
    for ln in lines:
        s = ln.rstrip()
        lbl = QLabel(s if s.strip() else " ")
        lbl.setWordWrap(True)
        if s.lstrip().startswith("#"):
            lbl.setStyleSheet('font-family:"Microsoft YaHei"; font-size:13px; font-weight:600; color:#1F2329;')
        elif s.lstrip().startswith(("-", "*", "+")):
            lbl.setStyleSheet('font-family:"Microsoft YaHei"; font-size:12px; color:#3D424D;')
        elif s.lstrip().startswith("```"):
            continue
        else:
            lbl.setStyleSheet('font-family:"Microsoft YaHei"; font-size:12px; color:#3D424D;')
        v.addWidget(lbl)

    v.addStretch(1)
    area.setWidget(holder)
    return area


# ================================================================ 发现新版

class UpdateAvailableDialog(_BaseDialog):
    """发现新版本时弹出：版本对比 + 更新说明 + 立即更新/稍后提醒。"""

    def __init__(self, info, current_version, parent=None):
        super().__init__("发现新版本", parent)
        self.info = info
        self.action = "later"
        self.setMinimumWidth(460)

        ver = QFrame()
        ver.setObjectName("Card")
        vv = QVBoxLayout(ver)
        vv.setContentsMargins(16, 12, 16, 12)
        vv.setSpacing(4)
        new_lbl = QLabel("新版本  %s" % (info.tag or ""))
        new_lbl.setObjectName("CardTitle")
        vv.addWidget(new_lbl)
        cur_lbl = QLabel("当前版本  %s" % current_version)
        cur_lbl.setObjectName("CardDesc")
        vv.addWidget(cur_lbl)
        self.root.addWidget(ver)

        note_lbl = QLabel("更新内容")
        note_lbl.setObjectName("GroupTitle")
        self.root.addWidget(note_lbl)
        self.root.addWidget(_notes_view(info.notes, max_height=170))

        if info.asset_size:
            size_lbl = QLabel("更新包大小  %.1f MB" % (info.asset_size / 1048576.0))
            size_lbl.setObjectName("CardDesc")
            self.root.addWidget(size_lbl)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        later = QPushButton("稍后提醒")
        later.setObjectName("GhostButton")
        later.setCursor(Qt.PointingHandCursor)
        later.clicked.connect(self._on_later)
        row.addWidget(later)
        now = QPushButton("立即更新")
        now.setObjectName("PrimaryButton")
        now.setCursor(Qt.PointingHandCursor)
        now.clicked.connect(self._on_update)
        row.addWidget(now)
        self.root.addLayout(row)

        QTimer.singleShot(0, self.center_on_parent)

    def _on_later(self):
        self.action = "later"
        self.accept()

    def _on_update(self):
        self.action = "update"
        self.accept()


# ================================================================ 平刷同版本

class RefreshCurrentDialog(_BaseDialog):
    """首页「平刷当前版本」确认框：下载 GitHub 上同版本 exe 覆盖本机文件。"""

    def __init__(self, info, current_version, parent=None):
        super().__init__("平刷当前版本", parent)
        self.info = info
        self.action = "cancel"
        self.setMinimumWidth(440)

        ver = QFrame()
        ver.setObjectName("Card")
        vv = QVBoxLayout(ver)
        vv.setContentsMargins(16, 12, 16, 12)
        vv.setSpacing(4)
        new_lbl = QLabel("安装包版本  %s（与本机一致）" % (info.tag or ""))
        new_lbl.setObjectName("CardTitle")
        vv.addWidget(new_lbl)
        cur_lbl = QLabel("当前版本  %s" % current_version)
        cur_lbl.setObjectName("CardDesc")
        vv.addWidget(cur_lbl)
        self.root.addWidget(ver)

        note = QLabel(
            "将从 GitHub 重新下载该版本的 Yuhub.exe，覆盖本机安装并重启。\n"
            "适用于修复文件损坏、组件缺失或更新后异常；不会升级到其它版本。")
        note.setObjectName("CardDesc")
        note.setWordWrap(True)
        self.root.addWidget(note)

        if info.asset_size:
            size_lbl = QLabel("安装包大小  %.1f MB" % (info.asset_size / 1048576.0))
            size_lbl.setObjectName("CardDesc")
            self.root.addWidget(size_lbl)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        later = QPushButton("取消")
        later.setObjectName("GhostButton")
        later.setCursor(Qt.PointingHandCursor)
        later.clicked.connect(self._on_cancel)
        row.addWidget(later)
        now = QPushButton("立即平刷")
        now.setObjectName("PrimaryButton")
        now.setCursor(Qt.PointingHandCursor)
        now.clicked.connect(self._on_refresh)
        row.addWidget(now)
        self.root.addLayout(row)

        QTimer.singleShot(0, self.center_on_parent)

    def _on_cancel(self):
        self.action = "cancel"
        self.accept()

    def _on_refresh(self):
        self.action = "refresh"
        self.accept()


# ================================================================ 下载进度

class UpdateProgressDialog(_BaseDialog):
    """下载更新包：进度条 + 速度 + 剩余时间。"""

    cancelled = Signal()

    def __init__(self, info, parent=None):
        super().__init__("正在下载更新", parent)
        self.setMinimumWidth(440)
        self._final = False

        self.status = QLabel("准备下载…")
        self.status.setObjectName("CardDesc")
        self.status.setWordWrap(True)
        self.root.addWidget(self.status)

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.bar.setRange(0, 1000)
        self.bar.setValue(0)
        self.root.addWidget(self.bar)

        self.detail = QLabel(" ")
        self.detail.setObjectName("CardDesc")
        self.root.addWidget(self.detail)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.setObjectName("GhostButton")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self._on_cancel)
        row.addWidget(self.btn_cancel)
        self.root.addLayout(row)

        self.btn_close.hide()
        self.setWindowTitle("正在下载更新")
        QTimer.singleShot(0, self.center_on_parent)

    def _on_cancel(self):
        self.cancelled.emit()
        self.status.setText("正在取消…")
        self.btn_cancel.setEnabled(False)

    def set_probing(self, text):
        try:
            self.status.setText(text or "正在连接更新源…")
            self.bar.setRange(0, 0)
            self.detail.setText(" ")
        except RuntimeError:
            pass

    def set_progress(self, snap):
        try:
            total = snap.get("total") or 0
            got = snap.get("downloaded") or 0
            if self.bar.maximum() == 0:
                self.bar.setRange(0, 1000)
            self.bar.setValue(int(got * 1000 / total) if total else 0)
            speed = snap.get("speed") or 0
            left = snap.get("eta")
            import downloader
            parts = []
            if total:
                parts.append("%.1f%%" % (got * 100.0 / total))
            parts.append("%s / %s" % (
                downloader.human_bytes(got),
                downloader.human_bytes(total) if total else "未知"))
            if speed:
                parts.append(downloader.human_speed(speed))
            if left:
                parts.append("剩余 " + downloader.human_time(left))
            self.detail.setText("　·　".join(parts))
        except Exception:
            pass

    def set_status(self, text, final=False):
        self.status.setText(text)
        if final:
            self._final = True

    def finish_ok(self, message):
        self._final = True
        self.status.setText(message)
        self.bar.setValue(1000)
        self.detail.setText(" ")
        self.btn_cancel.setText("关闭")
        try:
            self.btn_cancel.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.btn_cancel.clicked.connect(self.accept)
        self.btn_cancel.setEnabled(True)

    def finish_fail(self, message):
        self._final = True
        self.status.setText(message)
        self.detail.setText(" ")
        self.btn_cancel.setText("关闭")
        try:
            self.btn_cancel.clicked.disconnect()
        except (RuntimeError, TypeError):
            pass
        self.btn_cancel.clicked.connect(self.accept)
        self.btn_cancel.setEnabled(True)

    def reject(self):
        if not self._final:
            self._on_cancel()
            return
        super().reject()
