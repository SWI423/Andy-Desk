"""Phase 1 记忆块/知识检索可复现评测。

不联网、不碰正式库：每个用例用独立临时 SQLite。
用法：python scripts/memory_blocks_eval.py
输出：docs/MEMORY_BLOCK_EVAL.md（通过/失败与失败样例）
"""
import os
import shutil
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, memory, rag


def _fresh_db(tmp_dir: str):
    if db._CONN is not None:
        db._CONN.close()
        db._CONN = None
    db.DB_PATH = os.path.join(tmp_dir, "eval.db")
    db.init_db()


def case_blocks():
    stable = memory.upsert_fact("preference", "喜欢跑步", block="human")
    temp = memory.upsert_fact("exam_anchor", "11月30日软考", block="episodic")
    assert stable["block"] == "human"
    assert temp["block"] == "episodic"
    return "稳定偏好归 human，考试节点归 episodic"


def case_conflict():
    old = memory.upsert_fact("preference", "喜欢跑步", block="human")
    new = memory.upsert_fact("preference", "喜欢游泳", block="human", replace=True)
    old_row = memory.get_memory(old["id"])
    assert old_row["status"] == "superseded" and old_row["valid_to"]
    active = memory.get_facts(block="human")
    assert [r["object"] for r in active] == ["喜欢游泳"]
    assert memory.memory_revisions(old["id"])[0]["new_object"] == "喜欢游泳"
    return "旧偏好保留、valid_to 与 revision 均可查"


def case_cross_doc(tmp_dir):
    p1 = os.path.join(tmp_dir, "软考A.md")
    p2 = os.path.join(tmp_dir, "软考B.md")
    with open(p1, "w", encoding="utf-8") as f:
        f.write("数据库索引能加速查询，但会增加写入成本。")
    with open(p2, "w", encoding="utf-8") as f:
        f.write("联合索引要按最左前缀原则设计，避免无效索引。")
    assert rag.import_file(p1, space="软考")["ok"]
    assert rag.import_file(p2, space="软考")["ok"]
    hits = rag.search_knowledge("索引 最左前缀", top_k=3, space="软考")
    citations = {h["citation"] for h in hits}
    assert any("软考A#" in c for c in citations)
    assert any("软考B#" in c for c in citations)
    return "同一问题召回两份文档，并带 [文档#片段]"


def run():
    root = tempfile.mkdtemp(prefix="andy_eval_")
    cases = [
        ("时间变化/稳定块", lambda: case_blocks()),
        ("冲突事实", lambda: case_conflict()),
        ("跨文档引用", lambda: case_cross_doc(root)),
    ]
    results = []
    try:
        for name, fn in cases:
            _fresh_db(root)
            try:
                detail = fn()
                results.append((name, "PASS", detail))
            except Exception as e:
                results.append((name, "FAIL", f"{type(e).__name__}: {e}"))
    finally:
        if db._CONN is not None:
            db._CONN.close()
            db._CONN = None
        shutil.rmtree(root, ignore_errors=True)

    lines = [
        "# Andy 记忆/知识检索评测",
        "",
        f"- 运行时间：{datetime.now().isoformat(timespec='seconds')}",
        f"- 用例数：{len(results)}，通过 {sum(1 for r in results if r[1] == 'PASS')}",
        "",
        "| 用例 | 结果 | 说明 |",
        "|---|---|---|",
    ]
    for name, status, detail in results:
        lines.append(f"| {name} | {status} | {detail} |")
    failed = [r for r in results if r[1] == "FAIL"]
    if failed:
        lines += ["", "## 失败样例"] + [f"- {n}：{d}" for n, _, d in failed]
    path = "docs/MEMORY_BLOCK_EVAL.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n已写入：{path}")
    return not failed


if __name__ == "__main__":
    raise SystemExit(0 if run() else 1)
