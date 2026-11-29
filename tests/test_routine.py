"""定时例程 P2-6：安静时段、到点判定、三类预览、当天去重与后台线程"""

import time as _time
from datetime import datetime, timedelta

import pytest

from core import capabilities, routine


@pytest.fixture
def caps(tmp_path, monkeypatch):
    root = tmp_path / "capabilities"
    monkeypatch.setattr(capabilities, "CAPABILITIES_DIR", str(root))
    monkeypatch.setattr(capabilities, "STATE_PATH", str(root / "capabilities_state.json"))
    capabilities.ensure_layout(seed=True)
    return root


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from core import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "routine_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()
    yield db
    if db._CONN is not None:
        db._CONN.close()
        db._CONN = None


def test_parse_quiet():
    assert routine.parse_quiet("23:00-07:30") == (23 * 60, 7 * 60 + 30)
    assert routine.parse_quiet("08:00-10:00") == (8 * 60, 10 * 60)
    assert routine.parse_quiet(None) == routine.parse_quiet(routine.DEFAULT_QUIET)
    assert routine.parse_quiet("abc") is None


def test_in_quiet_cross_midnight():
    assert routine.in_quiet(datetime(2026, 1, 1, 23, 30), "23:00-07:30") is True
    assert routine.in_quiet(datetime(2026, 1, 1, 3, 0), "23:00-07:30") is True
    assert routine.in_quiet(datetime(2026, 1, 1, 7, 29), "23:00-07:30") is True
    assert routine.in_quiet(datetime(2026, 1, 1, 7, 30), "23:00-07:30") is False
    assert routine.in_quiet(datetime(2026, 1, 1, 12, 0), "23:00-07:30") is False


def test_in_quiet_same_day_window():
    assert routine.in_quiet(datetime(2026, 1, 1, 9, 0), "08:00-10:00") is True
    assert routine.in_quiet(datetime(2026, 1, 1, 10, 0), "08:00-10:00") is False
    assert routine.in_quiet(datetime(2026, 1, 1, 9, 0), "08:00-08:00") is False


def test_quiet_end():
    end = routine.quiet_end(datetime(2026, 1, 1, 23, 30), "23:00-07:30")
    assert end == datetime(2026, 1, 2, 7, 30)
    end = routine.quiet_end(datetime(2026, 1, 1, 3, 0), "23:00-07:30")
    assert end == datetime(2026, 1, 1, 7, 30)
    now = datetime(2026, 1, 1, 12, 0)
    assert routine.quiet_end(now, "23:00-07:30") == now


def test_due_now_daily_window(caps, tmp_db):
    recipe = capabilities.recipe("morning_brief")
    assert routine.due_now(recipe, datetime(2026, 1, 1, 7, 59))[0] is False
    assert routine.due_now(recipe, datetime(2026, 1, 1, 8, 0))[0] is True
    assert routine.due_now(recipe, datetime(2026, 1, 1, 8, 44))[0] is True
    assert routine.due_now(recipe, datetime(2026, 1, 1, 8, 45))[0] is False
    routine._mark("morning_brief", datetime(2026, 1, 1, 8, 0))
    assert routine.due_now(recipe, datetime(2026, 1, 1, 8, 10))[0] is False


def test_due_now_interval(caps, tmp_db):
    recipe = capabilities.recipe("deadline_watch")
    assert routine.due_now(recipe, datetime(2026, 1, 1, 8, 0))[0] is False   # 不在 9-21
    assert routine.due_now(recipe, datetime(2026, 1, 1, 9, 0))[0] is True    # 首次
    routine._mark("deadline_watch", datetime(2026, 1, 1, 9, 0))
    assert routine.due_now(recipe, datetime(2026, 1, 1, 10, 0))[0] is False  # 间隔未到
    assert routine.due_now(recipe, datetime(2026, 1, 1, 11, 1))[0] is True   # ≥120 分钟


def test_build_overview_empty(caps, tmp_db):
    res = routine.build(capabilities.recipe("morning_brief"), datetime(2026, 1, 1, 8, 0))
    assert res["ok"] is True
    assert "早间简报" in res["text"]
    assert "今天没有压着的事" in res["text"]


def test_build_overview_with_tasks(caps, tmp_db):
    from core import tasks
    today = datetime.now().date().isoformat()
    tasks.create_task("写实验报告", "study", due_at=f"{today} 20:00")
    t2 = tasks.create_task("投简历", "work")
    tasks.update_task(t2["id"], status="doing")
    res = routine.build(capabilities.recipe("morning_brief"))
    assert "今天到期 1 项" in res["text"]
    assert "写实验报告" in res["text"]
    assert "正在进行" in res["text"]


def test_build_deadline_skips_without_pressure(caps, tmp_db):
    res = routine.build(capabilities.recipe("deadline_watch"))
    assert res["ok"] is False and res["skip"] is True


def test_build_deadline_lists_due_soon(caps, tmp_db):
    from core import tasks
    soon = (datetime.now() + timedelta(hours=3)).isoformat(timespec="seconds")
    tasks.create_task("交课程设计", "study", due_at=soon)
    res = routine.build(capabilities.recipe("deadline_watch"))
    assert res["ok"] is True
    assert "交课程设计" in res["text"]


def test_build_interview_window(caps, tmp_db):
    from core import tasks
    assert routine.build(capabilities.recipe("interview_prep"))["skip"] is True
    soon = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d 10:00")
    tasks.create_task("字节后端面试", "work", due_at=soon)
    res = routine.build(capabilities.recipe("interview_prep"))
    assert res["ok"] is True and "字节后端面试" in res["text"]


def test_run_respects_quiet_hours(caps, tmp_db):
    res = routine.run("morning_brief", datetime(2026, 1, 1, 23, 30))
    assert res["ok"] is False and res["skip"] is True
    assert "安静时段" in res["reason"]


def test_run_marks_once_per_day(caps, tmp_db):
    now = datetime(2026, 1, 1, 8, 10)
    first = routine.run("morning_brief", now)
    assert first["ok"] is True and first["preview"] is True
    second = routine.run("morning_brief", now.replace(minute=20))
    assert second["ok"] is False and second["skip"] is True


def test_run_force_ignores_schedule_and_quiet(caps, tmp_db):
    res = routine.run("morning_brief", datetime(2026, 1, 1, 23, 30),
                      force=True, respect_quiet=False)
    assert res["ok"] is True
    assert routine._last_run("morning_brief")["status"] == "shown"


def test_run_unknown_or_disabled(caps, tmp_db):
    assert routine.run("nope")["ok"] is False
    capabilities.set_enabled("recipe", "morning_brief", False)
    assert routine.run("morning_brief", force=True)["ok"] is False


def test_check_all_returns_list(caps, tmp_db):
    out = routine.check_all(datetime(2026, 1, 1, 8, 5))
    assert isinstance(out, list)
    assert [r["name"] for r in out] == ["morning_brief"]


def test_runner_starts_and_stops(caps, tmp_db):
    seen = []
    runner = routine.RoutineRunner(on_preview=seen.append, interval=1, enabled=True)
    runner.start()
    _time.sleep(0.2)
    runner.stop()
    assert runner._thread is None
    runner2 = routine.RoutineRunner(interval=1, enabled=False)
    runner2.start()
    assert runner2._thread is None


def test_health_check(caps):
    assert routine.health_check() is True
