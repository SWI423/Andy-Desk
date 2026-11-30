"""
对话核心 brain.py
流程：用户输入 → 时间硬拦截 → 记事件/抽事实 → 组装上下文 → 流式对话（含工具循环）→ 落库
"""

import json
import re
import time
from datetime import datetime

from config import (MAX_TOOL_ROUNDS, HISTORY_LIMIT, SESSION_ID)
from console import logger
from core import memory, tools, voice, audit, llm, permissions, agenda

WEEK_TEXT = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
WEEK_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MONTH_EN = ["January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December"]


class TurnCancelled(Exception):
    """用户点了停止：保留已经流出的文字，不再继续模型/工具循环。"""


def _emit(on_event, event_type: str, **payload):
    if not on_event:
        return
    try:
        on_event({"type": event_type, **payload})
    except Exception as e:
        logger.warning("[brain] 事件发送失败: %s", e)


def _tool_summary(result: dict) -> str:
    if not isinstance(result, dict):
        return str(result)[:120]
    if result.get("error"):
        return str(result["error"])[:160]
    for key in ("message", "reply", "text", "note"):
        if result.get(key):
            return str(result[key])[:160]
    return "完成" if result.get("ok", True) is not False else "失败"



def _client():
    """兼容旧调用：拿当前 provider 的 OpenAI 客户端"""
    return llm.client()


def current_time_text() -> str:
    now = datetime.now()
    return f"现在是 {now.year}年{now.month}月{now.day}日 {WEEK_TEXT[now.weekday()]} {now.strftime('%H:%M')}"


# 基本问答校准：日期/星期/时间这种“查表就能答”的问题，不交给模型猜
_WEEKDAY_SET = {"今天星期几", "今天周几", "今天星期几呀", "今天周几呀",
                "现在星期几", "现在是星期几", "当前星期几", "星期几",
                "今天是什么日子", "今天是星期几"}
_DATE_SET = {"今天几号", "今天多少号", "今天日期", "今天的日期",
             "今天几月几号", "现在几号", "现在是几号", "现在日期",
             "当前日期", "今天是几号"}
_TIME_SET = {"现在几点", "现在几点钟", "现在时间", "当前时间",
             "现在是什么时间", "几点", "几点了", "时间",
             "现在是几点", "现在是几点钟", "现在几点了", "现在是几点了"}
_BASIC_BLOCK = ("提醒", "叫我", "闹钟", "安排", "记下", "记住", "明天",
                "昨天", "后天", "下周", "上周", "周末")
_EN_WEEKDAY_SET = {"whatdayisit", "whatdayistoday", "whatdayisittoday",
                   "whichdayisit", "whatdayisitnow", "whatday"}
_EN_DATE_SET = {"whatdateisit", "whatisthedate", "whatdatetoday",
                "whatistodaysdate", "todaysdate", "whatdate",
                "whatistodaydate", "whatsthedatetoday", "whatstodaysdate"}
_EN_TIME_SET = {"whattimeisit", "whatisthetime", "currenttime",
                "whattimeisitnow", "timeisit", "whatsthetime",
                "whattimeisitnow"}
_EN_BASIC_BLOCK = ("remind", "tomorrow", "yesterday", "schedule", "meeting",
                   "alarm", "appointment", "plan", "deadline")
_CJK = re.compile(r"[\u4e00-\u9fff]")

_FULL_TIME = re.compile(
    r"(现在是|今天是|当前是)\s*(\d{4})年(\d{1,2})月(\d{1,2})日"
    r"\s*(星期[一二三四五六日天])(?:\s*(\d{1,2}:\d{2}))?")
_WEEK_ONLY = re.compile(r"今天(是)?(星期[一二三四五六日天])")
_EN_WEEK_ONLY = re.compile(
    r"\b(Today is|It is)\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\b"
    r"(?=\s*[.!?]|$)", re.I)
_EN_FULL_TIME = re.compile(
    r"\b(Today is|It is|Now is)\s+"
    r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+"
    r"(?:([A-Za-z]+)\s+(\d{1,2}),\s+(\d{4})|"
    r"(\d{1,2})\s+([A-Za-z]+)\s+(\d{4}))"
    r"(?:\s+at\s+(\d{1,2}:\d{2}))?", re.I)
_CONDITIONAL = ("如果", "假如", "假设", "要是", "若", "不是", "并非", "除非")
_EN_CONDITIONAL = ("if ", "suppose", "assuming", "unless", "not ")


