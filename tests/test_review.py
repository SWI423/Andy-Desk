"""周复盘：任务统计与记忆变化。"""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, memory, review, tasks


def test_weekly_review_contains_metrics(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "review_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()

    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d 09:00")
    t1 = tasks.create_task("逾期任务", "study", due_at=yesterday)["id"]
    tasks.update_task(t1, status="done")
    tasks.create_task("进行中任务", "work")
    memory.upsert_fact("preference", "喜欢跑步", block="human")
    memory.upsert_fact("preference", "喜欢游泳", block="human", replace=True)

    r = review.weekly_review()
    assert r["ok"]
    assert "本周概览" in r["markdown"]
    assert "完成率" in r["markdown"]
    assert "记忆变化" in r["markdown"]
    assert "喜欢跑步" in r["markdown"]
    assert r["done"] >= 1
