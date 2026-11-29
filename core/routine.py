"""
定时例程 routine.py（P2-6）
- 配方来自 capabilities/recipes/*.yaml：早间简报、截止盯防、面试准备
- 安静时段（默认 23:00-07:30）一律不弹，顺延到结束时间
- 每个配方每天最多提醒一次；先给预览，用户收下才进对话
- 没内容就不打扰：没有逾期/临近截止时，截止盯防直接跳过
"""

import threading
from datetime import datetime, timedelta

from config import QUIET_HOURS, ROUTINE_ENABLED, ROUTINE_TICK_SECONDS
from console import logger
from core import capabilities, db, tasks

DEFAULT_QUIET = QUIET_HOURS
_INTERVIEW_WINDOW_DAYS = 3
_DEADLINE_WINDOW_HOURS = 24


def _hm(text: str):
    try:
        hh, mm = str(text).split(":")
        return int(hh) * 60 + int(mm)
    except Exception:
        return None


def parse_quiet(spec: str = None):
    """'23:00-07:30' -> (1380, 450)；跨午夜也算合法"""
    spec = (spec or DEFAULT_QUIET or "").strip()
    if "-" not in spec:
        return None
    start_s, end_s = spec.split("-", 1)
    start, end = _hm(start_s), _hm(end_s)
    if start is None or end is None:
        return None
    return start, end


def in_quiet(now: datetime = None, spec: str = None) -> bool:
    window = parse_quiet(spec)
    if not window:
        return False
    now = now or datetime.now()
    cur = now.hour * 60 + now.minute
    start, end = window
    if start == end:
        return False
    if start < end:
        return start <= cur < end
    return cur >= start or cur < end