def _is_conditional(text: str, start: int) -> bool:
    return any(k in text[max(0, start - 6):start] for k in _CONDITIONAL)


def _reply_lang(mode: str, text: str) -> str:
    if mode.startswith("en-"):
        return "en"
    if mode.startswith("zh-"):
        return "zh"
    return "zh" if _CJK.search(text or "") else "en"


def _en_date_text(now, mode: str) -> str:
    day, month, year = now.day, MONTH_EN[now.month - 1], now.year
    if mode in ("en-GB", "en-HK"):
        return f"{WEEK_EN[now.weekday()]}, {day} {month} {year}"
    return f"{WEEK_EN[now.weekday()]}, {month} {day}, {year}"


def answer_basic_query(text: str, now=None, mode: str = None):
    """只处理短句里的日期/星期/时间；返回 None 表示交给正常对话"""
    raw = text or ""
    norm = re.sub(r"[？?。！!，,、\s'’]", "", raw)
    if not norm:
        return None
    mode = mode or voice.current_language_mode()
    lang = _reply_lang(mode, raw)
    low = norm.lower()
    if len(norm) > 40:
        return None
    if any(k in norm for k in _BASIC_BLOCK):
        return None
    if any(k in low for k in _EN_BASIC_BLOCK):
        return None
    cn_match = (norm in _WEEKDAY_SET or norm in _DATE_SET or norm in _TIME_SET)
    en_match = (low in _EN_WEEKDAY_SET or low in _EN_DATE_SET
                or low in _EN_TIME_SET)
    if not (cn_match or en_match):
        return None

    now = now or datetime.now()
    if lang == "en":
        date_text = _en_date_text(now, mode)
        time_text = now.strftime("%H:%M")
        if low in _EN_TIME_SET or norm in _TIME_SET:
            return f"It is {time_text} on {date_text}."
        return f"Today is {date_text}."
    week = WEEK_TEXT[now.weekday()]
    date_text = f"{now.year}年{now.month}月{now.day}日"
    if norm in _TIME_SET or low in _EN_TIME_SET:
        now_word = "現在" if mode == "zh-TW" else "现在"
        return f"{now_word}是 {date_text} {week} {now.strftime('%H:%M')}。"
    return f"今天是 {date_text}，{week}。"


def _is_en_conditional(text: str, start: int) -> bool:
    return any(k in text[max(0, start - 10):start].lower()
               for k in _EN_CONDITIONAL)


def calibrate_reply_time(reply: str, now=None) -> str:
    """模型偶尔会无视注入的时间；把带今天日期的错误星期/时间改回来"""
    text = reply or ""
    now = now or datetime.now()

    def full_repl(m):
        if _is_conditional(text, m.start()):
            return m.group(0)
        try:
            dt = datetime(int(m.group(2)), int(m.group(3)), int(m.group(4)))
        except ValueError:
            return m.group(0)
        week = WEEK_TEXT[dt.weekday()]
        tail_time = f" {now.strftime('%H:%M')}" if (
            m.group(6) and dt.date() == now.date()) else (
            f" {m.group(6)}" if m.group(6) else "")
        return (f"{m.group(1)} {dt.year}年{dt.month}月{dt.day}日 "
                f"{week}{tail_time}")

    def week_repl(m):
        if _is_conditional(text, m.start()):
            return m.group(0)
        return f"今天{m.group(1) or ''}{WEEK_TEXT[now.weekday()]}"

    def en_full_repl(m):
        if _is_en_conditional(text, m.start()):
            return m.group(0)
        month_s = m.group(3) or m.group(7)
        day = int(m.group(4) or m.group(6))
        year = int(m.group(5) or m.group(8))
        month = {name.lower(): idx + 1 for idx, name in enumerate(MONTH_EN)}.get(
            month_s.lower())
        if not month:
            return m.group(0)
        try:
            dt = datetime(year, month, day)
        except ValueError:
            return m.group(0)
        weekday = WEEK_EN[dt.weekday()]
        time_s = m.group(9)
        tail = ""
        if time_s:
            tail = (f" at {now.strftime('%H:%M')}"
                    if dt.date() == now.date() else f" at {time_s}")
        if m.group(3):
            date_part = f"{MONTH_EN[month - 1]} {day}, {year}"
        else:
            date_part = f"{day} {MONTH_EN[month - 1]} {year}"
        return f"{m.group(1)} {weekday}, {date_part}{tail}"

    def en_week_repl(m):
        if _is_en_conditional(text, m.start()):
            return m.group(0)
        return f"{m.group(1)} {WEEK_EN[now.weekday()]}"

    new = _FULL_TIME.sub(full_repl, text)
    new = _WEEK_ONLY.sub(week_repl, new)
    new = _EN_FULL_TIME.sub(en_full_repl, new)
    new = _EN_WEEK_ONLY.sub(en_week_repl, new)
    if new != text:
        logger.info("[brain] 校准时间表述：%s -> %s", text[:60], new[:60])
    return new


