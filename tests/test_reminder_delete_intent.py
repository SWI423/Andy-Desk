"""“删提醒”没指哪条时的行为：列候选问一句，不许把参数名念给用户。"""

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


def _seed():
    from core import scheduler
    scheduler.create_reminder("备考六级一小时", "daily", "23:00")
    scheduler.create_reminder("交电费", "once",
                              (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d %H:%M"))


def test_needs_target_detection(tmp_db):
    from core import brain

    _seed()
    assert brain.reminder_delete_needs_target("删除提醒的内容")       # 没指哪条
    assert brain.reminder_delete_needs_target("删掉提醒")             # 没指哪条
    assert not brain.reminder_delete_needs_target("删掉备考六级一小时")  # 提到内容
    assert not brain.reminder_delete_needs_target("把提醒都删了")        # 明确全删
    assert not brain.reminder_delete_needs_target("今天有什么安排")      # 不是删除


def test_ambiguous_delete_asks_which_without_model(tmp_db, monkeypatch):
    from core import brain, memory

    _seed()
    called = {"n": 0}

    def fake_stream(*a, **k):
        called["n"] += 1
        return "I'm sorry, but I can't delete the reminder content directly.", []

    monkeypatch.setattr(brain, "_stream_once", fake_stream)
    out = brain.ask_baymax("删除提醒的内容")

    assert called["n"] == 0, "缺目标时不该调模型"
    assert out["tools_called"] == []
    assert "要删哪一条" in out["reply"]
    assert "备考六级一小时" in out["reply"] and "交电费" in out["reply"]
    for leaked in ("reminder_id", "content"):
        assert leaked not in out["reply"]


def test_specific_target_but_model_refuses_falls_back_to_candidates(tmp_db, monkeypatch):
    from core import brain, memory

    _seed()
    monkeypatch.setattr(memory, "search_events", lambda *a, **k: [])
    monkeypatch.setattr(memory, "kick_backfill", lambda *a, **k: True)
    monkeypatch.setattr(memory, "consolidate_if_due", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(brain, "_stream_once", lambda *a, **k: (
        "I'm sorry, but I can't delete it directly.", []))

    out = brain.ask_baymax("删掉备考六级一小时")
    assert "备考六级一小时" in out["reply"]
    assert "reminder_id" not in out["reply"]


def test_force_tool_still_delete():
    from core import brain

    assert brain.force_tool_for("删除提醒的内容") == "reminder_delete"
