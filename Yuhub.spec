# -*- mode: python ; coding: utf-8 -*-
"""Yuhub 1.2.0 打包配置（全新前端：加载界面 → 环形导航 → 8 分区页面）。"""
import os

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    # 素材：assets/icons_video/*.webp（8 分区动态图标帧）
    #      + assets/splash_frames/*.jpg（启动动画帧）
    #      + 加速内核 / easytier + 窗口图标 resources/app.ico
    datas=[('assets', 'assets'),
           ('resources/app.ico', 'resources'),
           ('resources/ffmpeg', 'resources/ffmpeg'),
           ('accel-framework/out/YuhubAccel.exe', 'accel'),
           ('resources/easytier', 'easytier')],
    # 动态 import（try: from xxx import …）PyInstaller 静态分析收不到，必须显式列
    hiddenimports=[
        'live_monitor', 'memopt', 'cleaner', 'uninstaller',
        'hardware', 'gpu_sensors', 'sysinfo', 'etier', 'downloader',
        'updater', 'update_ui', 'update_selftest', 'single_events',
        'codec_selftest', 'ffmpeg_pack', 'h264codec',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets',
        'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets',
        'PySide6.QtWebChannel', 'PySide6.QtWebSockets',
        'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
        'PySide6.QtCharts', 'PySide6.QtDataVisualization',
        'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput',
        'PySide6.QtBluetooth', 'PySide6.QtNfc', 'PySide6.QtPositioning',
        'PySide6.QtSql', 'PySide6.QtDesigner',
        'PySide6.QtHelp', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
        'PySide6.QtSvg', 'PySide6.QtNetwork',
        'tkinter', 'av', 'yaml', 'numpy', 'PIL', 'charset_normalizer',
    ],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

# 剔除 Qt 钩子"整包收集"拖进来、本程序用不到的 DLL（opengl32sw 软件渲染
# 20MB、Quick/Qml、Pdf、虚拟键盘等），以及 av/pygments 等无关大件。
_DROP = {
    "opengl32sw.dll", "Qt6Qml.dll", "Qt6QmlModels.dll", "Qt6Quick.dll",
    "Qt6OpenGL.dll", "Qt6Pdf.dll", "Qt6VirtualKeyboard.dll",
    "qpdf.dll", "qtvirtualkeyboardplugin.dll", "qdirect2d.dll",
    "qtuiotouchplugin.dll", "Qt6QmlMeta.dll", "Qt6QmlWorkerScript.dll",
    # 本程序不用的 Qt 模块/插件（代码里只用了 Core/Gui/Widgets）
    "Qt6Network.dll", "QtNetwork.pyd", "Qt6Svg.dll",
    "qsvgicon.dll", "qsvg.dll", "qtiff.dll", "qgif.dll",
    "qicns.dll", "qtga.dll", "qwbmp.dll", "qoffscreen.dll", "qminimal.dll",
    # 空的翻译文件统一按后缀剔除（见 _drop）
}


def _drop(entries):
    kept = []
    for e in entries:
        path = e[0].replace('/', '\\')
        base = os.path.basename(path)
        if base in _DROP:
            continue
        # Qt 自带 92 个语言翻译包（5.7MB），程序没加载 QTranslator，全部剔除
        if base.lower().endswith('.qm'):
            continue
        # TLS 后端 / 网络信息插件只服务 QtNetwork，已排除 QtNetwork
        if '\\plugins\\tls\\' in path or '\\plugins\\networkinformation\\' in path \
                or '\\plugins\\iconengines\\' in path:
            continue
        kept.append(e)
    return kept


a.binaries = _drop(a.binaries)
a.datas = _drop(a.datas)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Yuhub',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    uac_admin=True,
    icon='resources/app.ico',
)
