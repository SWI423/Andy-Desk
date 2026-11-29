"""权限分级 P2-1：默认策略、确认通道、拒绝路径、审计决策口径"""

import pytest


@pytest.fixture
def ask_mode(monkeypatch):
    """切回默认 ask 模式，并清掉 auto/confirm，模拟真实首启状态"""
    from core import permissions
    monkeypatch.setattr(permissions, "APPROVAL_MODE", "ask")
    permissions.clear_auto()
    permissions.clear_confirm()
    yield permissions
    permissions.clear_confirm()


def test_default_policy_levels(ask_mode):
    assert ask_mode.policy() == {
        "read": "allow", "write_local": "confirm",
        "execute": "confirm", "network": "confirm", "account": "deny",
    }


def test_read_is_allowed_without_confirm(ask_mode):
    r = ask_mode.request("task_list", "read", {})
    assert r["allowed"] is True
    assert r["decision"] == "allow"


def test_tool_level_override_denies_read(ask_mode, monkeypatch):
    monkeypatch.setitem(ask_mode.TOOL_PERMISSIONS, "web_fetch", "deny")
    r = ask_mode.request("web_fetch", "network", {"url": "https://example.com"})
    assert r["allowed"] is False
    assert r["decision"] == "deny"
    assert "TOOL_PERMISSIONS" in r["reason"]


def test_tool_level_override_allows_write(ask_mode, monkeypatch):
    monkeypatch.setitem(ask_mode.TOOL_PERMISSIONS, "task_create", "allow")
    r = ask_mode.request("task_create", "write_local", {"title": "x"})
    assert r["allowed"] is True
    assert r["decision"] == "allow"


def test_write_without_channel_is_refused(ask_mode):
    r = ask_mode.request("task_create", "write_local", {"title": "x"})
    assert r["allowed"] is False
    assert r["decision"] == "missing"
    assert "确认通道" in r["reason"]


def test_write_after_user_approval(ask_mode):
    ask_mode.set_confirm(lambda tool, level, args: True)
    r = ask_mode.request("task_create", "write_local", {"title": "x"})
    assert r["allowed"] is True
    assert r["decision"] == "confirm"


def test_write_after_user_denial(ask_mode):
    seen = {}

    def deny(tool, level, args):
        seen.update(tool=tool, level=level, args=args)
        return False

    ask_mode.set_confirm(deny)
    r = ask_mode.request("desktop_open", "execute", {"app": "notepad"})
    assert r["allowed"] is False
    assert r["decision"] == "deny"
    assert seen == {"tool": "desktop_open", "level": "execute", "args": {"app": "notepad"}}


def test_confirm_callback_exception_is_deny(ask_mode):
    def boom(*_args):
        raise RuntimeError("UI 已关闭")

    ask_mode.set_confirm(boom)
    r = ask_mode.request("task_create", "write_local", {})
    assert r["allowed"] is False
    assert r["decision"] == "deny"
    assert "UI 已关闭" in r["reason"]


def test_account_denied_even_with_confirm(ask_mode):
    ask_mode.set_confirm(lambda *_: True)
    r = ask_mode.request("pay", "account", {})
    assert r["allowed"] is False
    assert r["decision"] == "deny"


def test_auto_mode_is_recorded_as_auto(ask_mode):
    ask_mode.set_auto("unittest")
    r = ask_mode.request("task_create", "write_local", {})
    assert r["allowed"] is True
    assert r["decision"] == "auto"
    assert "unittest" in r["reason"]


def test_policy_override_is_honoured(ask_mode, monkeypatch):
    monkeypatch.setitem(ask_mode.PERMISSION_POLICY, "execute", "allow")
    r = ask_mode.request("desktop_open", "execute", {"app": "notepad"})
    assert r["allowed"] is True
    assert r["decision"] == "allow"


def test_unknown_level_falls_back_to_execute(ask_mode):
    r = ask_mode.request("weird_tool", "root", {})
    assert r["decision"] == "missing"      # execute 的 confirm 策略


def test_summary_and_labels(ask_mode):
    s = ask_mode.summary()
    assert s["approval_mode"] == "ask"
    assert s["confirm_channel"] is False
    assert [x["level"] for x in s["levels"]][0] == "read"
    assert ask_mode.label("write_local") == "写入本地数据"
    assert ask_mode.health_check() is True
