"""Phase 1 记忆块与 consolidation 的核心行为测试。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, memory, tools


def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "memory_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()
    return db


def test_blocks_distinguish_stable_and_temporary(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    stable = memory.upsert_fact("preference", "喜欢跑步", block="human")
    temporary = memory.upsert_fact("exam_anchor", "11月30日软考", block="episodic")

    assert stable["block"] == "human"
    assert temporary["block"] == "episodic"
    assert memory.memory_stats()["human"]["active"] == 1
    assert memory.memory_stats()["episodic"]["active"] == 1


def test_replace_keeps_old_value_and_change_time(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    old = memory.upsert_fact("preference", "喜欢跑步", block="human")
    new = memory.upsert_fact("preference", "喜欢游泳", block="human", replace=True)

    assert new["action"] == "superseded"
    assert new["previous"] == ["喜欢跑步"]
    old_row = memory.get_memory(old["id"])
    assert old_row["status"] == "superseded"
    assert old_row["valid_to"]
    assert old_row["superseded_by"] == new["id"]
    active = memory.get_facts(block="human")
    assert [r["object"] for r in active] == ["喜欢游泳"]
    revs = memory.memory_revisions(old["id"])
    assert revs and revs[0]["new_object"] == "喜欢游泳"


def test_consolidate_merges_exact_duplicates(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    now = db.now_iso()
    for _ in range(2):
        db.execute(
            """INSERT INTO semantic_facts
               (subject, predicate, object, domain, confidence, created_at, updated_at,
                block, source, status, valid_from)
               VALUES('user','preference','喜欢跑步','general',0.8,?,?,'human','rule','active',?)""",
            (now, now, now),
        )
    result = memory.consolidate()
    assert result["merged"] == 1
    active = memory.get_facts(block="human")
    assert len(active) == 1
    assert active[0]["status"] == "active"


def test_memory_panel_edit_disable_enable_delete(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    r = memory.upsert_fact("habit_life", "晚上十一点睡", block="human")
    assert memory.update_memory(r["id"], object="晚上十点半睡")["ok"]
    assert memory.set_memory_status(r["id"], "disabled")["ok"]
    assert memory.get_memory(r["id"])["status"] == "disabled"
    assert memory.set_memory_status(r["id"], "active")["ok"]
    assert memory.get_memory(r["id"])["status"] == "active"
    assert memory.delete_memory(r["id"])["ok"]
    assert memory.get_memory(r["id"]) is None


def test_memory_save_tool_supports_block_and_replace(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    r = tools.call_tool("memory_save", {
        "predicate": "procedure", "object": "回答先给结论",
        "block": "procedural", "domain": "general",
    })
    assert r["ok"] and r["block"] == "procedural"
    r2 = tools.call_tool("memory_save", {
        "predicate": "procedure", "object": "回答先给例子",
        "block": "procedural", "domain": "general", "replace": True,
    })
    assert r2["ok"] and r2["action"] == "superseded"
    active = memory.get_facts(block="procedural")
    assert [x["object"] for x in active] == ["回答先给例子"]
