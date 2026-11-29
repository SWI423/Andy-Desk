# -*- mode: python ; coding: utf-8 -*-
"""
Andy 打包配置（P3-4）
- onedir：启动快、便于替换单文件；数据/日志/能力目录一律放在 exe 外（USER_DATA_DIR）
- windowed：不弹黑色控制台；运行日志写 logs/andy.log
- 用法：python -m PyInstaller --noconfirm --clean packaging/andy.spec
"""

import os
import sys

from PyInstaller.utils.hooks import collect_submodules, collect_data_files

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

# conda 环境把 sqlite3/openssl 等运行时 DLL 放在 Library\bin，PyInstaller 不会自动收集。
# 少了 libssl/libcrypto 时，导入 openai/httpx 会卡在 Windows 的“缺少 DLL”对话框，表现为启动无响应。
binaries = []
_lib_bin = os.path.join(sys.base_prefix, "Library", "bin")
if os.path.isdir(_lib_bin):
    for _name in sorted(os.listdir(_lib_bin)):
        if _name.lower().endswith(".dll"):
            binaries.append((os.path.join(_lib_bin, _name), "."))

hiddenimports = []
for pkg in ("pyttsx3", "edge_tts", "vosk", "sounddevice", "pygame", "docx", "pypdf",
            "uiautomation", "comtypes"):
    try:
        hiddenimports += collect_submodules(pkg)
    except Exception:
        pass
hiddenimports += ["yaml", "dotenv"]

datas = []
# uiautomation 运行时按 __file__ 旁的 bin/ 目录加载 UIAutomationClient_VC140_*.dll，
# 只加 hiddenimports 会把 DLL 漏掉（打包后 desktop_click 不可用）。
try:
    datas += collect_data_files("uiautomation")
except Exception:
    pass
resources = os.path.join(ROOT, "resources")
if os.path.isdir(resources):
    datas.append((resources, "resources"))

# 应用图标：exe 资源用 .ico，窗口/任务栏用 resources/andy_icon.png（随 datas 一起进包）
_icon = os.path.join(resources, "andy_icon.ico")
app_icon = _icon if os.path.isfile(_icon) else None

a = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "scipy", "IPython",
              "pytest", "PyQt5", "PySide6", "notebook"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Andy",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=app_icon,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Andy",
)
