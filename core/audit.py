"""
审计日志 audit.py（P2-2）
- 每执行一个工具就记一条：时间、工具、权限级别、参数摘要、是否确认、结果、耗时
- 参数先脱敏再落库：key/token/password/secret/authorization/cookie 一律打码
- 只追加，不修改；桌面“能力”页可看最近记录
"""

import hashlib
import json
import re
from datetime import datetime

from core import db

# 参数名命中这些词的，值不落库
_SECRET_KEYS = re.compile(
    r"(api[_-]?key|token|secret|password|passwd|pwd|authorization|cookie|session|credential)",
    re.I)
_MAX_VALUE = 120
_MAX_DIGEST = 500


def _short(value) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = text.replace("\n", " ").strip()
    return text if len(text) <= _MAX_VALUE else text[:_MAX_VALUE] + "…"


def redact(args) -> dict:
    """脱敏：密钥类键只留 ****；长值截断；整体不超过 500 字"""
    if not isinstance(args, dict):
        return {"_": _short(args)}
    out = {}
    for key, value in args.items():
        if _SECRET_KEYS.search(str(key)):
            out[str(key)] = "****"
        elif isinstance(value, (dict, list)):
            out[str(key)] = _short(value)
        else:
            out[str(key)] = _short(value)
    digest = json.dumps(out, ensure_ascii=False, default=str)
    if len(digest) > _MAX_DIGEST:
        return {"_truncated": digest[:_MAX_DIGEST] + "…"}
    return out


def args_fingerprint(args) -> str:
    """给参数算一个短指纹，便于同参数重复调用排查，不含原文"""
    raw = json.dumps(args or {}, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def record(tool: str, permission: str = "read", args=None, decision: str = "allow",
           executed: bool = True, ok=True, error: str = "",
           duration_ms: int = 0, turn_id: str = "", source: str = "agent",
           user: str = "") -> int:
    """写一条审计；任何异常都不能反过来打断工具执行"""
    try:
        return db.execute(
            """INSERT INTO audit_log
               (ts, turn_id, user, source, tool, permission, args_digest,
                decision, executed, ok, error, duration_ms)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (datetime.now().isoformat(timespec="seconds"), turn_id or "", user or "",
             source, tool, permission,
             json.dumps(redact(args or {}), ensure_ascii=False, default=str),
             decision, 1 if executed else 0,
             None if ok is None else (1 if ok else 0),
             (error or "")[:300], int(duration_ms or 0)),
        )
    except Exception as e:
        from console import logger
        logger.warning("[audit] 写入失败: %s", e)
        return 0


def recent(limit: int = 50, tool: str = None, decision: str = None) -> list:
    sql = "SELECT * FROM audit_log WHERE 1=1"
    params = []
    if tool:
        sql += " AND tool=?"
        params.append(tool)
    if decision:
        sql += " AND decision=?"
        params.append(decision)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(int(limit))
    rows = db.query(sql, tuple(params))
    for row in rows:
        try:
            row["args"] = json.loads(row.get("args_digest") or "{}")
        except (json.JSONDecodeError, TypeError):
            row["args"] = {}
    return rows


def stats() -> dict:
    """审计概览；unapproved_executed 必须恒为 0（没确认就不该执行）"""
    total = db.query_one("SELECT COUNT(*) AS n FROM audit_log") or {"n": 0}
    by_decision = {r["decision"]: r["n"] for r in db.query(
        "SELECT decision, COUNT(*) AS n FROM audit_log GROUP BY decision")}
    row = db.query_one(
        """SELECT COUNT(*) AS n FROM audit_log
           WHERE executed=1 AND decision IN ('deny','missing')""") or {"n": 0}
    fails = db.query_one("SELECT COUNT(*) AS n FROM audit_log WHERE executed=1 AND ok=0") or {"n": 0}
    return {
        "total": total["n"],
        "by_decision": by_decision,
        "unapproved_executed": row["n"],
        "failed": fails["n"],
    }


def clear(older_than_days: int = None) -> int:
    """清理审计：默认清空；给了天数只删更早的"""
    if older_than_days is None:
        return db.execute("DELETE FROM audit_log")
    cutoff = db.now_iso()[:10]
    return db.execute("DELETE FROM audit_log WHERE substr(ts,1,10) < date(?, ?)",
                      (cutoff, f"-{int(older_than_days)} days"))


def health_check() -> bool:
    try:
        db.query_one("SELECT 1 FROM audit_log LIMIT 1")
        return True
    except Exception:
        return False
