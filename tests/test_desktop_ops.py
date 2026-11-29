"""桌面有限操作 P2-4：应用白名单、窗口读取、截图、控件点击的降级"""

import os
import sys

import pytest

from core import desktop_ops

WINDOWS = os.name == "nt"


def test_allowlist_is_fixed_and_small():
    names = [a["name"] for a in desktop_ops.app_names()]
    assert set(names) == {"notepad", "calculator", "explorer", "paint", "cmd",
                          "edge", "chrome", "vscode", "taskmgr"}
    assert len(names) == 9


def test_reject_arbitrary_command():
    for bad in ("powershell -c calc", "C:/Windows/System32/cmd.exe", "", "rm -rf /"):
        res = desktop_ops.open_app(bad)
        assert res["ok"] is False
        assert "白名单" in res["error"]


def test_open_app_uses_fixed_executable(monkeypatch):
    """只验启动参数由白名单决定，不真的拉起窗口"""
    calls = {}

    class FakeProc:
        pid = 4321

    def fake_popen(args, **kwargs):
        calls["args"] = args
        calls["kwargs"] = kwargs
        return FakeProc()

    monkeypatch.setattr(desktop_ops.shutil, "which", lambda exe: r"C:\fake\notepad.exe")
    monkeypatch.setattr(desktop_ops.subprocess, "Popen", fake_popen)
    res = desktop_ops.open_app("notepad")
    assert res["ok"] is True and res["pid"] == 4321
    assert calls["args"] == [r"C:\fake\notepad.exe"]
    assert "shell" not in calls["kwargs"]


def test_open_app_missing_binary(monkeypatch):
    monkeypatch.setattr(desktop_ops.shutil, "which", lambda exe: None)
    monkeypatch.setattr(desktop_ops.os.path, "isfile", lambda p: False)
    res = desktop_ops.open_app("vscode")
    assert res["ok"] is False and "没找到" in res["error"]


@pytest.mark.skipif(not WINDOWS, reason="窗口枚举仅 Windows")
def test_list_windows_returns_titles():
    res = desktop_ops.list_windows(limit=10)
    assert res["ok"] is True
    assert isinstance(res["windows"], list)
    assert res["count"] == len(res["windows"])


@pytest.mark.skipif(not WINDOWS, reason="窗口枚仅 Windows")
def test_focus_window_missing_title():
    res = desktop_ops.focus_window("绝对不存在的窗口标题_Andy_测试")
    assert res["ok"] is False and "没找到" in res["error"]


@pytest.mark.skipif(not WINDOWS, reason="截图依赖 Windows 桌面")
def test_screenshot_writes_png(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop_ops, "LOG_DIR", str(tmp_path))
    res = desktop_ops.screenshot()
    assert res["ok"] is True, res.get("error")
    assert os.path.isfile(res["path"]) and res["bytes"] > 0
    assert res["path"].endswith(".png")


def test_click_control_requires_names():
    assert desktop_ops.click_control("", "确定")["ok"] is False
    assert desktop_ops.click_control("记事本", "")["ok"] is False


def test_click_control_without_uiautomation(monkeypatch):
    monkeypatch.setitem(sys.modules, "uiautomation", None)
    res = desktop_ops.click_control("记事本", "文件")
    assert res["ok"] is False
    assert "uiautomation" in res["error"]
