"""
工具层 tools.py
Function Calling 的工具契约（OpenAI 兼容格式）+ 注册表
新增能力 = 这里加一个 schema + 一个函数，不改对话核心 => 扩展性落点
"""

import json

from core import tasks, scheduler, memory, review
from core import browser, capabilities, desktop_ops, routine

# ---------------- 工具说明书 ----------------

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "task_create",
            "description": "新建一条任务。用户说「帮我记一下/安排/要做……」时调用。必须判断属于学习、工作还是生活。",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "任务标题，简短明确"},
                    "domain": {"type": "string", "enum": ["study", "work", "life"],
                               "description": "领域：study=学习，work=工作，life=生活"},
                    "priority": {"type": "integer", "enum": [1, 2, 3],
                                 "description": "1=高 2=中 3=低，默认 2"},
                    "due_at": {"type": "string",
                               "description": "截止时间，格式 YYYY-MM-DD HH:MM 或 YYYY-MM-DD，没有就不填"},
                    "notes": {"type": "string", "description": "补充说明，可省略"},
                },
                "required": ["title", "domain"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "task_list",
            "description": "查询任务列表。用户问「我今天要做什么/学习上有什么/进度怎样」时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "domain": {"type": "string", "enum": ["study", "work", "life", "all"],
                               "description": "领域，all 表示全部"},
                    "status": {"type": "string", "enum": ["todo", "doing", "done", "all"],
                               "description": "状态，all 表示全部"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "task_update",
            "description": ("更新任务状态或进度。用户说「做完了/开始了/推到 70%」时调用。"
                            "优先使用上下文里给出的任务编号；没有编号就传 title 让系统按标题匹配，"
                            "绝对不要编造 task_id。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer",
                                "description": "任务编号（上下文「未完成任务」里有）；不知道就留空"},
                    "title": {"type": "string", "description": "任务标题，用于按标题定位"},
                    "status": {"type": "string", "enum": ["todo", "doing", "done"],
                               "description": "新状态"},
                    "progress": {"type": "integer", "description": "进度 0-100"},
                    "due_at": {"type": "string", "description": "新的截止时间，格式 YYYY-MM-DD HH:MM"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "task_breakdown",
            "description": "把一个任务拆成若干子步骤。用户说「帮我拆一下/分步骤」时调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "task_id": {"type": "integer", "description": "要拆分的父任务 id"},
                    "steps": {"type": "array", "items": {"type": "string"},
                              "description": "3-6 个可执行的小步骤"},
                },
                "required": ["task_id", "steps"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reminder_create",
            "description": "设置定时提醒。用户说「几点提醒我/每天叫我/别忘了」时调用。时间必须换算成绝对格式。",
            "parameters": {
                "type": "object",
                "properties": {
                    "content": {"type": "string", "description": "提醒内容"},
                    "rule_type": {"type": "string", "enum": ["once", "daily", "weekly"],
                                  "description": "once=一次性 daily=每天 weekly=每周"},
                    "rule_expr": {"type": "string",
                                  "description": "once: 'YYYY-MM-DD HH:MM'；daily: 'HH:MM'；weekly: '周几 HH:MM'（周几用 1-7，1=周一）"},
                    "task_id": {"type": "integer", "description": "关联任务 id，可省略"},
                },
                "required": ["content", "rule_type", "rule_expr"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reminder_list",
            "description": ("查看提醒清单（默认含已停用）。用户问「我设了哪些提醒/还有哪些提醒」时调用；"
                            "删除前先用它确认 id，避免删错。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "include_disabled": {"type": "boolean",
                                         "description": "是否包含已停用的提醒，默认 true"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reminder_delete",
            "description": ("删除提醒。用户说「删掉某个提醒/把提醒都删了」时调用。"
                            "按 id 或内容删除；内容匹配到多条时不要猜，返回候选让用户选；"
                            "只有用户明确说「全部/所有」才用 all=true。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "reminder_id": {"type": "integer",
                                    "description": "提醒 id，从 reminder_list 取"},
                    "content": {"type": "string",
                                "description": "提醒内容，精确匹配优先，其次包含匹配"},
                    "all": {"type": "boolean",
                            "description": "true=删除全部提醒（含停用）；仅限用户明确要求全部删除"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "overview_today",
            "description": "查某个时间段的完整安排：任务（逾期/到期/进行中）+ 提醒（内容与触发时间）。"
                           "用户问「今天有什么安排 / 今天还有什么要紧的 / 明天呢 / 本周怎么样」时调用，"
                           "直接把返回的条目复述给用户，不要让用户自己去看任务列表。",
            "parameters": {
                "type": "object",
                "properties": {
                    "scope": {"type": "string", "enum": ["today", "tomorrow", "week"],
                              "description": "today=今天（默认）；tomorrow=明天；week=今天到本周日"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_save",
            "description": "记住用户的稳定事实。按五类记忆块归档：身份/人的偏好/项目/阶段事件/协作规则。只记长期有效信息，不记一次性闲聊。",
            "parameters": {
                "type": "object",
                "properties": {
                    "predicate": {"type": "string",
                                  "description": "事实类型，如 name / preference / project / exam_anchor / procedure"},
                    "object": {"type": "string", "description": "事实内容，一句话"},
                    "domain": {"type": "string", "enum": ["study", "work", "life", "general"]},
                    "block": {"type": "string",
                              "enum": ["persona", "human", "projects", "episodic", "procedural"],
                              "description": "记忆块；留空按 predicate 自动归类"},
                    "replace": {"type": "boolean",
                                "description": "用户明确改变旧决定时设为 true，旧值进历史不静默覆盖"},
                },
                "required": ["predicate", "object"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "weekly_review",
            "description": "生成本周复盘：任务完成率、逾期/拖延点、提醒错过、记忆变化。用户问「这周怎么样/做个周报/周复盘」时调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": ("只读打开白名单里的网页并摘取正文。用户给了一个网址、或让你查某个文档页时调用。"
                            "不会点击按钮、不会提交表单、不会登录。白名单外的域名会直接拒绝。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "http/https 网址"},
                    "query": {"type": "string", "description": "想找的内容关键词，用于挑相关段落"},
                    "screenshot": {"type": "boolean",
                                   "description": "是否顺手截一张页面图（默认 false）"},
                    "dynamic": {"type": "boolean",
                                "description": ("页面靠 JS 渲染、正文抓不到时设为 true；"
                                                "会调用本机 Edge/Chrome headless 执行脚本（默认自动判断）")},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desktop_open",
            "description": ("打开白名单里的本机应用（记事本/计算器/资源管理器/画图/浏览器/VS Code 等）。"
                            "用户说「帮我打开某个程序」时调用；不接受任意命令。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "app": {"type": "string",
                            "enum": ["notepad", "calculator", "explorer", "paint",
                                     "cmd", "edge", "chrome", "vscode", "taskmgr"],
                            "description": "白名单应用名"},
                },
                "required": ["app"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desktop_windows",
            "description": "列出当前可见的窗口标题。用户问「现在开了哪些窗口/某个程序开着吗」时调用。只读。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "按标题关键词过滤，可省略"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desktop_screenshot",
            "description": "截一张当前屏幕全图，保存到本地。用户说「截个屏/看看当前屏幕」时调用。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "desktop_click",
            "description": ("只在已知窗口里按控件名点一下（需要本机安装 uiautomation）。"
                            "用户明确要求点某个按钮时调用；不按坐标点，不做任意点击。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "window_title": {"type": "string", "description": "窗口标题（可部分匹配）"},
                    "control_name": {"type": "string", "description": "控件上的文字"},
                },
                "required": ["window_title", "control_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "skill_read",
            "description": ("读取本地技能包正文。上下文里出现【可用技能包】且需要具体流程时调用；"
                            "技能包是用户放在 capabilities/skills 下的 Markdown。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "技能名或目录名"},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "routine_list",
            "description": "列出本机定时例程（早间简报/截止盯防/面试准备）及其时间、启停状态。只读。",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "routine_run",
            "description": "立即生成一个例程的预览内容（不弹窗、不打扰，只把内容交给用户看）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "例程名，如 morning_brief"},
                },
                "required": ["name"],
            },
        },
    },
]


# ---------------- 工具实现 ----------------

def _tool_task_create(title, domain="life", priority=2, due_at=None, notes=""):
    r = tasks.create_task(title=title, domain=domain, priority=priority,
                          due_at=due_at, notes=notes, source="ai")
    if not r.get("ok"):
        return r
    t = r["task"]
    out = {"ok": True, "id": t["id"], "title": t["title"], "domain": t["domain_text"],
           "due": t["due_at"], "priority": t["priority_text"],
           "reply_hint": (r.get("reply_hint")
                          or f"已记入{t['domain_text']}：{t['title']}")}
    if r.get("duplicate"):
        out["duplicate"] = True
    if r.get("due_warning"):
        out["due_warning"] = r["due_warning"]
        out["reply_hint"] = f"任务已记下，但{due_at}这个截止时间我没看懂，需要和用户确认"
    return out


def _tool_task_list(domain="all", status="all"):
    d = None if domain in (None, "", "all") else domain
    s = None if status in (None, "", "all") else status
    rows = tasks.list_tasks(domain=d, status=s, include_done=status in ("done", "all"))
    return {"ok": True, "count": len(rows),
            "tasks": [{"id": t["id"], "title": t["title"], "domain": t["domain_text"],
                       "status": t["status_text"], "progress": t["progress"],
                       "due": t["due_at"], "priority": t["priority_text"]} for t in rows[:30]]}


def _tool_task_update(task_id=None, title=None, status=None, progress=None, due_at=None):
    if task_id in (None, "", 0):
        if not title:
            return {"ok": False, "error": "需要任务编号或标题才能更新"}
        cands = tasks.find_by_title(title)
        if not cands:
            return {"ok": False, "error": f"没找到「{title}」对应的未完成任务"}
        if len(cands) > 1:
            return {"ok": False,
                    "error": "匹配到多条，请让用户确认编号",
                    "candidates": [{"id": c["id"], "title": c["title"]} for c in cands]}
        task_id = cands[0]["id"]
    r = tasks.update_task(int(task_id), status=status, progress=progress, due_at=due_at)
    if not r.get("ok"):
        return r
    t = r["task"]
    return {"ok": True, "id": t["id"], "title": t["title"], "status": t["status_text"],
            "progress": t["progress"], "due": t["due_at"]}


def _tool_task_breakdown(task_id, steps):
    if isinstance(steps, str):
        steps = [s for s in steps.replace("\n", "；").split("；") if s.strip()]
    return tasks.add_steps(int(task_id), steps)


def _tool_reminder_create(content, rule_type, rule_expr, task_id=None):
    return scheduler.create_reminder(content, rule_type, rule_expr,
                                     task_id=int(task_id) if task_id else None)


def _tool_reminder_list(include_disabled=True):
    if isinstance(include_disabled, str):
        include_disabled = include_disabled.strip().lower() not in ("0", "false", "no")
    rows = scheduler.list_reminders(enabled_only=False)
    if not include_disabled:
        rows = [r for r in rows if r.get("enabled")]
    return {"ok": True, "count": len(rows),
            "reminders": [{"id": r["id"], "content": r["content"], "rule": r["rule_desc"],
                           "next": r["next_fire_at"], "enabled": bool(r.get("enabled")),
                           "missed": r["missed_count"]} for r in rows]}


def _tool_reminder_delete(reminder_id=None, content=None, all=False):
    if isinstance(all, str):
        all = all.strip().lower() in ("1", "true", "yes", "all")
    rows = scheduler.list_reminders(enabled_only=False)
    if not rows:
        return {"ok": True, "count": 0, "deleted": [], "message": "现在没有提醒"}

    if all is True:
        deleted = []
        for row in rows:
            res = scheduler.delete_reminder(row["id"])
            if res.get("ok"):
                deleted.append({"id": row["id"], "content": row["content"]})
        return {"ok": True, "count": len(deleted), "deleted": deleted}

    target = None
    if reminder_id:
        target = next((r for r in rows if int(r["id"]) == int(reminder_id)), None)
        if not target:
            return {"ok": False, "error": f"没有 id={reminder_id} 的提醒"}
    elif content:
        wanted = str(content).strip()
        exact = [r for r in rows if str(r["content"]).strip() == wanted]
        if len(exact) == 1:
            target = exact[0]
        elif len(exact) > 1:
            return {"ok": False, "error": "有多条同名提醒，请指定 id",
                    "candidates": [{"id": r["id"], "content": r["content"],
                                    "rule": r["rule_desc"]} for r in exact]}
        else:
            key = wanted.lower().replace(" ", "")
            loose = [r for r in rows
                     if key and (key in str(r["content"]).lower().replace(" ", "")
                                 or str(r["content"]).lower().replace(" ", "") in key)]
            if len(loose) == 1:
                target = loose[0]
            elif len(loose) > 1:
                return {"ok": False, "error": "匹配到多条提醒，请指定 id",
                        "candidates": [{"id": r["id"], "content": r["content"],
                                        "rule": r["rule_desc"]} for r in loose]}
            else:
                return {"ok": False, "error": f"没有找到内容包含「{wanted}」的提醒",
                        "candidates": [{"id": r["id"], "content": r["content"],
                                        "rule": r["rule_desc"]} for r in rows]}
    else:
        return {"ok": False, "error": "要删除哪条？请给 reminder_id、content，或明确说全部删除"}

    res = scheduler.delete_reminder(target["id"])
    if not res.get("ok"):
        return res
    return {"ok": True, "count": 1,
            "deleted": [{"id": target["id"], "content": target["content"]}]}


def _tool_overview_today(scope="today"):
    """今日/明日/本周安排：任务与提醒一起给，字段同时保留旧版计数键，避免老调用崩"""
    from core import agenda
    data = agenda.collect(scope or "today")
    ov = tasks.today_overview()
    return {"ok": True, "scope": data["scope"], "date": data["date"],
            "range": data["range"],
            "due_today": ov["due_today"], "overdue": ov["overdue"], "doing": ov["doing"],
            "reminders_today": ov["reminders_today"],
            "due_list": data["due"], "overdue_list": data["overdue"],
            "doing_list": data["doing"], "reminders_list": data["reminders"],
            "counts": data["counts"], "text": agenda.render(data, "zh")}


def _tool_memory_save(predicate, object=None, domain="general", obj=None,
                      block=None, replace=False):
    """
    注意：schema 里的字段叫 object，函数必须同名接收；
    旧版写成 obj，模型按 schema 传 object 时直接 TypeError，长期记忆会静默写不进去
    """
    value = object if object is not None else obj
    return memory.upsert_fact(predicate, value, domain=domain, block=block,
                              source="model", replace=bool(replace))


def _tool_weekly_review():
    r = review.weekly_review()
    return {"ok": True, "start": r["start"], "end": r["end"],
            "completion_rate": r["completion_rate"], "overdue": len(r["overdue"]),
            "memory_changes": r["memory_changes"], "markdown": r["markdown"]}


def _tool_web_fetch(url, query="", screenshot=False, dynamic=False):
    return browser.fetch(url, query=query, want_screenshot=bool(screenshot),
                         dynamic=bool(dynamic))


def _tool_desktop_open(app):
    return desktop_ops.open_app(app)


def _tool_desktop_windows(keyword=""):
    return desktop_ops.list_windows(keyword=keyword or "")


def _tool_desktop_screenshot():
    return desktop_ops.screenshot()


def _tool_desktop_click(window_title, control_name):
    return desktop_ops.click_control(window_title, control_name)


def _tool_skill_read(name):
    return capabilities.read_skill(name)


def _tool_routine_list():
    rows = [{"name": r.get("name"), "title": r.get("title"),
             "schedule": r.get("schedule"), "enabled": r.get("enabled"),
             "error": r.get("error", "")} for r in capabilities.recipes()]
    return {"ok": True, "count": len(rows), "routines": rows}


def _tool_routine_run(name):
    r = routine.run(name, respect_quiet=False, force=True)
    if not r.get("ok"):
        return {"ok": False, "error": r.get("error") or r.get("reason") or "没有内容"}
    return {"ok": True, "name": r["name"], "title": r["title"], "text": r["text"]}


TOOL_REGISTRY = {
    "task_create": _tool_task_create,
    "task_list": _tool_task_list,
    "task_update": _tool_task_update,
    "task_breakdown": _tool_task_breakdown,
    "reminder_create": _tool_reminder_create,
    "reminder_list": _tool_reminder_list,
    "reminder_delete": _tool_reminder_delete,
    "overview_today": _tool_overview_today,
    "memory_save": _tool_memory_save,
    "weekly_review": _tool_weekly_review,
    "web_fetch": _tool_web_fetch,
    "desktop_open": _tool_desktop_open,
    "desktop_windows": _tool_desktop_windows,
    "desktop_screenshot": _tool_desktop_screenshot,
    "desktop_click": _tool_desktop_click,
    "skill_read": _tool_skill_read,
    "routine_list": _tool_routine_list,
    "routine_run": _tool_routine_run,
}

# 权限声明（P2-1）：read 自动放行；write_local/execute/network 逐次确认；account 默认拒绝
TOOL_PERMISSIONS = {
    "task_create": "write_local",
    "task_list": "read",
    "task_update": "write_local",
    "task_breakdown": "write_local",
    "reminder_create": "write_local",
    "reminder_list": "read",
    "reminder_delete": "write_local",
    "overview_today": "read",
    "memory_save": "write_local",
    "weekly_review": "read",
    "web_fetch": "network",
    "desktop_open": "execute",
    "desktop_windows": "read",
    "desktop_screenshot": "execute",
    "desktop_click": "execute",
    "skill_read": "read",
    "routine_list": "read",
    "routine_run": "read",
}


def permission_of(name: str) -> str:
    """工具权限级别；MCP 工具按服务端只读声明推导"""
    if name.startswith("mcp__"):
        try:
            from core import mcp_client
            return mcp_client.permission_of(name)
        except Exception:
            return "write_local"
    return TOOL_PERMISSIONS.get(name, "execute")


def get_tools() -> list:
    """内置工具 + 已连接的 MCP 工具；模型每次请求都从这里取 schema"""
    merged = list(TOOLS)
    try:
        from core import mcp_client
        merged.extend(mcp_client.get_openai_tools())
    except Exception as e:
        # MCP 只做增量，坏了不能影响内置任务/提醒
        from console import logger
        logger.warning("[tools] MCP 工具加载失败: %s", e)
    return merged


def call_tool(name: str, args: dict, preapproved: bool = False) -> dict:
    """
    统一入口：任何工具异常都收敛成 {"ok": False, "error": ...} 回给模型，
    不让一次工具失败打断整轮对话。
    preapproved=True 表示权限闸门已经问过用户，MCP 内部不再重复确认。
    """
    if name.startswith("mcp__"):
        try:
            from core import mcp_client
            return mcp_client.call_tool(name, args or {}, preapproved=preapproved)
        except Exception as e:
            return {"ok": False, "error": f"MCP 工具调用失败：{e}"}
    fn = TOOL_REGISTRY.get(name)
    if not fn:
        return {"ok": False, "error": f"未知工具 {name}"}
    try:
        result = fn(**(args or {}))
        return result if isinstance(result, dict) else {"ok": True, "result": result}
    except TypeError as e:
        return {"ok": False, "error": f"参数不匹配：{e}"}
    except Exception as e:
        return {"ok": False, "error": f"工具执行失败：{e}"}


def tools_json() -> str:
    return json.dumps(get_tools(), ensure_ascii=False)


def health_check() -> bool:
    return (len(TOOL_REGISTRY) == len(TOOLS)
            and bool(TOOLS)
            and set(TOOL_REGISTRY) == set(TOOL_PERMISSIONS))
