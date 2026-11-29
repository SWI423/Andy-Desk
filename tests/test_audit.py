"""审计日志 P2-2：脱敏、落库、查询、统计口径"""

import json

import pytest


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    from core import db
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "audit_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()
    yield db
    if db._CONN is not None:
        db._CONN.close()
        db._CONN = None


def test_redact_masks_secret_values():
    from core import audit
    out = audit.redact({"api_key": "sk-live-123", "Authorization": "Bearer x",
                        "note": "查一下明天的会"})
    assert out["api_key"] == "****"
    assert out["Authorization"] == "****"
    assert out["note"] == "查一下明天的会"
    assert "sk-live-123" not in json.dumps(out, ensure_ascii=False)


def test_redact_truncates_long_value_and_whole_digest():
    from core import audit
    long_text = "长" * 400
    out = audit.redact({"content": long_text})
    assert len(out["content"]) <= audit._MAX_VALUE + 1
    digest = json.dumps(out, ensure_ascii=False)
    assert len(digest) <= audit._MAX_DIGEST + 20


def test_redact_non_dict():
    from core import audit
    assert "1, 2, 3" in audit.redact([1, 2, 3])["_"]


def test_record_and_recent(tmp_db):
    from core import audit
    audit.record("task_create", "write_local", {"title": "写周报", "api_key": "sk-1"},
                 decision="confirm", executed=True, ok=True, duration_ms=12,
                 turn_id="t1", user="Wen")
    rows = audit.recent(limit=5, tool="task_create")
    assert len(rows) == 1
    row = rows[0]
    assert row["permission"] == "write_local"
    assert row["decision"] == "confirm"
    assert row["executed"] == 1 and row["ok"] == 1
    assert row["duration_ms"] == 12
    assert row["turn_id"] == "t1"
    assert row["args"]["title"] == "写周报"
    assert row["args"]["api_key"] == "****"


def test_stats_and_unapproved_counter(tmp_db):
    from core import audit, db
    audit.record("task_list", "read", {}, decision="allow", executed=True, ok=True)
    audit.record("task_create", "write_local", {}, decision="deny", executed=False, ok=False)
    audit.record("desktop_open", "execute", {}, decision="missing", executed=False, ok=False)
    audit.record("web_fetch", "network", {}, decision="confirm", executed=True,
                 ok=False, error="超时")
    # 人为塞一条“拒绝却执行了”的脏数据，统计必须能发现
    db.execute(
        """INSERT INTO audit_log(ts, tool, permission, decision, executed, ok)
           VALUES(?,?,?,?,?,?)""",
        (db.now_iso(), "bad_tool", "execute", "deny", 1, 1))
    st = audit.stats()
    assert st["total"] == 5
    assert st["by_decision"]["allow"] == 1
    assert st["by_decision"]["deny"] == 2
    assert st["unapproved_executed"] == 1
    assert st["failed"] == 1        # 只统计“确实执行了且失败”的


def test_clear_by_age_and_all(tmp_db):
    from core import audit, db
    db.execute(
        """INSERT INTO audit_log(ts, tool, permission, decision, executed, ok)
           VALUES(?,?,?,?,?,?)""",
        ("2020-01-01T09:00:00", "old", "read", "allow", 1, 1))
    audit.record("new", "read", {}, decision="allow", executed=True, ok=True)
    assert audit.clear(older_than_days=30) == 1
    assert [r["tool"] for r in audit.recent()] == ["new"]
    assert audit.clear() == 1
    assert audit.recent() == []


def test_fingerprint_is_stable_and_key_order_free():
    from core import audit
    a = audit.args_fingerprint({"a": 1, "b": 2})
    b = audit.args_fingerprint({"b": 2, "a": 1})
    assert a == b and len(a) == 12
    assert audit.args_fingerprint({}) != a


def test_health_check(tmp_db):
    from core import audit
    assert audit.health_check() is True
