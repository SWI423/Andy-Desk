"""回复覆盖校验：日程回答漏了本地条目时确定性补齐（临时库，不联网）。"""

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


def _data():
    """一份固定样例：逾期 1、到期 1、进行中 1、提醒 1"""
    return {
        "overdue": [{"id": 1, "title": "补交实验报告", "due": "2026-11-29 10:00"}],
        "due": [{"id": 2, "title": "交软考报名表", "due": "2026-11-30 09:00"}],
        "doing": [{"id": 3, "title": "写周报", "due": ""}],
        "reminders": [{"id": 4, "content": "备考六级一小时",
                       "next": "2026-11-30 23:00"}],
    }


def test_mentions_tolerates_abbreviation_but_not_different_words():
    from core import agenda

    # 缩写：回复只说了“软考报名”，也算提到“交软考报名表”
    assert agenda.mentions("交软考报名表", "今天 09:00 有软考报名")
    assert agenda.mentions("交软考报名表", "09:00 交软考报名表")
    # 两字标题只认原文，避免“开会”被当成“组会”
    assert not agenda.mentions("组会", "下午开会")
    assert not agenda.mentions("组会", "下午有个会")
    assert agenda.mentions("组会", "15:00 开组会")


def test_cover_appends_only_the_missing_item():
    from core import agenda

    reply = "今天有三件事：09:00 交软考报名表；进行中：写周报；23:00 备考六级一小时。"
    out, missing = agenda.cover(_data(), reply)

    assert [m["text"] for m in missing] == ["补交实验报告"]
    assert out.startswith(reply)                     # 原文一字不改
    assert out.count("另外还有") == 1
    assert "补交实验报告" in out and "已逾期" in out
    # 已经说过的条目不再重复补
    assert out.count("交软考报名表") == 1
    assert out.count("备考六级一小时") == 1


def test_cover_leaves_complete_reply_untouched():
    from core import agenda

    reply = ("今天：已逾期 补交实验报告；09:00 交软考报名表；"
             "进行中 写周报；23:00 备考六级一小时。")
    out, missing = agenda.cover(_data(), reply)
    assert missing == []
    assert out == reply


def test_cover_focus_skips_doing_and_reminders():
    from core import agenda

    reply = "今天已逾期：补交实验报告；09:00 交软考报名表。"
    out, missing = agenda.cover(_data(), reply, focus=True)
    assert missing == []                             # 问“最要紧的”不要求列全
    assert "另外还有" not in out


def test_cover_english_wording():
    from core import agenda

    out, missing = agenda.cover(_data(), "Today: 09:00 submit the form.", lang="en")
    assert len(missing) == 4                         # 英文回复没提到任何一条中文标题
    assert "Also worth noting:" in out
    assert "Overdue" in out and "Reminder" in out


def test_brain_appends_missing_agenda_item(tmp_db, monkeypatch):
    """模型只说了两条里的其中一条，剩下一条必须由本地补齐。"""
    from core import brain, memory, scheduler, tasks

    today = datetime.now().strftime("%Y-%m-%d")
    tasks.create_task("交软考报名表", domain="study", due_at=f"{today} 09:00")
    tasks.create_task("补交实验报告", domain="study",
                      due_at=f"{(datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')} 10:00")

    monkeypatch.setattr(memory, "search_events", lambda *a, **k: [])
    monkeypatch.setattr(memory, "kick_backfill", lambda *a, **k: True)
    monkeypatch.setattr(memory, "consolidate_if_due", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(brain, "_stream_once", lambda *a, **k: (
        "今天有一件事：09:00 交软考报名表。", []))

    out = brain.ask_baymax("今天有什么安排")
    assert "交软考报名表" in out["reply"]
    assert "补交实验报告" in out["reply"]
    assert "另外还有" in out["reply"]
