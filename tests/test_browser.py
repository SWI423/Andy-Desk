"""浏览器只读 P2-3：白名单、内网拦截、重定向复核、正文抽取与摘录（不联网）"""

import json
import os

import pytest

from core import browser


def test_allowlist_matches_domain_and_subdomain():
    assert browser.host_allowed("docs.python.org") is True
    assert browser.host_allowed("developer.mozilla.org") is True
    assert browser.host_allowed("www.zhihu.com") is True
    assert browser.host_allowed("example.com") is False
    assert browser.host_allowed("python.org") is False       # 只允许列出的子域，不放开整站
    assert browser.host_allowed("") is False


def test_check_url_rules():
    assert browser.check_url("")["ok"] is False
    ok = browser.check_url("docs.python.org/3/")
    assert ok["ok"] is True and ok["url"].startswith("https://")
    assert browser.check_url("file:///C:/Windows/win.ini")["ok"] is False
    bad = browser.check_url("https://example.com/a")
    assert bad["ok"] is False and "白名单" in bad["error"]
    assert browser.check_url("http://127.0.0.1:8000/")["ok"] is False


def test_private_host_detection():
    assert browser._is_private_host("127.0.0.1") is True
    assert browser._is_private_host("localhost") is True


def test_redirect_to_private_host_is_blocked(monkeypatch):
    """首跳在白名单，重定向到 127.0.0.1 必须被拦下"""

    class FakeResp:
        status_code = 302
        is_redirect = True
        headers = {"Location": "http://127.0.0.1:8080/admin"}

        def close(self):
            pass

    class FakeSession:
        headers = {}

        def get(self, *a, **kw):
            return FakeResp()

    monkeypatch.setattr(browser.requests, "Session", lambda: FakeSession())
    with pytest.raises(browser.BrowserBlocked):
        browser._http_get("https://docs.python.org/3/")


def test_html_to_text_strips_scripts_and_keeps_blocks():
    html = ("<html><head><title>标题 A</title><style>.x{color:red}</style></head>"
            "<body><script>alert('x')</script><h1>小节</h1>"
            "<p>第一段 <b>重点</b></p><p>第一段 <b>重点</b></p>"
            "<div>第二段&amp;符号</div></body></html>")
    text = browser.html_to_text(html)
    assert "alert" not in text and "color:red" not in text
    assert "第一段 重点" in text
    assert text.count("第一段 重点") == 1     # 连续重复行去重
    assert "第二段&符号" in text


def test_page_title_and_fallback():
    assert browser.page_title("<title>  Hello  World </title>") == "Hello World"
    assert browser.page_title("<html></html>") == "未命名页面"


def test_terms_split_chinese_and_english():
    terms = browser._terms("Python 异步 asyncio")
    assert "python" in terms and "asyncio" in terms
    assert "异步" in terms


def test_pick_prefers_relevant_paragraph_and_highlights():
    text = "今天天气不错\n\nPython 的 asyncio 用来做异步 IO\n\n顺便记一下买菜"
    out = browser._pick(text, browser._terms("asyncio 异步"), 200)
    assert "【asyncio】" in out.lower() or "【异步】" in out
    assert "买菜" not in out


def test_pick_truncates_without_query():
    text = "x" * 500
    assert len(browser._pick(text, [], 100)) == 100


def test_fetch_rejects_out_of_allowlist_without_network():
    res = browser.fetch("https://example.com/")
    assert res["ok"] is False and res["host"] == "example.com"


def test_history_reads_jsonl(tmp_path, monkeypatch):
    monkeypatch.setattr(browser, "LOG_DIR", str(tmp_path))
    with open(tmp_path / "browser.jsonl", "w", encoding="utf-8") as f:
        f.write(json.dumps({"url": "https://a", "title": "A"}, ensure_ascii=False) + "\n")
        f.write("not json\n")
        f.write(json.dumps({"url": "https://b", "title": "B"}, ensure_ascii=False) + "\n")
    rows = browser.history(limit=5)
    assert [r["title"] for r in rows] == ["B", "A"]


def test_health_check():
    assert browser.health_check() is True


def test_fetch_falls_back_to_headless_dom(monkeypatch, tmp_path):
    """静态 HTML 几乎没有正文时，自动用 headless DOM 的结果。"""
    monkeypatch.setattr(browser, "LOG_DIR", str(tmp_path))
    monkeypatch.setattr(browser, "check_url", lambda url: {
        "ok": True, "url": "https://docs.python.org/3/", "host": "docs.python.org", "error": ""})
    monkeypatch.setattr(browser, "_http_get", lambda url: {
        "status": 200, "headers": {"Content-Type": "text/html"},
        "encoding": "utf-8", "url": url,
        "body": b"<html><body><div id='app'></div></body></html>"})
    monkeypatch.setattr(browser, "render_dom", lambda url, timeout=40: {
        "ok": True, "html": "<html><head><title>渲染后</title></head>"
                            "<body><p>" + "动态内容" * 80 + "</p></body></html>"})
    out = browser.fetch("https://docs.python.org/3/")
    assert out["ok"] is True and out["rendered"] is True
    assert out["title"] == "渲染后" and "动态内容" in out["text"]


def test_render_dom_without_browser(monkeypatch):
    monkeypatch.setattr(browser, "_browser_exe", lambda: "")
    res = browser.render_dom("https://docs.python.org/3/")
    assert res["ok"] is False and "Edge/Chrome" in res["error"]
