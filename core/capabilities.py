"""
能力目录 capabilities.py（P3-2）
四种插槽，都放在 USER_DATA_DIR/capabilities 下，加能力只放文件、不重新打包：
  mcp/servers.json     MCP 服务清单（外部工具）
  skills/<name>/SKILL.md  技能包（提示词 / 流程 / 个人经验）
  recipes/<name>.yaml  配方（早间简报、截止盯防、面试准备）
  plugins/<name>/plugin.json  原生插件清单（只登记与校验，不自动执行）

启停状态存 capabilities_state.json；插件声明 api_version，不兼容就禁用该项，不让程序崩。
"""

import json
import os
import re
from datetime import datetime

import yaml

from config import CAPABILITIES_DIR
from console import logger

API_VERSION = 1
STATE_PATH = os.path.join(CAPABILITIES_DIR, "capabilities_state.json")
SUBDIRS = ("mcp", "skills", "recipes", "plugins")
_SAFE_NAME = re.compile(r"^[A-Za-z0-9_\-\u4e00-\u9fff ]{1,40}$")

# ---------------- 默认配方（首次启动落到用户目录）----------------

DEFAULT_RECIPES = {
    "morning_brief.yaml": """name: morning_brief
title: 早间简报
schedule: {type: daily, at: "08:00"}
quiet_hours: "23:00-07:30"
limit_minutes: 45
build: overview
""",
    "deadline_watch.yaml": """name: deadline_watch
title: 截止盯防
schedule: {type: interval, every_minutes: 120, start: "09:00", end: "21:00"}
quiet_hours: "23:00-07:30"
limit_minutes: 20
build: deadline
""",
    "interview_prep.yaml": """name: interview_prep
title: 面试准备
schedule: {type: daily, at: "21:00"}
quiet_hours: "23:00-07:30"
limit_minutes: 30
build: interview
keyword: 面试
""",
}

DEFAULT_SKILL = """---
name: 复习冲刺
description: 把一场考试拆成可执行的 7 天冲刺清单，按天给出复习重点。
version: 1
---

# 复习冲刺

用户说“帮我安排考前冲刺”时，按下面的流程走：

1. 先问清考试日期、科目、每天可用时间；缺一项就只问一项。
2. 用 task_breakdown 把主任务拆成不超过 6 步，每步对应一天。
3. 每天只给一个“必须完成”的动作，其余标为可选。
4. 考前 24 小时不再加新任务，只保留错题与材料核对。
"""

DEFAULT_PLUGIN = """{
  "name": "example_plugin",
  "title": "示例插件（未启用）",
  "api_version": 1,
  "entry": "main.py",
  "permissions": ["read"],
  "description": "只用来演示清单格式；Andy 不会自动执行插件代码。"
}
"""


def _read_json(path: str, default):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except Exception as e:
        logger.warning("[capabilities] 读取 %s 失败: %s", path, e)
        return default


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def ensure_layout(seed: bool = True) -> dict:
    """建目录 + 首次写入默认配方/示例技能；已存在的不覆盖"""
    created = []
    for sub in SUBDIRS:
        path = os.path.join(CAPABILITIES_DIR, sub)
        if not os.path.isdir(path):
            os.makedirs(path, exist_ok=True)
            created.append(path)
    if not seed:
        return {"created": created}
    recipe_dir = os.path.join(CAPABILITIES_DIR, "recipes")
    for filename, content in DEFAULT_RECIPES.items():
        target = os.path.join(recipe_dir, filename)
        if not os.path.exists(target):
            with open(target, "w", encoding="utf-8") as f:
                f.write(content)
            created.append(target)
    skill_dir = os.path.join(CAPABILITIES_DIR, "skills", "复习冲刺")
    skill_path = os.path.join(skill_dir, "SKILL.md")
    if not os.path.exists(skill_path):
        os.makedirs(skill_dir, exist_ok=True)
        with open(skill_path, "w", encoding="utf-8") as f:
            f.write(DEFAULT_SKILL)
        created.append(skill_path)
    plugin_dir = os.path.join(CAPABILITIES_DIR, "plugins", "example_plugin")
    plugin_path = os.path.join(plugin_dir, "plugin.json")
    if not os.path.exists(plugin_path):
        os.makedirs(plugin_dir, exist_ok=True)
        with open(plugin_path, "w", encoding="utf-8") as f:
            f.write(DEFAULT_PLUGIN)
        created.append(plugin_path)
    return {"created": created}