def quiet_end(now: datetime = None, spec: str = None) -> datetime:
    """安静时段结束的时间点；不在安静时段就返回 now"""
    window = parse_quiet(spec)
    now = now or datetime.now()
    if not window or not in_quiet(now, spec):
        return now
    _start, end = window
    target = now.replace(hour=end // 60, minute=end % 60, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return target


def _last_run(name: str):
    return db.query_one("SELECT * FROM routine_runs WHERE name=?", (name,))


def _mark(name: str, now: datetime, status: str = "shown") -> None:
    db.execute(
        """INSERT INTO routine_runs(name, run_date, fired_at, status)
           VALUES(?,?,?,?)
           ON CONFLICT(name) DO UPDATE SET
             run_date=excluded.run_date, fired_at=excluded.fired_at,
             status=excluded.status""",
        (name, now.date().isoformat(), now.isoformat(timespec="seconds"), status))


def _schedule(recipe: dict) -> dict:
    sched = recipe.get("schedule") or {}
    return sched if isinstance(sched, dict) else {}


def due_now(recipe: dict, now: datetime = None) -> tuple:
    """(是否到点, 说明)。daily 在 at 后 limit_minutes 内算到点；interval 按间隔算"""
    now = now or datetime.now()
    sched = _schedule(recipe)
    limit = int(recipe.get("limit_minutes") or 0) or 30
    last = _last_run(recipe["name"])
    today = now.date().isoformat()

    if sched.get("type") == "daily":
        at = _hm(sched.get("at") or "08:00")
        if at is None:
            return False, "schedule.at 格式错误"
        cur = now.hour * 60 + now.minute
        if not (at <= cur < at + limit):
            return False, f"未到时间（{sched.get('at')}）"
        if last and last.get("run_date") == today:
            return False, "今天已经提醒过"
        return True, "到点"

    if sched.get("type") == "interval":
        every = max(15, int(sched.get("every_minutes") or 120))
        start = _hm(sched.get("start") or "09:00") or 0
        end = _hm(sched.get("end") or "21:00") or 21 * 60
        cur = now.hour * 60 + now.minute
        if not (start <= cur <= end):
            return False, "不在允许时段"
        if not last:
            return True, "首次检查"
        try:
            fired = datetime.fromisoformat(last["fired_at"])
        except Exception:
            return True, "上次时间不可解析"
        if (now - fired).total_seconds() >= every * 60:
            return True, f"距上次已 {int((now - fired).total_seconds() // 60)} 分钟"
        return False, "间隔未到"

    return False, f"未知 schedule.type={sched.get('type')}"


def _fmt_task(task: dict) -> str:
    due = task.get("due_at") or "无截止"
    return f"#{task['id']} {task['title']}（{due}）"


def build(recipe: dict, now: datetime = None) -> dict:
    """按配方生成一页预览内容；没内容时 ok=False + skip=True，不打扰"""
    now = now or datetime.now()
    kind = recipe.get("build") or "overview"
    ov = tasks.today_overview()
    due_today = ov.get("due_today_list") or []
    overdue = ov.get("overdue_list") or []
    doing = tasks.list_tasks(status="doing", include_done=False)[:5]
    title = recipe.get("title") or recipe.get("name") or "例程"

    if kind == "deadline":
        soon = []
        horizon = (now + timedelta(hours=_DEADLINE_WINDOW_HOURS)).isoformat(timespec="seconds")
        for t in tasks.list_tasks(status="todo", include_done=False):
            due = t.get("due_at")
            if not due:
                continue
            if due < horizon:
                soon.append(t)
        if not (overdue or soon):
            return {"ok": False, "skip": True, "name": recipe["name"],
                    "title": title, "reason": f"未来 {_DEADLINE_WINDOW_HOURS} 小时没有截止压力"}
        lines = [f"**{title}**　{now.strftime('%m-%d %H:%M')}", ""]
        if overdue:
            lines.append("已经逾期：")
            lines += [f"- {_fmt_task(t)}" for t in overdue[:5]]
        if soon:
            lines.append("24 小时内到期：")
            lines += [f"- {_fmt_task(t)}" for t in soon[:5]]
        lines.append("")
        lines.append("先处理最靠前的那件，别同时开三条线。")
        return {"ok": True, "name": recipe["name"], "title": title,
                "text": "\n".join(lines), "items": {"overdue": len(overdue), "soon": len(soon)}}

    if kind == "interview":
        keyword = recipe.get("keyword") or "面试"
        limit = (now + timedelta(days=_INTERVIEW_WINDOW_DAYS)).date().isoformat()
        hits = [t for t in tasks.list_tasks(status="todo", include_done=False)
                if keyword in (t.get("title") or "") and (t.get("due_at") or "")[:10] <= limit]
        if not hits:
            return {"ok": False, "skip": True, "name": recipe["name"],
                    "title": title, "reason": f"{_INTERVIEW_WINDOW_DAYS} 天内没有「{keyword}」安排"}
        lines = [f"**{title}**　{now.strftime('%m-%d %H:%M')}", ""]
        for t in hits[:3]:
            lines.append(f"- {_fmt_task(t)}")
        lines += ["", "今晚只准备三件事：项目讲清一个亮点、八股过一遍高频题、把自我介绍压缩到 60 秒。"]
        return {"ok": True, "name": recipe["name"], "title": title,
                "text": "\n".join(lines), "items": {"tasks": len(hits)}}

    # 默认：早间/每日概览
    lines = [f"**{title}**　{now.year}年{now.month}月{now.day}日", ""]
    lines.append(f"- 今天到期 {ov['due_today']} 项，逾期 {ov['overdue']} 项，进行中 {ov['doing']} 项")
    if ov.get("reminders_today"):
        lines.append(f"- 今天还有 {ov['reminders_today']} 条提醒")
    if overdue:
        lines.append("")
        lines.append("先清逾期：")
        lines += [f"- {_fmt_task(t)}" for t in overdue[:3]]
    if due_today:
        lines.append("")
        lines.append("今天到期：")
        lines += [f"- {_fmt_task(t)}" for t in due_today[:3]]
    if doing:
        lines.append("")
        lines.append("正在进行：" + "；".join(t["title"] for t in doing[:3]))
    if not (overdue or due_today or doing):
        lines.append("")
        lines.append("今天没有压着的事，可以推进一个长期目标 30 分钟。")
    return {"ok": True, "name": recipe["name"], "title": title,
            "text": "\n".join(lines),
            "items": {"due": ov["due_today"], "overdue": ov["overdue"], "doing": ov["doing"]}}


def run(name: str, now: datetime = None, force: bool = False,
        respect_quiet: bool = True) -> dict:
    """手动或定时跑一个配方；默认遵守安静时段与当天去重"""
    now = now or datetime.now()
    recipe = capabilities.recipe(name)
    if not recipe:
        return {"ok": False, "error": f"没有找到配方 {name}"}
    if not recipe.get("enabled", True):
        return {"ok": False, "error": f"配方 {name} 已禁用"}
    if respect_quiet:
        spec = recipe.get("quiet_hours") or DEFAULT_QUIET
        if in_quiet(now, spec):
            return {"ok": False, "skip": True, "name": name,
                    "reason": f"安静时段（{spec}）内不打扰，顺延到 {quiet_end(now, spec).strftime('%H:%M')}"}
    if not force:
        ok, reason = due_now(recipe, now)
        if not ok:
            return {"ok": False, "skip": True, "name": name, "reason": reason}
    result = build(recipe, now)
    result["recipe"] = recipe
    result["preview"] = True
    if result.get("ok"):
        _mark(name, now, "shown")
    return result


def check_all(now: datetime = None) -> list:
    """定时器每轮调用：返回本轮需要预览的结果列表"""
    now = now or datetime.now()
    out = []
    for recipe in capabilities.recipes():
        if recipe.get("error") or not recipe.get("enabled", True):
            continue
        result = run(recipe["name"], now)
        if result.get("ok"):
            out.append(result)
        elif result.get("skip") and result.get("reason"):
            logger.debug("[routine] %s 跳过：%s", recipe["name"], result["reason"])
    return out


class RoutineRunner:
    """后台线程：每分钟看一次配方；结果交给 UI 先预览，不直接弹系统通知"""

    def __init__(self, on_preview=None, interval: int = None, enabled: bool = None):
        self.on_preview = on_preview
        self.interval = int(interval or ROUTINE_TICK_SECONDS)
        self.enabled = ROUTINE_ENABLED if enabled is None else bool(enabled)
        self._stop = threading.Event()
        self._thread = None
        self.last_error = ""

    def start(self):
        if not self.enabled or self._thread:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="andy-routine")
        self._thread.start()
        logger.info("[routine] 已启动，每 %ss 检查一次", self.interval)

    def _loop(self):
        while not self._stop.is_set():
            try:
                for result in check_all():
                    if self.on_preview:
                        self.on_preview(result)
            except Exception as e:
                self.last_error = str(e)
                logger.warning("[routine] 检查失败: %s", e)
            self._stop.wait(self.interval)

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None


def health_check() -> bool:
    return capabilities.health_check()


if __name__ == "__main__":
    import json
    caps = [r for r in capabilities.recipes()]
    print(json.dumps([{"name": c.get("name"), "build": c.get("build"),
                       "enabled": c.get("enabled")} for c in caps],
                     ensure_ascii=False, indent=2))
    if caps:
        print(build(caps[0]).get("text", ""))
