"""
日程聚合 agenda.py

为什么单独一层：
「今天有什么安排」这类问题，答案全在本地库里（任务截止 + 提醒触发时间），
属于查表就能答的事，不该指望模型自己想起来调工具，更不该答成“我看不到、你自己去看任务列表”。
这一层把 任务 + 提醒 按 今天/明天/本周 汇成同一份口径，
工具 overview_today、上下文【今日状态】、兜底回复三处共用它，避免三处各说一套。

对外：
- scope_of(text)          从一句话里判断时间范围，认不出返回 None
- is_agenda_question(text) 是不是在问“安排/日程/今天要做什么”
- collect(scope, now)      取数据
- render(data, lang)       渲染成人话（zh / en）
- unable_claim(reply)      模型是不是在“假不会”（说自己看不到、让用户自己去查）
- missing_items(data, reply) 回复里漏了哪几条（覆盖校验）
- cover(data, reply, lang) 把漏掉的条目补在回复后面，返回 (新回复, 漏项)
"""

import re
from datetime import datetime, timedelta

from core import scheduler, tasks

SCOPES = ("today", "tomorrow", "week")

# 时间范围词：先长后短，避免“这周”被“周”这种词先吃掉
_SCOPE_WORDS = (
    ("week", ("本周", "这周", "这个星期", "这星期", "一周", "未来一周", "近一周",
              "近七天", "最近一周")),
    ("tomorrow", ("明天", "明日", "明早", "明晚", "明儿")),
    ("today", ("今天", "今日", "今早", "今晚", "今儿")),
)

# 问安排的动词/名词：光有时间词不够，得有“安排”这层意思
_AGENDA_KW = ("安排", "日程", "行程", "计划", "待办", "要做什么", "要干什么",
              "有什么事", "有啥事", "有什么要紧", "忙什么", "忙啥", "干什么",
              "要做啥", "有什么任务", "有什么要", "要做")

# 这些词说明是“让我去办/去建”，不是“问我现在有什么”
_WRITE_KW = ("提醒我", "叫我", "记下", "记住", "新建", "建个", "建一个", "加到",
             "加进", "帮我安排", "给我安排", "安排一下", "规划一下", "排一下")

_EN_AGENDA = re.compile(
    r"\b(what'?s on|whats on|my schedule|my agenda|anything today|"
    r"what do i have|what have i got|what am i doing)\b", re.I)
_EN_SCOPE = (
    ("week", re.compile(r"\b(this week|the week|week ahead)\b", re.I)),
    ("tomorrow", re.compile(r"\btomorrow\b", re.I)),
    ("today", re.compile(r"\btoday\b", re.I)),
)

# 模型“假不会”的说法：本地数据明明有，它却说自己看不到、让用户自己去查
_UNABLE_ZH = re.compile(
    r"(无法|不能|没办法|做不到|看不到|查不到|没有权限)[^。！？]{0,10}"
    r"(提供|查看|访问|知道|获取|列出|安排|日程|计划)"
    r"|(你自己|您自己)[^。！？]{0,6}(去看|去查|查看|看一下|查一下)"
    r"|(建议|请)[^。！？]{0,4}(你|您)[^。！？]{0,6}(查看|去看|自查)")
_UNABLE_EN = re.compile(
    r"\b(i can'?t|i cannot|i'?m unable|i am unable|i don'?t have access|"
    r"i do not have access|i'?m not able|i am not able)\b[^.]{0,80}"
    r"\b(provide|access|see|view|schedule|calendar|details?)\b"
    r"|\b(check|consult|refer to)\s+(your|the)\s+(task list|calendar|schedule|notes)\b",
    re.I)


def scope_of(text: str):
    """这句话在问哪个时间段；认不出返回 None（调用方再决定要不要当日程问题处理）"""
    raw = text or ""
    for scope, words in _SCOPE_WORDS:
        if any(w in raw for w in words):
            return scope
    for scope, pat in _EN_SCOPE:
        if pat.search(raw):
            return scope
    return None


def is_agenda_question(text: str) -> bool:
    """是不是在问“我这一段时间有什么安排”。

    判定 = 有时间范围词 + 有“安排/日程/要做什么”这层意思 + 不是让我去建/去改。
    """
    raw = (text or "").strip()
    if not raw or len(raw) > 60:
        return False
    if any(w in raw for w in _WRITE_KW):
        # “明天下午三点提醒我交周报”不是问安排，是让我办事
        return False
    scope = scope_of(raw)
    # 「明天呢」「那这周呢」这种追问：只有时间词，但要的仍是同一个东西
    if scope and re.fullmatch(
            r"(那|那么)?(今天|今日|明天|明日|本周|这周|这个星期|这星期)[呢啊呀]?[?？]?",
            raw.strip()):
        return True
    if not scope:
        # “我今天还有什么要紧的”这种省略了“安排”的也算
        return bool(_EN_AGENDA.search(raw))
    if any(w in raw for w in _AGENDA_KW):
        return True
    return bool(_EN_AGENDA.search(raw))


