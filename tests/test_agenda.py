"""日程聚合（agenda）与「今天有什么安排」链路测试（临时库，不联网）。"""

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


def _today(hhmm="23:00"):
    return f"{datetime.now().strftime('%Y-%m-%d')} {hhmm}"


def test_scope_and_intent_detection():
    from core import agenda

    assert agenda.scope_of("今天有什么安排") == "today"
    assert agenda.scope_of("明天呢？") == "tomorrow"
    assert agenda.scope_of("这周还有什么要做的") == "week"
    assert agenda.scope_of("你好啊") is None

    assert agenda.is_agenda_question("今天有什么安排")
    assert agenda.is_agenda_question("今天学习上有什么要做的")
    assert agenda.is_agenda_question("今天还有什么要紧的")
    assert agenda.is_agenda_question("what's on today")
    assert agenda.is_agenda_question("明天呢？")
    assert agenda.is_agenda_question("那这周呢")

    # 让我去办事、或让我去建，不算问安排
    assert not agenda.is_agenda_question("明天下午三点提醒我交周报")
    assert not agenda.is_agenda_question("帮我安排一下明天")
    assert not agenda.is_agenda_question("这周怎么样")


def test_collect_today_merges_tasks_and_reminders(tmp_db):
    from core import agenda, scheduler, tasks

    today = datetime.now().strftime("%Y-%m-%d")
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
    tasks.create_task("交软考报名表", domain="study", due_at=_today("09:00"))
    tasks.create_task("补交实验报告", domain="study", due_at=f"{yesterday} 10:00")
    doing = tasks.create_task("写周报", domain="work")["task"]
    tasks.update_task(doing["id"], status="doing")
    scheduler.create_reminder("备考六级一小时", "daily", "23:00")

    data = agenda.collect("today")
    assert data["counts"]["due"] == 1
    assert data["counts"]["overdue"] == 1
    assert data["counts"]["doing"] >= 1
    assert data["counts"]["reminders"] == 1
    assert data["reminders"][0]["content"] == "备考六级一小时"

    text = agenda.render(data, "zh")
    assert "交软考报名表" in text and "09:00" in text
    assert "补交实验报告" in text
    assert "备考六级一小时" in text and "23:00" in text
    assert today in data["date"]


def test_collect_empty_scope_says_nothing_instead_of_blank(tmp_db):
    from core import agenda

    future = (datetime.now() + timedelta(days=20)).strftime("%Y-%m-%d")
    from core import tasks
    tasks.create_task("二十天后的事", domain="life", due_at=f"{future} 10:00")

    data = agenda.collect("today")
    assert data["counts"] == {"overdue": 0, "due": 0, "doing": 0, "reminders": 0}
    assert agenda.render(data, "zh") == "今天没有到期的任务，也没有提醒。"
    assert "nothing due" in agenda.render(data, "en")


def test_overview_tool_returns_reminder_content(tmp_db):
    from core import scheduler, tools

    scheduler.create_reminder("备考六级一小时", "daily", "23:00")
    out = tools.call_tool("overview_today", {})
    assert out["ok"] is True
    assert out["scope"] == "today"
    assert out["reminders_list"][0]["content"] == "备考六级一小时"
    assert "备考六级一小时" in out["text"]

    tomorrow = tools.call_tool("overview_today", {"scope": "tomorrow"})
    assert tomorrow["scope"] == "tomorrow"
    assert tomorrow["due_list"] == []


def test_build_context_injects_reminder_detail(tmp_db, monkeypatch):
    from core import memory, scheduler

    monkeypatch.setattr(memory, "search_events", lambda *a, **k: [])
    scheduler.create_reminder("备考六级一小时", "daily", "23:00")

    ctx = memory.build_context("今天有什么安排")
    assert "【今日状态】" in ctx["text"]
    assert "备考六级一小时" in ctx["text"]


def test_force_tool_for_agenda_question():
    from core import brain

    assert brain.force_tool_for("今天有什么安排") == "overview_today"
    assert brain.force_tool_for("明天有什么安排") == "overview_today"
    assert brain.force_tool_for("今天还有什么要紧的") == "overview_today"


def test_unable_claim_detection():
    from core import agenda

    assert agenda.unable_claim(
        "I'm sorry, but I can't provide a detailed schedule for today. "
        "However, you can check your task list for any specific tasks.")
    assert agenda.unable_claim("我无法提供今天的日程，建议你自己去看任务列表。")
    assert not agenda.unable_claim("今天有一项提醒：23:00 备考六级一小时。")


def test_unable_reply_is_replaced_by_local_agenda(tmp_db, monkeypatch):
    """模型说“我看不到”时，用本地数据兜底，不能让用户自己去翻界面。"""
    from core import brain, memory, scheduler

    scheduler.create_reminder("备考六级一小时", "daily", "23:00")
    monkeypatch.setattr(memory, "search_events", lambda *a, **k: [])
    monkeypatch.setattr(memory, "kick_backfill", lambda *a, **k: True)
    monkeypatch.setattr(memory, "consolidate_if_due", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(brain, "_stream_once", lambda *a, **k: (
        "I'm sorry, but I can't provide a detailed schedule for today. "
        "However, you can check your task list for any specific tasks you have planned.", []))

    out = brain.ask_baymax("今天有什么安排")
    assert "备考六级一小时" in out["reply"]
    assert "check your task list" not in out["reply"]
