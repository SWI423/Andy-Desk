"""提醒编辑与提示音的基础行为测试（临时库，不联网）。"""

import os
import sys
from datetime import datetime, timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from core import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "baymax_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()
    yield db
    if db._CONN is not None:
        db._CONN.close()
        db._CONN = None


def test_update_reminder_changes_content_and_keeps_disabled(tmp_db):
    from core import scheduler

    due = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
    made = scheduler.create_reminder("旧内容", "once", due)
    assert made["ok"]
    rid = made["id"]
    scheduler.set_enabled(rid, False)

    changed = scheduler.update_reminder(rid, "新内容", "daily", "21:15")
    assert changed["ok"]
    row = tmp_db.query_one("SELECT * FROM reminders WHERE id=?", (rid,))
    assert row["content"] == "新内容"
    assert row["rule_type"] == "daily"
    assert row["rule_expr"] == "21:15"
    assert row["enabled"] == 0


def test_update_reminder_rejects_empty_content(tmp_db):
    from core import scheduler

    due = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    rid = scheduler.create_reminder("别删我", "once", due)["id"]
    assert scheduler.update_reminder(rid, "   ", "once", due)["ok"] is False
    row = tmp_db.query_one("SELECT content FROM reminders WHERE id=?", (rid,))
    assert row["content"] == "别删我"


def test_default_ring_is_generated():
    from core import reminder_sound

    path = reminder_sound.default_path()
    assert os.path.exists(path)
    assert os.path.getsize(path) > 1000
    assert reminder_sound.label("") == "默认铃声"
    assert reminder_sound.label("off") == "已关闭"


def test_reminder_list_includes_disabled_and_delete_all(tmp_db):
    from core import scheduler, tools

    due = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    first = scheduler.create_reminder("列表一", "once", due)["id"]
    second = scheduler.create_reminder("列表二", "daily", "22:30")["id"]
    scheduler.set_enabled(second, False)

    listed = tools.call_tool("reminder_list", {})
    assert listed["ok"] and listed["count"] == 2
    assert {r["id"] for r in listed["reminders"]} == {first, second}
    assert any(r["enabled"] is False for r in listed["reminders"])

    deleted = tools.call_tool("reminder_delete", {"all": True})
    assert deleted["ok"] and deleted["count"] == 2
    assert scheduler.list_reminders(enabled_only=False) == []


def test_reminder_delete_by_content_refuses_ambiguous(tmp_db):
    from core import scheduler, tools

    due = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M")
    scheduler.create_reminder("背单词", "once", due)
    scheduler.create_reminder("背单词", "daily", "21:00")

    ambiguous = tools.call_tool("reminder_delete", {"content": "背单词"})
    assert ambiguous["ok"] is False
    assert len(ambiguous["candidates"]) == 2
    assert len(scheduler.list_reminders(enabled_only=False)) == 2


def test_force_tool_for_reminder_delete_and_list():
    from core import brain

    assert brain.force_tool_for("把提醒都删了") == "reminder_delete"
    assert brain.force_tool_for("我还有哪些提醒") == "reminder_list"


def test_english_claim_is_caught():
    from core import brain

    assert brain.claims_done("All remaining reminders have been deleted.")
    assert not brain.claims_done("I can delete that reminder for you.")
    assert not brain.claims_done("I haven't deleted anything yet.")