# ---------- 时间硬拦截 ----------

_REMINDER_KW = ["提醒我", "叫我", "别忘了", "定时"]
# 只认"钟点"，不认日期：光说"明天"没法定提醒，必须追问几点
_CLOCK_PAT = re.compile(
    r"(\d{1,2}\s*[:：]\s*\d{2}|\d{1,2}\s*[点時时]|[一二三四五六七八九十两]\s*[点時时]|"
    r"半\s*[个小]?时|一刻|整点)")
_DESKTOP_APP_WORDS = re.compile(
    r"(记事本|计算器|资源管理器|画图|命令行|浏览器|edge|chrome|vscode|代码编辑器|任务管理器)",
    re.I)


def needs_time_clarify(text: str) -> bool:
    """
    说了要提醒但没给钟点 -> 只问一句，不调模型
    注意：只给"明天/下周"这类日期也算没给时间，模型很容易自己编个 09:00
    """
    return any(k in text for k in _REMINDER_KW) and not _CLOCK_PAT.search(text)


# ---------- 动作意图与"假报喜"拦截 ----------

# 这些说法说明模型在宣称已经落库，必须真有成功的写工具，否则就是骗用户
_CLAIM_PAT = re.compile(
    r"已(经)?(设置|设好|记下|记好|记住|记录|创建|新建|添加|加入|标记|更新|改成|完成|安排|删除|取消|存|办|弄|搞)"
    r"|(设置|记下|记好|记住|记录|创建|新建|添加|加入|标记|更新|改|完成|安排|删除|取消|存|办|弄|搞定)了")
# 英文回复同样要拦“嘴上说做了”：只认过去式/完成态，避免把“I can ...”误判
_CLAIM_PAT_EN = re.compile(
    r"\b(deleted|removed|created|updated|added|saved|scheduled)\b", re.I)
# 未来式承诺：没命中“已…”也可能是在说“我会每天叫你”，同样要求真落库
_PROMISE_PAT = re.compile(
    r"(会|每天|以后|到时|到时候|明早|明天)[^。！？]{0,12}(叫你|喊你|提醒你|通知你|设好闹钟|定好闹钟)"
    r"|(叫你|喊你)[^。！？]{0,6}(起床|起来)")
_NEGATIVE_PAT = re.compile(
    r"不会|没法|不能|做不到|没记|没设|失败|"
    r"\b(haven'?t|hasn'?t|didn'?t|cannot|can'?t|unable|failed)\b", re.I)
_WRITE_TOOLS = {"task_create", "task_update", "task_breakdown",
                "memory_save", "reminder_create", "reminder_delete",
                "desktop_open", "desktop_screenshot", "desktop_click"}

# “今天最要紧的”只要求列逾期与到期，不必把进行中、提醒也念一遍
_AGENDA_FOCUS_PAT = re.compile(r"要紧|紧急|最重要|最急|优先处理|先做哪")


def _mentions_reminder_content(text: str) -> bool:
    """句子里有没有点到某条真实提醒（用户常省略“提醒”二字，直接说“删掉交电费”）"""
    t = text or ""
    try:
        from core import scheduler
        rows = scheduler.list_reminders(enabled_only=False)
    except Exception:
        return False
    for r in rows:
        content = str(r.get("content") or "").strip()
        if content and content in t:
            return True
        if re.search(rf"#?\b{int(r['id'])}\b", t):
            return True
    return False