# ---------------- 启停状态 ----------------

def _state() -> dict:
    data = _read_json(STATE_PATH, {})
    if not isinstance(data, dict):
        data = {}
    data.setdefault("disabled", {})
    return data


def is_enabled(kind: str, name: str) -> bool:
    """默认启用；只有显式禁用过才返回 False"""
    disabled = _state().get("disabled") or {}
    return not bool(disabled.get(f"{kind}:{name}", False))


def set_enabled(kind: str, name: str, enabled: bool) -> dict:
    data = _state()
    disabled = data.setdefault("disabled", {})
    key = f"{kind}:{name}"
    if enabled:
        disabled.pop(key, None)
    else:
        disabled[key] = True
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    _write_json(STATE_PATH, data)
    return {"ok": True, "key": key, "enabled": bool(enabled)}


# ---------------- 技能包 ----------------

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)


def parse_front_matter(text: str) -> tuple:
    """解析 SKILL.md 的 --- 头；返回 (meta, body)"""
    m = _FRONT.match(text or "")
    if not m:
        return {}, (text or "")
    meta = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"\'')
    return meta, text[m.end():]


def _skills() -> list:
    root = os.path.join(CAPABILITIES_DIR, "skills")
    out = []
    if not os.path.isdir(root):
        return out
    for entry in sorted(os.listdir(root)):
        folder = os.path.join(root, entry)
        if not os.path.isdir(folder):
            continue
        path = os.path.join(folder, "SKILL.md")
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        except OSError as e:
            out.append({"name": entry, "error": str(e), "enabled": False})
            continue
        meta, body = parse_front_matter(text)
        description = meta.get("description") or ""
        if not description:
            first = body.strip().splitlines()[0] if body.strip() else ""
            description = first[:80]
        out.append({
            "kind": "skill",
            "name": meta.get("name") or entry,
            "folder": entry,
            "description": description,
            "version": meta.get("version") or "1",
            "chars": len(body),
            "path": path,
            "enabled": is_enabled("skill", entry),
        })
    return out


def skill_catalog(limit: int = 12, max_chars: int = 900) -> str:
    """给系统提示词用的一行式目录；未启用/超大技能不注入"""
    rows = [s for s in _skills() if s.get("enabled") and s.get("description")]
    if not rows:
        return ""
    lines = ["【可用技能包】（需要细节时调用 skill_read 读取正文）"]
    used = 0
    for s in rows[:limit]:
        line = f"- {s['name']}：{s['description'][:80]}"
        if used + len(line) > max_chars:
            break
        lines.append(line)
        used += len(line)
    return "\n".join(lines) if len(lines) > 1 else ""


def read_skill(name: str, max_chars: int = 4000) -> dict:
    """按技能名/目录名读正文；只允许读 skills 目录下的文件，防目录穿越"""
    target = (name or "").strip()
    if not target or not _SAFE_NAME.match(target):
        return {"ok": False, "error": f"技能名不合法：{name}"}
    root = os.path.realpath(os.path.join(CAPABILITIES_DIR, "skills"))
    for s in _skills():
        if target in (s["name"], s["folder"]):
            path = os.path.realpath(s["path"])
            if not path.startswith(root + os.sep):
                return {"ok": False, "error": "技能路径越界，已拒绝"}
            with open(path, "r", encoding="utf-8") as f:
                _meta, body = parse_front_matter(f.read())
            return {"ok": True, "name": s["name"], "description": s.get("description", ""),
                    "body": body.strip()[:max_chars], "path": path}
    return {"ok": False, "error": f"没有找到技能 {name}",
            "available": [s["name"] for s in _skills()]}


# ---------------- 配方 ----------------

