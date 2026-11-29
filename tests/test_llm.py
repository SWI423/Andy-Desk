"""模型层：provider 描述、配置判定、兜底切换、客户端复用（不发真实请求）"""

import pytest

from core import llm


@pytest.fixture(autouse=True)
def _reset_llm():
    llm.reset()
    llm._CLIENTS.clear()
    yield
    llm.reset()
    llm._CLIENTS.clear()


def test_four_providers_and_normalize():
    assert set(llm.provider_names()) == {"zhipu", "openai", "ollama", "lmstudio"}
    assert llm.normalize("OLLAMA") == "ollama"
    assert llm.normalize("does-not-exist") == "zhipu"


def test_local_provider_needs_only_base_url():
    assert llm.configured("ollama") is True
    assert llm.configured("lmstudio") is True


def test_describe_shape():
    st = llm.describe()
    assert st["provider"] == llm.current_name()
    assert st["model"] == llm.model_name()
    assert "configured" in st and "degraded" in st
    assert st["degraded"] is False


def test_switch_to_fallback_once(monkeypatch):
    monkeypatch.setattr(llm, "LLM_FALLBACK", "ollama")
    assert llm.fallback_name() == "ollama"
    assert llm.switch_to_fallback() is True
    assert llm.current_name() == "ollama"
    assert llm.describe()["degraded"] is True
    assert llm.switch_to_fallback() is False       # 只切一次，避免来回跳


def test_no_fallback_configured(monkeypatch):
    monkeypatch.setattr(llm, "LLM_FALLBACK", "")
    assert llm.fallback_name() == ""
    assert llm.switch_to_fallback() is False


def test_same_provider_returns_cached_client(monkeypatch):
    built = []

    def fake_build(name):
        built.append(name)
        return {"provider": name}

    monkeypatch.setattr(llm, "_build", fake_build)
    a = llm.client("ollama")
    b = llm.client("ollama")
    assert a is b
    assert built == ["ollama"]


def test_ping_without_key(monkeypatch):
    monkeypatch.setitem(llm._STATE, "provider", "openai")
    monkeypatch.setitem(llm.LLM_PROVIDERS["openai"], "api_key", "")
    res = llm.ping()
    assert res["ok"] is False and "Key" in res["error"]


def test_note_error_truncates():
    llm.note_error("x" * 1000)
    assert len(llm.describe()["last_error"]) == 300


def test_health_check_is_structural():
    """缺 Key 只算未配置，不算模块故障；结构齐全就应通过"""
    assert llm.health_check() is True
    assert llm.configured() in (True, False)