def force_tool_for(text: str):
    """意图很明确时直接锁定工具名，避免模型自作主张换成闲聊"""
    t = text or ""
    if any(k in t for k in _REMINDER_KW) and _CLOCK_PAT.search(t):
        return "reminder_create"
    # 提醒的删除/查看必须真调工具，不能只靠模型自由发挥。
    # 注意：用户常省略“提醒”二字（“删掉交电费”），命中真实提醒内容也算。
    if any(k in t for k in _DELETE_KW) and ("提醒" in t or _mentions_reminder_content(t)):
        return "reminder_delete"
    if "提醒" in t and any(k in t for k in ("哪些", "看看", "列出", "还有", "查一下", "查看")):
        return "reminder_list"
    # 问“今天/明天/本周有什么安排”时锁定概览工具：
    # 这类问题数据全在本地，模型是否想起调工具不可控，不锁就会退化成“你自己去看任务列表”
    if agenda.is_agenda_question(t):
        return "overview_today"
    if any(k in t for k in ("做完了", "完成了", "开始了", "做到一半", "进度", "取消")):
        return "task_update"
    if any(k in t for k in ("怎么样了", "进展", "到哪了", "完成了没", "做完了没")):
        return "task_list"
    # 明确说打开某个白名单应用时才锁定；避免把“打开网页”误判成本机应用
    if any(k in t for k in ("打开", "启动")) and _DESKTOP_APP_WORDS.search(t):
        return "desktop_open"
    # 建任务不做强制：模型自己排 due/domain 更稳，出错由"假报喜"兜底
    if any(k in t for k in ("过敏", "喜欢", "讨厌", "习惯", "偏好", "我叫", "我的名字")):
        return None
    return None


def looks_like_write(text: str) -> bool:
    """用户这句话是不是要求落库（决定首轮是否强制模型调工具）"""
    return force_tool_for(text) is not None


# ---------- 删除提醒但没给目标：先列出来问一句，不交给模型自由发挥 ----------

_DELETE_KW = ("删", "清空", "清理", "去掉", "取消")
_ALL_TARGET_KW = ("全部", "所有", "都删", "全删", "一条不留", "清空", "全都")


def reminder_delete_needs_target(text: str):
    """要删提醒、但没说是哪条 -> 返回候选；有明确目标（提到内容/编号/全部）返回 None。

    为什么在本地判：这类句子（“删除提醒的内容”）没有目标，模型拿到
    reminder_delete 的 schema 只会把参数名念给用户听（“用 reminder_id 或 content”），
    既没办事又漏了内部字段名。缺目标时正确动作是列出候选问一句。
    """
    t = (text or "").strip()
    if "提醒" not in t or not any(k in t for k in _DELETE_KW):
        return None
    if any(k in t for k in _ALL_TARGET_KW):
        return None
    try:
        from core import scheduler
        rows = scheduler.list_reminders(enabled_only=False)
    except Exception as e:
        logger.warning("[brain] 读取提醒失败: %s", e)
        return None
    if not rows:
        return None
    for r in rows:
        content = str(r.get("content") or "").strip()
        if content and content in t:
            return None
        if re.search(rf"#?\b{int(r['id'])}\b", t):
            return None
    return rows


def reminder_pick_reply(rows: list, lang: str = "zh") -> str:
    """把“删哪条”问清楚，顺手把现有提醒念出来"""
    lines = []
    for r in rows[:6]:
        nxt = (r.get("next_fire_at") or "").strip()
        when = ""
        if nxt:
            date_part, _, time_part = nxt.partition(" ")
            short = date_part[5:] if len(date_part) >= 10 else date_part
            when = f"{short} {time_part[:5]}".strip()
        rule = str(r.get("rule_desc") or "")
        extra = f"，{rule}" if rule.startswith(("每天", "每周", "每月")) else ""
        if not r.get("enabled"):
            extra += "，已停用"
        text = r["content"]
        lines.append(f"- {text}（{when}{extra}）" if when else f"- {text}{extra}")
    if lang == "en":
        head = f"Which one should I delete? You have {len(rows)} reminder(s):"
        tail = "Tell me the one to delete, or say \"delete all\"."
    else:
        head = f"要删哪一条？现在有 {len(rows)} 条提醒："
        tail = "告诉我删哪条，或者说「全删」。"
    return "\n".join([head] + lines + [tail])


def claims_done(reply: str) -> bool:
    reply = reply or ""
    if reply.strip().endswith(("？", "?")) or _NEGATIVE_PAT.search(reply):
        return False
    return bool(_CLAIM_PAT.search(reply) or _CLAIM_PAT_EN.search(reply)
                or _PROMISE_PAT.search(reply))


def _has_write_success(results: list) -> bool:
    return any(r["name"] in _WRITE_TOOLS and r["result"].get("ok") is True
               for r in results)


# ---------- 模型调用 ----------