def recipes() -> list:
    root = os.path.join(CAPABILITIES_DIR, "recipes")
    out = []
    if not os.path.isdir(root):
        return out
    for filename in sorted(os.listdir(root)):
        if not filename.lower().endswith((".yaml", ".yml", ".json")):
            continue
        path = os.path.join(root, filename)
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) if not filename.endswith(".json") else json.load(f)
        except Exception as e:
            out.append({"kind": "recipe", "name": filename, "error": str(e),
                        "enabled": False, "path": path})
            continue
        if not isinstance(data, dict):
            out.append({"kind": "recipe", "name": filename, "error": "格式不是对象",
                        "enabled": False, "path": path})
            continue
        name = str(data.get("name") or os.path.splitext(filename)[0])
        out.append({
            "kind": "recipe",
            "name": name,
            "title": data.get("title") or name,
            "schedule": data.get("schedule") or {},
            "quiet_hours": data.get("quiet_hours", ""),
            "build": data.get("build") or "overview",
            "keyword": data.get("keyword", ""),
            "limit_minutes": int(data.get("limit_minutes") or 0),
            "path": path,
            "enabled": is_enabled("recipe", name),
        })
    return out


def recipe(name: str):
    for item in recipes():
        if item.get("name") == name:
            return item
    return None


# ---------------- 插件 ----------------

def _plugins() -> list:
    root = os.path.join(CAPABILITIES_DIR, "plugins")
    out = []
    if not os.path.isdir(root):
        return out
    for entry in sorted(os.listdir(root)):
        folder = os.path.join(root, entry)
        manifest = os.path.join(folder, "plugin.json")
        if not os.path.isfile(manifest):
            continue
        data = _read_json(manifest, {})
        api = data.get("api_version")
        name = data.get("name") or entry
        compatible = api == API_VERSION
        entry_file = os.path.join(folder, data.get("entry") or "")
        out.append({
            "kind": "plugin",
            "name": name,
            "title": data.get("title") or name,
            "version": str(data.get("version") or "1"),
            "api_version": api,
            "permissions": data.get("permissions") or [],
            "description": data.get("description") or "",
            "entry_exists": bool(data.get("entry")) and os.path.isfile(entry_file),
            "compatible": compatible,
            "error": "" if compatible else f"api_version={api} 与宿主 {API_VERSION} 不兼容，已禁用",
            "path": manifest,
            "enabled": compatible and is_enabled("plugin", name),
            "executed": False,
        })
    return out


# ---------------- 汇总扫描 ----------------

def scan(mcp_status: dict = None) -> dict:
    ensure_layout(seed=True)
    mcp_path = os.path.join(CAPABILITIES_DIR, "mcp", "servers.json")
    mcp_data = _read_json(mcp_path, {})
    servers = (mcp_data.get("mcpServers") or mcp_data.get("servers") or {}
               if isinstance(mcp_data, dict) else {})
    mcp_items = []
    for name, cfg in (servers or {}).items():
        cfg = cfg if isinstance(cfg, dict) else {}
        mcp_items.append({
            "kind": "mcp",
            "name": name,
            "title": cfg.get("command") or name,
            "enabled": bool(cfg.get("enabled", True)) and is_enabled("mcp", name),
            "allow_write": bool(cfg.get("allow_write", False)),
            "configured": bool(cfg.get("command")),
            "connected": bool(mcp_status and name in (mcp_status.get("servers") or [])),
            "error": "",
        })
    for err in (mcp_status or {}).get("errors", []) or []:
        mcp_items.append({"kind": "mcp", "name": "连接错误", "title": str(err)[:120],
                          "enabled": False, "error": str(err)[:200]})
    items = mcp_items + _skills() + recipes() + _plugins()
    errors = [f"{i.get('kind')}:{i.get('name')} {i.get('error')}"
              for i in items if i.get("error")]
    return {
        "dir": CAPABILITIES_DIR,
        "mcp_config": mcp_path,
        "items": items,
        "counts": {
            "mcp": len(mcp_items),
            "skill": len([i for i in items if i["kind"] == "skill"]),
            "recipe": len([i for i in items if i["kind"] == "recipe"]),
            "plugin": len([i for i in items if i["kind"] == "plugin"]),
        },
        "errors": errors,
        "state_path": STATE_PATH,
    }


def health_check() -> bool:
    try:
        ensure_layout(seed=False)
        return os.path.isdir(CAPABILITIES_DIR)
    except Exception:
        return False
