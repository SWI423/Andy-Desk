"""
周复盘 review.py
- 汇总本周任务完成率、逾期/拖延点、记忆变化
- 输出一页 Markdown，可直接在编辑器里读
"""

from datetime import datetime, timedelta

from core import db, memory, scheduler, tasks


def _parse_dt(value: str):
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return None


def _week_range(now: datetime = None):
    now = now or datetime.now()
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = end - timedelta(days=7)
    return start, end


def weekly_review(now: datetime = None) -> dict:
    start, end = _week_range(now)
    start_s, end_s = start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")

    created = db.query(
        "SELECT * FROM tasks WHERE created_at>=? AND created_at<? ORDER BY created_at",
        (start_s, end_s))
    done = db.query(
        "SELECT * FROM tasks WHERE status='done' AND updated_at>=? AND updated_at<? "
        "ORDER BY updated_at DESC",
        (start_s, end_s))
    open_tasks = db.query(
        "SELECT * FROM tasks WHERE status!='done' ORDER BY due_at IS NULL, due_at, priority")
    overdue = []
    now_iso = datetime.now().isoformat(timespec="seconds")
    for t in open_tasks:
        if t.get("due_at") and t["due_at"] < now_iso:
            due = _parse_dt(t["due_at"])
            days = max(1, (datetime.now() - due).days) if due else 0
            overdue.append({"id": t["id"], "title": t["title"],
                            "due_at": t["due_at"], "days": days})

    reminders = scheduler.list_reminders()
    missed = sum(int(r.get("missed_count") or 0) for r in reminders)

    revisions = db.query(
        """SELECT r.*, f.predicate, f.block FROM memory_revisions r
           JOIN semantic_facts f ON f.id=r.fact_id
           WHERE r.changed_at>=? AND r.changed_at<?
           ORDER BY r.changed_at DESC LIMIT 30""",
        (start_s, end_s))
    new_facts = db.query(
        "SELECT * FROM semantic_facts WHERE created_at>=? AND created_at<? "
        "ORDER BY created_at DESC LIMIT 30", (start_s, end_s))
    replaced = db.query(
        "SELECT * FROM semantic_facts WHERE status='superseded' AND valid_to>=? AND valid_to<? "
        "ORDER BY valid_to DESC LIMIT 30", (start_s, end_s))

    rate = (len(done) / max(1, len(created))) * 100
    rate = min(100, round(rate))

    lines = [
        f"# Andy 周复盘（{start.date()} ～ {(end - timedelta(days=1)).date()}）",
        "",
        "## 本周概览",
        f"- 新建任务 {len(created)} 项，完成 {len(done)} 项，完成率 {rate}%",
        f"- 当前未完成 {len(open_tasks)} 项，其中逾期 {len(overdue)} 项",
        f"- 启用提醒 {len(reminders)} 条，累计错过 {missed} 次",
        "",
        "## 拖延点",
    ]
    if overdue:
        for t in overdue[:5]:
            lines.append(f"- #{t['id']} {t['title']}（截止 {t['due_at']}，已逾期约 {t['days']} 天）")
    else:
        lines.append("- 本周没有逾期任务，节奏保持得不错。")

    lines += ["", "## 任务推进"]
    if done:
        lines.append("- 已完成：" + "；".join(t["title"] for t in done[:8]))
    if created:
        lines.append("- 本周新增：" + "；".join(t["title"] for t in created[:8]))
    if not done and not created:
        lines.append("- 本周没有新建或完成任务。")

    lines += ["", "## 记忆变化"]
    if revisions or new_facts or replaced:
        for r in revisions[:8]:
            lines.append(f"- {r['changed_at'][:16]} {memory.BLOCK_LABELS.get(r['block'], r['block'])}"
                         f"：{r['old_object'] or '—'} → {r['new_object']}")
        for f in new_facts[:5]:
            if not any(f["id"] == r["fact_id"] for r in revisions):
                lines.append(f"- 新增 {memory.BLOCK_LABELS.get(f['block'], f['block'])}：{f['object']}")
        if replaced:
            lines.append(f"- 有 {len(replaced)} 条旧记忆被新决定替代，历史仍保留。")
    else:
        lines.append("- 本周没有记忆变化。")

    lines += ["", "## 下周先做"]
    if overdue:
        lines.append(f"- 先清掉逾期最久的「{overdue[0]['title']}」，再开新任务。")
    elif open_tasks:
        lines.append(f"- 继续推进「{open_tasks[0]['title']}」，给它一个明确截止时间。")
    else:
        lines.append("- 任务清空了，可以先定一个下周的小目标。")

    return {
        "ok": True, "start": start.date().isoformat(), "end": (end - timedelta(days=1)).date().isoformat(),
        "created": len(created), "done": len(done), "completion_rate": rate,
        "open": len(open_tasks), "overdue": overdue, "missed_reminders": missed,
        "memory_changes": len(revisions) + len(new_facts) + len(replaced),
        "markdown": "\n".join(lines),
    }


def save_weekly_report(path: str = None, now: datetime = None) -> dict:
    result = weekly_review(now)
    if not path:
        path = f"docs/weekly_review_{result['end']}.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write(result["markdown"])
    result["path"] = path
    return result


def health_check() -> bool:
    return True