def _stream_once(messages: list, on_chunk=None, tool_choice="auto",
                 on_event=None, emit_delta=True, should_stop=None):
    """
    一次流式调用
    返回 (文本, 工具调用列表[{id,name,arguments}])
    tool_choice="required" 用于动作意图明确的场景，避免模型只说不做
    """
    if should_stop and should_stop():
        raise TurnCancelled()
    kwargs = dict(
        messages=messages,
        tools=tools.get_tools(),
        tool_choice=tool_choice,
        stream=True,
        temperature=0.5,
    )
    try:
        stream = _client().chat.completions.create(model=llm.model_name(), **kwargs)
    except Exception as e:
        llm.note_error(e)
        # 在线模型连不上时切本地兜底（LLM_FALLBACK=ollama），只重试一次
        if not llm.switch_to_fallback():
            raise
        stream = _client().chat.completions.create(model=llm.model_name(), **kwargs)
    content_parts, calls = [], {}
    for chunk in stream:
        if should_stop and should_stop():
            try:
                stream.close()
            except Exception:
                pass
            raise TurnCancelled()
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if delta is None:
            continue
        if getattr(delta, "content", None):
            content_parts.append(delta.content)
            if on_chunk:
                try:
                    on_chunk(delta.content)
                except Exception:
                    pass
            if emit_delta:
                _emit(on_event, "text_delta", text=delta.content)
        for tc in (getattr(delta, "tool_calls", None) or []):
            entry = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
            if tc.id:
                entry["id"] = tc.id
            fn = getattr(tc, "function", None)
            if fn is not None:
                if fn.name:
                    entry["name"] = fn.name          # 名称不拼接，避免重复
                if fn.arguments:
                    entry["arguments"] += fn.arguments
    return "".join(content_parts), [calls[i] for i in sorted(calls)]