def _task_item(t: dict) -> dict:
    due = (t.get("due_at") or "")
    return {"id": t["id"], "title": t["title"], "due": due,
            "status": t.get("status_text") or t.get("status") or "",
            "domain": t.get("domain_text") or t.get("domain") or ""}


def _reminder_item(r: dict) -> dict:
    return {"id": r["id"], "content": r["content"],
            "next": r.get("next_fire_at") or ""}


def collect(scope: str = "today", now: datetime = None) -> dict:
    """汇总某个时间范围内的任务与提醒。

    - today：逾期 + 今天到期 + 进行中 + 今天触发
    - tomorrow：明天到期 + 明天触发
    - week：今天到本周日到期 + 同期触发
    """
    now = now or datetime.now()
    scope = scope if scope in SCOPES else "today"
    today = now.date()
    if scope == "today":
        start = end = today
    elif scope == "tomorrow":
        start = end = today + timedelta(days=1)
    else:
        start = today
        end = today + timedelta(days=6 - today.weekday())

    open_tasks = tasks.list_tasks(include_done=False, limit=200)
    overdue, due, doing = [], [], []
    seen = set()
    for t in open_tasks:
        d = (t.get("due_at") or "")[:10]
        item = _task_item(t)
        if d and d < today.isoformat():
            overdue.append(item)
            seen.add(t["id"])
        if d and start.isoformat() <= d <= end.isoformat() and t["id"] not in seen:
            due.append(item)
            seen.add(t["id"])
        if scope == "today" and t.get("status") == "doing" and t["id"] not in seen:
            doing.append(item)
    # 明天只看明天；今天和本周都带上逾期——逾期的事还没做，藏在范围外等于假装它不存在
    if scope == "tomorrow":
        overdue = []

    reminders = []
    for r in scheduler.list_reminders(enabled_only=True):
        nxt = (r.get("next_fire_at") or "")
        if nxt and start.isoformat() <= nxt[:10] <= end.isoformat():
            reminders.append(_reminder_item(r))

    label_zh = {"today": "今天", "tomorrow": "明天", "week": "本周"}[scope]
    label_en = {"today": "Today", "tomorrow": "Tomorrow", "week": "This week"}[scope]
    return {
        "scope": scope,
        "date": now.strftime("%Y-%m-%d"),
        "range": [start.isoformat(), end.isoformat()],
        "label_zh": label_zh,
        "label_en": label_en,
        "overdue": overdue,
        "due": due,
        "doing": doing,
        "reminders": reminders,
        "counts": {"overdue": len(overdue), "due": len(due),
                   "doing": len(doing), "reminders": len(reminders)},
    }


def _hhmm(value: str) -> str:
    """'2026-11-30 23:00:00' -> '23:00'；只有日期就原样返回日期后面的部分"""
    if not value:
        return ""
    parts = value.split(" ")
    if len(parts) >= 2 and ":" in parts[1]:
        return parts[1][:5]
    return ""


def _join_zh(items: list, limit: int = 5) -> str:
    texts = []
    for it in items[:limit]:
        hh = _hhmm(it.get("due") or it.get("next") or "")
        texts.append(f"{hh} {it.get('title') or it.get('content')}".strip())
    if len(items) > limit:
        texts.append(f"等 {len(items)} 项")
    return "；".join(texts)


def _join_en(items: list, limit: int = 5) -> str:
    texts = []
    for it in items[:limit]:
        hh = _hhmm(it.get("due") or it.get("next") or "")
        texts.append(f"{hh} {it.get('title') or it.get('content')}".strip())
    if len(items) > limit:
        texts.append(f"and {len(items)} in total")
    return "; ".join(texts)


def render(data: dict, lang: str = "zh") -> str:
    """把 collect() 的结果说成人话；没有条目时明确说“没有”，不留白"""
    if lang == "en":
        label = data["label_en"]
        lines = []
        if data["overdue"]:
            lines.append(f"- Overdue: {_join_en(data['overdue'])}")
        if data["due"]:
            lines.append(f"- Due: {_join_en(data['due'])}")
        if data["doing"]:
            lines.append(f"- In progress: {_join_en(data['doing'])}")
        if data["reminders"]:
            lines.append(f"- Reminders: {_join_en(data['reminders'])}")
        if not lines:
            return f"{label}: nothing due and no reminders."
        return f"{label}:\n" + "\n".join(lines)
    label = data["label_zh"]
    lines = []
    if data["overdue"]:
        lines.append(f"- 已逾期：{_join_zh(data['overdue'])}")
    if data["due"]:
        lines.append(f"- 到期：{_join_zh(data['due'])}")
    if data["doing"]:
        lines.append(f"- 进行中：{_join_zh(data['doing'])}")
    if data["reminders"]:
        lines.append(f"- 提醒：{_join_zh(data['reminders'])}")
    if not lines:
        return f"{label}没有到期的任务，也没有提醒。"
    return f"{label}：\n" + "\n".join(lines)


