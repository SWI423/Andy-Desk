"""
模型层 llm.py
- 所有 provider 都按 OpenAI 兼容协议调用（智谱 / OpenAI / Ollama / LM Studio）
- 在线优先，失败可切本地兜底：LLM_PROVIDER=zhipu、LLM_FALLBACK=ollama
- 只负责“拿到 client + 模型名 + 切换”，流式与工具循环仍留在 brain
"""

import threading
from typing import Optional

from console import logger
from config import LLM_FALLBACK, LLM_PROVIDERS, LLM_PROVIDER, LLM_TIMEOUT

# Ollama / LM Studio 这类本地服务不校验 key，但 OpenAI SDK 必须给一个非空值
_PLACEHOLDER_KEY = "local"

_STATE = {
    "provider": LLM_PROVIDER if LLM_PROVIDER in LLM_PROVIDERS else "zhipu",
    "degraded": False,          # 是否已经切到兜底
    "last_error": "",
    "switches": 0,
}
_CLIENTS = {}
_LOCK = threading.Lock()


def provider_names() -> list:
    return list(LLM_PROVIDERS)


def normalize(name: str) -> str:
    name = (name or "").strip().lower()
    return name if name in LLM_PROVIDERS else "zhipu"


def configure(name: str) -> bool:
    """运行时切换 provider（向导保存后调用；重启后由 .env 生效）"""
    target = normalize(name)
    with _LOCK:
        _STATE["provider"] = target
        _STATE["degraded"] = False
    return True


def current_provider() -> dict:
    return dict(LLM_PROVIDERS[_STATE["provider"]])


def current_name() -> str:
    return _STATE["provider"]


def fallback_name() -> str:
    name = normalize(LLM_FALLBACK) if LLM_FALLBACK else ""
    return name if name and name != _STATE["provider"] else ""


def configured(name: Optional[str] = None) -> bool:
    """本地 provider 不要求 key；在线 provider 必须有 key"""
    name = normalize(name or _STATE["provider"])
    cfg = LLM_PROVIDERS[name]
    if name in ("ollama", "lmstudio"):
        return bool(cfg.get("base_url"))
    return bool(cfg.get("api_key"))


def describe() -> dict:
    cfg = current_provider()
    fb = fallback_name()
    return {
        "provider": _STATE["provider"],
        "model": cfg.get("model"),
        "base_url": cfg.get("base_url"),
        "configured": configured(),
        "fallback": fb,
        "fallback_model": LLM_PROVIDERS[fb]["model"] if fb else "",
        "degraded": _STATE["degraded"],
        "last_error": _STATE["last_error"],
    }


def _build(name: str):
    cfg = LLM_PROVIDERS[name]
    from openai import OpenAI
    key = cfg.get("api_key") or (_PLACEHOLDER_KEY if name in ("ollama", "lmstudio") else "")
    return OpenAI(api_key=key, base_url=cfg.get("base_url"), timeout=LLM_TIMEOUT)


def client(name: Optional[str] = None):
    """拿 provider 对应的 OpenAI 客户端；同 provider 复用，避免反复建连接池"""
    target = normalize(name or _STATE["provider"])
    with _LOCK:
        cli = _CLIENTS.get(target)
        if cli is None:
            cli = _build(target)
            _CLIENTS[target] = cli
    return cli


def model_name(name: Optional[str] = None) -> str:
    return LLM_PROVIDERS[normalize(name or _STATE["provider"])]["model"]


def switch_to_fallback() -> bool:
    """主 provider 连不上时切兜底；已切过或没配兜底返回 False"""
    fb = fallback_name()
    if not fb or _STATE["degraded"]:
        return False
    with _LOCK:
        _STATE["provider"] = fb
        _STATE["degraded"] = True
        _STATE["switches"] += 1
    logger.warning("[llm] 主模型不可用，切到兜底 provider=%s model=%s",
                   fb, LLM_PROVIDERS[fb]["model"])
    return True


def note_error(error) -> None:
    _STATE["last_error"] = str(error)[:300]


def reset() -> None:
    """测试用：恢复进程启动时的 provider"""
    with _LOCK:
        _STATE["provider"] = normalize(LLM_PROVIDER)
        _STATE["degraded"] = False
        _STATE["last_error"] = ""
        _STATE["switches"] = 0


def ping(timeout: float = 5.0) -> dict:
    """向导里的“测试连接”：发一个最小请求，不写任何用户数据"""
    cfg = current_provider()
    if not configured():
        return {"ok": False, "error": f"{_STATE['provider']} 还没有配置 Key"}
    try:
        cli = client()
        resp = cli.chat.completions.create(
            model=cfg["model"],
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=8,
            timeout=timeout,
        )
        text = (resp.choices[0].message.content or "").strip()
        return {"ok": True, "provider": _STATE["provider"], "model": cfg["model"],
                "sample": text[:40]}
    except Exception as e:
        note_error(e)
        return {"ok": False, "provider": _STATE["provider"], "model": cfg["model"],
                "error": str(e)[:200]}


def health_check() -> bool:
    """结构自检：provider 认识、base_url/model 齐全。Key 是否填了另由 configured() 判断"""
    cfg = LLM_PROVIDERS.get(_STATE["provider"])
    return bool(cfg and cfg.get("base_url") and cfg.get("model"))


if __name__ == "__main__":
    import json
    print(json.dumps(describe(), ensure_ascii=False, indent=2))