def _assistant_tool_msg(content: str, calls: list) -> dict:
    return {
        "role": "assistant",
        "content": content or None,
        "tool_calls": [
            {"id": c["id"] or f"call_{i}", "type": "function",
             "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
            for i, c in enumerate(calls)
        ],
    }


def _parse_args(raw: str) -> dict:
    if not raw or not raw.strip():
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except json.JSONDecodeError:
        logger.warning("[brain] 工具参数不是合法 JSON: %s", raw[:200])
        return {}


# ---------- 主入口 ----------

def ask_baymax(user_input: str, on_chunk=None, session_id: str = SESSION_ID,
               on_event=None, should_stop=None, turn_id: str = "") -> dict:
    """
    Andy对话主入口
    返回 {"reply", "tools_called", "tool_results", "context_meta", "error", "cancelled"}
    on_event 接收 text_delta/tool_start/approval_request/tool_result/done/error；
    桌面和 CLI 只消费事件，不再各自解析返回值。
    turn_id 只用于审计与轨迹关联，可留空。
    """
    text = (user_input or "").strip()
    user_name = ""
    try:
        from core.profile import get_user_name
        user_name = get_user_name() or ""
    except Exception:
        pass
    ctx = {"text": "", "stats": {}}
    if not text:
        reply = "我在，想让我帮你安排点什么？"
        _emit(on_event, "done", reply=reply, tools_called=[], tool_results=[],
              context_meta={}, context_preview="", error=None, cancelled=False)
        return {"reply": reply, "tools_called": [], "error": None,
                "cancelled": False}

    # 1. 时间硬拦截（省一次模型调用，也避免模型瞎猜时间）
    if needs_time_clarify(text):
        reply = "几点提醒你？给我一个具体时间，比如「明早 8 点」或「11月28日 19:00」。"
        memory.log_event("user", text)
        memory.log_event("assistant", reply)
        _emit(on_event, "done", reply=reply, tools_called=[], tool_results=[],
              context_meta={"intercepted": True}, context_preview="",
              error=None, cancelled=False)
        return {"reply": reply, "tools_called": [],
                "context_meta": {"intercepted": True}, "error": None,
                "cancelled": False}

    # 1.1 基本问答硬拦截：日期/星期/几点直接查本机时钟，模型经常答错
    basic = answer_basic_query(text)
    if basic:
        memory.log_event("user", text)
        memory.log_event("assistant", basic)
        _emit(on_event, "done", reply=basic, tools_called=[], tool_results=[],
              context_meta={"intercepted": "basic_time"}, context_preview="",
              error=None, cancelled=False)
        return {"reply": basic, "tools_called": [],
                "context_meta": {"intercepted": "basic_time"}, "error": None,
                "cancelled": False}

    # 1.2 删除提醒但没说是哪条：本地列出候选问一句。
    # 交给模型只会让它把 reminder_id/content 这些参数名念给用户，事也没办。
    pending_delete = reminder_delete_needs_target(text)
    if pending_delete:
        reply = reminder_pick_reply(
            pending_delete, _reply_lang(voice.current_language_mode(), text))
        memory.log_event("user", text)
        memory.log_event("assistant", reply)
        _emit(on_event, "done", reply=reply, tools_called=[], tool_results=[],
              context_meta={"intercepted": "reminder_delete_target"},
              context_preview="", error=None, cancelled=False)
        return {"reply": reply, "tools_called": [], "tool_results": [],
                "context_meta": {"intercepted": "reminder_delete_target"},
                "error": None, "cancelled": False}

    # 2. 先取历史（避免把本轮输入重复注入），再落用户事件 + 规则抽事实
    history = memory.recent_events(limit=HISTORY_LIMIT * 2, session_id=session_id)
    ctx = memory.build_context(text)
    uid = memory.log_event("user", text)
    fact_written = False
    try:
        fact_written = bool(memory.extract_facts(text, source_event_id=uid))
    except Exception as e:
        logger.warning("[brain] 事实抽取失败: %s", e)
    # 后台给老事件补向量，不阻塞本轮对话
    memory.kick_backfill()

    # 3. 组装消息：稳定前缀 → 动态上下文 → 最近原文 → 当前输入
    from prompts import build_system_prompt, language_instruction
    lang_note = language_instruction(voice.current_language_mode())
    system_base = build_system_prompt()
    try:
        from core import capabilities
        skill_note = capabilities.skill_catalog()
        if skill_note:
            system_base += "\n\n" + skill_note
    except Exception as e:
        logger.warning("[brain] 技能包目录加载失败: %s", e)
    # 日程类问题：先在本地把对应时间段的数据取出来。
    # today 的明细已由 build_context 注入；tomorrow/week 需要单独补一块，模型才有话可说。
    agenda_scope = agenda.scope_of(text) if agenda.is_agenda_question(text) else None
    reply_lang = _reply_lang(voice.current_language_mode(), text)
    agenda_block = ""
    if agenda_scope and agenda_scope != "today":
        agenda_block = "【本轮日程数据】\n" + agenda.render(
            agenda.collect(agenda_scope), reply_lang)
    if lang_note:
        system_base += "\n\n" + lang_note
    dynamic = "\n\n".join(p for p in [current_time_text(), agenda_block, ctx["text"]] if p)

    messages = [
        {"role": "system", "content": system_base},
        {"role": "system", "content": dynamic},
    ]
    for ev in history:
        if ev["content"].strip():
            messages.append({"role": ev["role"], "content": ev["content"]})
    # 历史里全是中文时，模型容易跟着中文走；在用户这句前再压一次语种
    if lang_note:
        messages.append({"role": "system", "content": lang_note})
    # 中文提问 + 强制英文时，历史的中文惯性很强；在用户句尾再给一条短约束
    prompt_text = text
    mode_now = voice.current_language_mode()
    if mode_now.startswith("en-") and re.search(r"[\u4e00-\u9fff]", text):
        prompt_text = f"{text}\n\n[Reply in English only. Do not answer in Chinese.]"
    elif mode_now == "zh-TW":
        prompt_text = f"{text}\n\n[請用繁體中文（台灣用語）回答，不要使用簡體字。]"
    messages.append({"role": "user", "content": prompt_text})

    # 4. 工具循环
    called, results, reply, err = [], [], "", None
    cancelled = False
    executed = {}                 # 同一轮里重复调用同工具同参数，直接复用结果
    force_name = force_tool_for(text)
    # 只有写类工具才按“动作意图”处理；查日程/查清单是只读，仍要正常流式输出
    write_intent = bool(force_name) and force_name in _WRITE_TOOLS
    # 只有本轮要求写入时，才检查"声称已办好"；查询类回复里出现"已经设置"不算
    expect_write = write_intent or any(k in text for k in ("记住", "记一下", "记下", "帮我记"))
    # 动作意图明确时首轮锁定工具；同时不流式输出，避免"先报喜后纠正"
    stream_cb = None if write_intent else on_chunk

    def first_choice():
        if force_name:
            return {"type": "function", "function": {"name": force_name}}
        return "auto"

    def run_calls(calls):
        """执行一批工具调用，返回 (是否全是重复调用)"""
        dup = 0
        for idx, c in enumerate(calls):
            name = c["name"]
            if not name:
                continue
            args = _parse_args(c["arguments"])
            sig = (name, json.dumps(args, ensure_ascii=False, sort_keys=True))
            _emit(on_event, "tool_start", name=name, args=args)
            if sig in executed:
                # 模型陷入"再调一次"的循环：不重复执行写操作，把上次结果回给它
                dup += 1
                result = dict(executed[sig], note="这步刚才已经执行过，结果同上")
                messages.append({
                    "role": "tool",
                    "tool_call_id": c["id"] or f"call_{idx}",
                    "content": json.dumps(result, ensure_ascii=False),
                })
                logger.info("[tool] %s 重复调用已跳过", name)
                _emit(on_event, "tool_result", name=name, ok=True,
                      summary="重复调用，已跳过", error="")
                audit.record(name, tools.permission_of(name), args, decision="dup",
                             executed=False, ok=True, turn_id=turn_id, user=user_name,
                             source="agent")
                continue

            # 权限闸门：read 放行；写/执行/联网按策略确认；拒绝就不执行
            permission = tools.permission_of(name)
            _emit(on_event, "approval_request", name=name, args=args,
                  permission=permission, level_label=permissions.label(permission))
            gate = permissions.request(name, permission, args, source="agent")
            started = time.perf_counter()
            if not gate["allowed"]:
                result = {"ok": False, "error": f"未执行：{gate['reason']}"}
                results.append({"name": name, "args": args, "result": result})
                _emit(on_event, "tool_result", name=name, ok=False,
                      summary=gate["reason"], error=gate["reason"])
                audit.record(name, permission, args, decision=gate["decision"],
                             executed=False, ok=False, error=gate["reason"],
                             turn_id=turn_id, user=user_name, source="agent")
                messages.append({
                    "role": "tool",
                    "tool_call_id": c["id"] or f"call_{idx}",
                    "content": json.dumps(result, ensure_ascii=False),
                })
                continue

            result = tools.call_tool(name, args, preapproved=True)
            elapsed = int((time.perf_counter() - started) * 1000)
            if result.get("ok", True) is not False:
                executed[sig] = result      # 只缓存成功结果；失败允许重试
            called.append(name)
            results.append({"name": name, "args": args, "result": result})
            logger.info("[tool] %s %s -> %s（%sms）", name, args, result.get("ok"), elapsed)
            _emit(on_event, "tool_result", name=name,
                  ok=result.get("ok", True) is not False,
                  summary=_tool_summary(result), error=result.get("error", ""))
            audit.record(name, permission, args, decision=gate["decision"], executed=True,
                         ok=result.get("ok", True) is not False,
                         error=result.get("error", ""), duration_ms=elapsed,
                         turn_id=turn_id, user=user_name, source="agent")
            messages.append({
                "role": "tool",
                "tool_call_id": c["id"] or f"call_{idx}",
                "content": json.dumps(result, ensure_ascii=False),
            })
        return dup > 0 and dup == len([c for c in calls if c["name"]])

    try:
        for rnd in range(MAX_TOOL_ROUNDS):
            choice = first_choice() if rnd == 0 else "auto"
            content, calls = _stream_once(
                messages, on_chunk=stream_cb, tool_choice=choice,
                on_event=on_event, emit_delta=not write_intent,
                should_stop=should_stop)
            logger.info("[brain] round=%s choice=%s calls=%s content_len=%s",
                        rnd, choice, [c["name"] for c in calls], len(content or ""))
            if not calls:
                reply = content
                break

            messages.append(_assistant_tool_msg(content, calls))
            all_dup = run_calls(calls)
            if all_dup:
                reply = "这步我刚才已经做过了，结果在上面；还有别的要安排的吗？"
                break
        else:
            # 循环用尽仍有工具调用
            reply = "我先按你说的办了几步，剩下的我们下一句继续。"

        # 4.1 假报喜拦截：回复说"已办好"但没有任何成功的写操作 -> 丢历史重试
        # 提醒意图被锁了工具却零调用，即使回复只是"每天8:30叫你"这种承诺，也算没落地
        forced_no_call = (force_name in _WRITE_TOOLS and not results
                          and not (reply or "").strip().endswith(("？", "?")))
        if (expect_write and (claims_done(reply) or forced_no_call)
                and not (_has_write_success(results) or fact_written)):
            logger.warning("[brain] 检测到未落库就宣称完成，去历史重试：%s", reply[:80])
            # 多轮历史会把模型带偏；只留稳定前缀 + 当前时间/上下文 + 这一句
            retry_tail = [{"role": "user", "content": prompt_text}]
            if lang_note:
                retry_tail.insert(0, {"role": "system", "content": lang_note})
            messages = [m for m in messages[:2]] + [{
                "role": "system",
                "content": ("这一轮你还没有调用任何工具。必须真实调用合适的工具把事办成；"
                            "缺少信息就说明缺什么并提问，不准再说“已设置/已记下/已完成”。"),
            }] + retry_tail
            for i in range(2):
                content, calls = _stream_once(
                    messages, on_chunk=None, on_event=on_event,
                    emit_delta=False, should_stop=should_stop,
                    tool_choice=(first_choice() if i == 0 else "auto")
                    if force_name else "required")
                if not calls:
                    reply = content
                    break
                messages.append(_assistant_tool_msg(content, calls))
                if run_calls(calls):
                    reply = "这一步刚才已经办过了，结果在上一条里。"
                    break
            if expect_write and claims_done(reply) and not (_has_write_success(results) or fact_written):
                reply = ("抱歉，刚才那条我只是嘴上说办好了，实际没写进系统。"
                         "你再说一次，我马上用工具真正办。")

    except TurnCancelled:
        cancelled = True
        logger.info("[brain] 用户停止本轮生成")
    except Exception as e:
        logger.error("[brain] 模型调用失败: %s", e)
        err = str(e)
        _emit(on_event, "error", kind=type(e).__name__, message=str(e))
        reply = f"我这边连模型出了点问题（{type(e).__name__}）。本地任务和提醒功能还能用，稍后再试一次对话。"

    # 4.2 “假不会”兜底：本地数据明明有，模型却说看不到、让用户自己去看任务列表。
    # 日程数据是本地查表，不该因为模型一句话就让用户自己去翻界面对账。
    if agenda_scope and not cancelled and (agenda.unable_claim(reply)
                                           or not (reply or "").strip()):
        data = agenda.collect(agenda_scope)
        reply = agenda.render(data, reply_lang)
        logger.warning("[brain] 日程问题答成“看不到”，改用本地汇总：%s", data["counts"])

    # 4.3 锁定删除工具却一次都没调：不要让模型把参数名念给用户，直接列出候选问一句
    if force_name == "reminder_delete" and not called and not cancelled:
        try:
            from core import scheduler
            rows = scheduler.list_reminders(enabled_only=False)
        except Exception:
            rows = []
        if rows:
            reply = reminder_pick_reply(rows, reply_lang)
            logger.warning("[brain] 删除提醒但没调工具，改用本地候选清单")

    # 4.4 覆盖校验：日程问题本地有 N 条，回复里只说了其中几条 -> 缺哪条补哪条。
    # 只做“漏项”核对，不判断时间说错、类型说错、编造条目；不调模型，原文不动。
    if agenda_scope and not cancelled and (reply or "").strip():
        try:
            focus = bool(_AGENDA_FOCUS_PAT.search(text))
            data = agenda.collect(agenda_scope)
            reply, missing = agenda.cover(data, reply, reply_lang, focus=focus)
            if missing:
                logger.warning("[brain] 日程回复漏 %d 条，已补齐：%s",
                               len(missing), [m["text"] for m in missing])
        except Exception as e:
            logger.warning("[brain] 回复覆盖校验失败: %s", e)

    if cancelled:
        result = {
            "reply": "",
            "tools_called": called,
            "tool_results": results,
            "context_meta": ctx["stats"],
            "context_preview": ctx["text"][:300],
            "error": None,
            "cancelled": True,
        }
        _emit(on_event, "done", **result)
        return result

    reply = (reply or "").strip() or "嗯，我在。"
    reply = calibrate_reply_time(reply)
    memory.log_event("assistant", reply)
    try:
        memory.consolidate_if_due()
    except Exception as e:
        logger.warning("[brain] 记忆合并失败: %s", e)
    result = {
        "reply": reply,
        "tools_called": called,
        "tool_results": results,
        "context_meta": ctx["stats"],
        "context_preview": ctx["text"][:300],
        "error": err,
        "cancelled": False,
    }
    _emit(on_event, "done", **result)
    return result


# 兼容旧名字
ask = ask_baymax


def health_check() -> bool:
    # Key 未填不算模块坏，只算“还没配置”；真正调用时会给出明确报错
    return llm.health_check() and tools.health_check() and bool(tools.TOOLS)