def unable_claim(reply: str) -> bool:
    """模型是不是在“假不会”：本地有数据，它却说看不到、让用户自己去看"""
    raw = reply or ""
    return bool(_UNABLE_ZH.search(raw) or _UNABLE_EN.search(raw))


# ---------------------------------------------------------------- 回复覆盖校验
#
# 为什么需要这一层：
# 模型有时会把三条里的两条说得头头是道，语气完整，用户不会怀疑，于是漏掉的那件事就真被漏了。
# 「假不会」和「空回复」都能被 4.2 接住，但“答得顺、只是少一条”接不住。
# 这里用本地 collect() 的条目逐条核对回复，缺哪条补哪条——不调模型、不重写原文。

_PUNCT = re.compile(r"[\s，。、；：！？,.;:!?\"'“”‘’（）()\[\]【】<>《》·—…\-/\\|]+")

_CATEGORY_LABEL = {
    "overdue": ("已逾期", "Overdue"),
    "due": ("到期", "Due"),
    "doing": ("进行中", "In progress"),
    "reminders": ("提醒", "Reminder"),
}


def _norm(text: str) -> str:
    """去掉空白和标点、统一小写；只用于比对，不改原条目"""
    return _PUNCT.sub("", (text or "")).lower()


def _bi_grams(text: str) -> set:
    s = _norm(text)
    if not s:
        return set()
    if len(s) <= 2:
        return {s}
    return {s[i:i + 2] for i in range(len(s) - 1)}


def mentions(text: str, reply: str) -> bool:
    """回复里有没有提到这一条。

    两级判断：先看规范化后的原文是否包含；再按二字片段命中比例判断，
    容忍“交软考报名表”→“软考报名”这类缩写，但两字以内的标题只认原文，
    避免“组会”被“开会”蒙混过关。
    """
    t = _norm(text)
    r = _norm(reply or "")
    if not t:
        return True
    if t in r:
        return True
    if len(t) <= 2:
        return False
    grams = _bi_grams(t)
    if not grams:
        return True
    hit = sum(1 for g in grams if g in r)
    threshold = 0.5 if len(t) <= 4 else 0.6
    return hit / len(grams) >= threshold


def _entries(data: dict, focus: bool = False):
    """按“已逾期 → 到期 → 进行中 → 提醒”的顺序产出条目。

    focus=True 对应“今天最要紧的”这类问法：只核对逾期与到期，不要求把进行中和提醒也念一遍。
    """
    order = ["overdue", "due"] if focus else ["overdue", "due", "doing", "reminders"]
    for cat in order:
        for it in data.get(cat) or []:
            text = it.get("title") or it.get("content") or ""
            when = it.get("due") or it.get("next") or ""
            yield cat, text, when


def missing_items(data: dict, reply: str, focus: bool = False) -> list:
    """回复里漏了哪几条；同一条（同名任务与提醒）只记一次"""
    out, seen = [], set()
    for cat, text, when in _entries(data, focus):
        key = _norm(text)
        if not key or key in seen:
            continue
        if mentions(text, reply):
            continue
        seen.add(key)
        out.append({"kind": cat, "text": text, "when": _hhmm(when)})
    return out


def cover(data: dict, reply: str, lang: str = "zh", focus: bool = False):
    """把漏掉的条目补在回复末尾，返回 (补齐后的回复, 漏项列表)。

    补齐是“追加”而非“重写”：模型已经说对的部分保持原样，用户不会看到整段被替换。
    """
    missing = missing_items(data, reply, focus=focus)
    if not missing:
        return reply, []
    en = lang == "en"
    lines = []
    for m in missing:
        label = _CATEGORY_LABEL[m["kind"]][1 if en else 0]
        prefix = f"{m['when']} " if m["when"] else ""
        sep = ": " if en else "："
        lines.append(f"- {label}{sep}{prefix}{m['text']}")
    head = "Also worth noting:" if en else "另外还有："
    text = (reply or "").rstrip()
    return (text + "\n\n" + head + "\n" + "\n".join(lines)).strip(), missing
