"""
权限分级 permissions.py（P2-1）
- 五个级别：read 读取 / write_local 写本地数据 / execute 执行本机操作 /
  network 访问网络 / account 账号与支付
- 每个工具声明一个级别，不同级别走不同确认策略（allow / confirm / deny）
- 只有 read 默认放行；写、执行、联网默认逐次确认；账号类默认拒绝
- 这里是 Agent 循环的唯一闸门：没有确认通道时，写入一律不执行
"""

import threading

from config import (APPROVAL_MODE, PERMISSION_LEVELS, PERMISSION_POLICY,
                    TOOL_PERMISSIONS)

LEVELS = PERMISSION_LEVELS
LEVEL_LABELS = {
    "read": "读取",
    "write_local": "写入本地数据",
    "execute": "执行本机操作",
    "network": "访问网络",
    "account": "账号/支付",
}
_DECISIONS = ("allow", "confirm", "deny", "auto", "missing")

_LOCK = threading.RLock()
_CONFIRM = {"fn": None}
_AUTO = {"reason": ""}


def set_confirm(fn) -> None:
    """注册确认回调：fn(tool, level, args) -> bool。桌面弹窗、CLI 输入都用它"""
    with _LOCK:
        _CONFIRM["fn"] = fn


def clear_confirm() -> None:
    with _LOCK:
        _CONFIRM["fn"] = None


def set_auto(reason: str = "script") -> None:
    """受信任的自动化（评测脚本/测试）显式打开；审计里 decision=auto"""
    with _LOCK:
        _AUTO["reason"] = reason or "script"


def clear_auto() -> None:
    with _LOCK:
        _AUTO["reason"] = ""


def auto_reason() -> str:
    return _AUTO["reason"]


def policy_for(level: str) -> str:
    return PERMISSION_POLICY.get(level, "deny")


def policy() -> dict:
    return dict(PERMISSION_POLICY)


def label(level: str) -> str:
    return LEVEL_LABELS.get(level, level)


def rule_for(tool: str, level: str) -> str:
    """工具级覆盖优先于级别默认：allow / confirm / deny。"""
    override = TOOL_PERMISSIONS.get(tool)
    return override or policy_for(level)


def request(tool: str, level: str, args: dict = None, source: str = "agent") -> dict:
    """
    判定一次工具调用能不能执行。
    返回 {"allowed": bool, "decision": allow/confirm/deny/auto/missing, "reason": str}
    注意：这里只判定，不写审计；执行结果由调用方（brain）连同 decision 一起落库，
    保证“一次调用只对应一条审计”，避免一半记录。
    """
    level = level if level in LEVELS else "execute"
    rule = rule_for(tool, level)
    if rule == "allow":
        return {"allowed": True, "decision": "allow",
                "reason": f"{label(level)}默认放行"}
    if rule == "deny":
        return {"allowed": False, "decision": "deny",
                "reason": (f"{label(level)}已禁用；需要时在 .env 里调整 "
                           "PERMISSION_POLICY 或 TOOL_PERMISSIONS")}

    # rule == confirm
    if _AUTO["reason"] or APPROVAL_MODE == "auto":
        reason = _AUTO["reason"] or "approval_mode=auto"
        return {"allowed": True, "decision": "auto",
                "reason": f"{label(level)}在受信任模式下自动确认（{reason}）"}
    fn = _CONFIRM["fn"]
    if fn is None:
        return {"allowed": False, "decision": "missing",
                "reason": f"{label(level)}需要确认，但当前没有确认通道，已拒绝执行"}
    try:
        approved = bool(fn(tool, level, dict(args or {})))
    except Exception as e:
        return {"allowed": False, "decision": "deny",
                "reason": f"确认回调异常：{e}"}
    if approved:
        return {"allowed": True, "decision": "confirm",
                "reason": f"用户已确认{label(level)}"}
    return {"allowed": False, "decision": "deny", "reason": "用户拒绝执行"}


def summary() -> dict:
    return {
        "policy": policy(),
        "tool_overrides": dict(TOOL_PERMISSIONS),
        "approval_mode": APPROVAL_MODE,
        "auto": _AUTO["reason"],
        "confirm_channel": bool(_CONFIRM["fn"]),
        "levels": [{"level": lv, "label": label(lv), "rule": policy_for(lv)}
                   for lv in LEVELS],
    }


def health_check() -> bool:
    return all(policy_for(lv) in ("allow", "confirm", "deny") for lv in LEVELS)
