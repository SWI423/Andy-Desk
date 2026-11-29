"""
桌面有限操作 desktop_ops.py（P2-4）
只做四件低风险事：
  1) 打开白名单里的应用（固定命令，不接受任意 shell）
  2) 读当前窗口标题列表
  3) 全屏截图
  4) 在“已知窗口 + 已知控件名”前提下点一下（需要 uiautomation，未安装就明确说不支持）

不提供任意命令执行、不模拟键盘输入、不点坐标。高风险任务应进容器/VM，不走这里。
"""

import ctypes
import os
import shutil
import subprocess
import time
from ctypes import wintypes
from datetime import datetime

from config import LOG_DIR

# 白名单：名字 -> (可执行文件, 启动参数)。扩展只能改这里，模型不能传任意路径
APP_ALLOWLIST = {
    "notepad": ("notepad.exe", []),
    "calculator": ("calc.exe", []),
    "explorer": ("explorer.exe", []),
    "paint": ("mspaint.exe", []),
    "cmd": ("cmd.exe", []),
    "edge": ("msedge.exe", []),
    "chrome": ("chrome.exe", []),
    "vscode": ("code.cmd", []),
    "taskmgr": ("taskmgr.exe", []),
}
APP_HINTS = {
    "notepad": "记事本",
    "calculator": "计算器",
    "explorer": "文件资源管理器",
    "paint": "画图",
    "cmd": "命令提示符",
    "edge": "Edge 浏览器",
    "chrome": "Chrome 浏览器",
    "vscode": "VS Code",
    "taskmgr": "任务管理器",
}

_user32 = ctypes.windll.user32 if os.name == "nt" else None
_EnumWindowsProc = (ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                    if os.name == "nt" else None)


def app_names() -> list:
    return [{"name": k, "label": v} for k, v in APP_HINTS.items()]


def open_app(name: str) -> dict:
    """按白名单启动应用；返回 pid，不等待窗口"""
    key = (name or "").strip().lower()
    if key not in APP_ALLOWLIST:
        return {"ok": False,
                "error": f"「{name}」不在可打开的应用白名单里，可选：{', '.join(APP_ALLOWLIST)}"}
    exe, args = APP_ALLOWLIST[key]
    path = shutil.which(exe)
    if not path and os.name == "nt":
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            for rel in (rf"Microsoft\Edge\Application\{exe}",
                        rf"Google\Chrome\Application\{exe}",
                        rf"Microsoft VS Code\bin\{exe}"):
                cand = os.path.join(base, rel)
                if os.path.isfile(cand):
                    path = cand
                    break
            if path:
                break
    if not path:
        return {"ok": False, "error": f"没找到 {exe}，可能没有安装"}
    try:
        proc = subprocess.Popen([path] + list(args),
                                creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    except OSError as e:
        return {"ok": False, "error": f"启动失败：{e}"}
    return {"ok": True, "app": key, "label": APP_HINTS.get(key, key), "pid": proc.pid}


def _window_title(hwnd) -> str:
    length = _user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value.strip()


def list_windows(keyword: str = "", limit: int = 40) -> dict:
    """列出可见窗口标题（只读，不激活窗口）"""
    if not _user32:
        return {"ok": False, "error": "当前系统不是 Windows，桌面操作不可用"}
    found = []

    def _cb(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        title = _window_title(hwnd)
        if not title:
            return True
        if keyword and keyword.lower() not in title.lower():
            return True
        pid = wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append({"title": title[:120], "pid": int(pid.value)})
        return len(found) < limit

    _user32.EnumWindows(_EnumWindowsProc(_cb), 0)
    return {"ok": True, "count": len(found), "windows": found}


def screenshot(path: str = None) -> dict:
    """全屏截图，默认存 logs/desktop_<时间>.png"""
    try:
        from PIL import ImageGrab
    except Exception as e:
        return {"ok": False, "error": f"缺少 Pillow，无法截图：{e}"}
    os.makedirs(LOG_DIR, exist_ok=True)
    target = path or os.path.join(
        LOG_DIR, f"desktop_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
    try:
        img = ImageGrab.grab(all_screens=True)
        img.save(target)
    except Exception as e:
        return {"ok": False, "error": f"截图失败：{e}"}
    return {"ok": True, "path": target, "bytes": os.path.getsize(target)}


def _find_hwnd(title: str):
    target = (title or "").strip().lower()
    if not target:
        return None
    hits = []

    def _cb(hwnd, _lparam):
        if _user32.IsWindowVisible(hwnd):
            text = _window_title(hwnd)
            if text and target in text.lower():
                hits.append(hwnd)
                return False
        return True

    _user32.EnumWindows(_EnumWindowsProc(_cb), 0)
    return hits[0] if hits else None


def focus_window(title: str) -> dict:
    """把标题匹配的窗口提到前台（不点击、不输入）"""
    if not _user32:
        return {"ok": False, "error": "当前系统不是 Windows"}
    hwnd = _find_hwnd(title)
    if not hwnd:
        return {"ok": False, "error": f"没找到标题包含「{title}」的窗口"}
    _user32.ShowWindow(hwnd, 9)          # SW_RESTORE
    time.sleep(0.2)
    ok = bool(_user32.SetForegroundWindow(hwnd))
    return {"ok": ok, "title": _window_title(hwnd),
            "error": "" if ok else "系统拒绝了置顶（可能被前台锁定）"}


def uiautomation_available() -> bool:
    """探针：能否真正加载 UIAutomation DLL 并取到桌面根控件（打包后最易漏 DLL）。"""
    try:
        import uiautomation as auto
        auto.GetRootControl()
        return True
    except Exception:
        return False


def click_control(window_title: str, control_name: str) -> dict:
    """
    只点“已知窗口里的已知控件名”。依赖 uiautomation；未安装时明确返回不支持，
    不用坐标模拟点击来兜底（那等于开放任意点击）。
    """
    if not (window_title or "").strip() or not (control_name or "").strip():
        return {"ok": False, "error": "需要窗口标题和控件名"}
    try:
        import uiautomation as auto
    except Exception:
        return {"ok": False,
                "error": ("没有安装 uiautomation，已知控件点击不可用；"
                          "需要时执行 pip install uiautomation 后重启")}
    try:
        win = auto.WindowControl(searchDepth=1, SubName=window_title)
        if not win.Exists(2):
            return {"ok": False, "error": f"没找到窗口「{window_title}」"}
        ctrl = win.Control(searchDepth=6, SubName=control_name)
        if not ctrl.Exists(2):
            return {"ok": False, "error": f"窗口里没找到控件「{control_name}」"}
        ctrl.Click(simulateMove=False)
        return {"ok": True, "window": window_title, "control": control_name}
    except Exception as e:
        return {"ok": False, "error": f"点击失败：{e}"}


def health_check() -> bool:
    return bool(APP_ALLOWLIST)
