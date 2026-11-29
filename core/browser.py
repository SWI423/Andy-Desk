"""
浏览器只读 browser.py（P2-3）
- 只按白名单读公开网页，抽取正文并给出来源；不点按钮、不填表单、不提交任何东西
- 每读一页写一条 logs/browser.jsonl（url/标题/字数/截图），便于回看“读过什么”
- 截图用系统自带 Edge/Chrome 的 headless 模式，不额外装 Selenium
"""

import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from datetime import datetime
from html import unescape
from urllib.parse import urljoin, urlparse

import requests

from config import (BROWSER_ALLOW_LOCAL, BROWSER_ALLOWED_DOMAINS, BROWSER_BROWSER_EXE,
                    BROWSER_MAX_BYTES, BROWSER_MAX_CHARS, BROWSER_TIMEOUT, LOG_DIR)
from console import logger

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
_LOG_LOCK = threading.Lock()
_MAX_REDIRECTS = 3


class BrowserBlocked(RuntimeError):
    """域名不在白名单 / 指向内网地址"""


def _is_private_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return True
    return False


def host_allowed(host: str) -> bool:
    host = (host or "").lower().strip(".")
    if not host:
        return False
    for domain in BROWSER_ALLOWED_DOMAINS:
        domain = domain.lower().lstrip(".")
        if host == domain or host.endswith("." + domain):
            return True
    return False


def check_url(url: str) -> dict:
    """校验协议 + 域名白名单 + 内网地址；返回 {ok, url, host, error}"""
    raw = (url or "").strip()
    if not raw:
        return {"ok": False, "error": "网址为空"}
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        return {"ok": False, "error": f"只支持 http/https，收到 {parsed.scheme or '空'}"}
    host = (parsed.hostname or "").lower()
    if not host:
        return {"ok": False, "error": "网址里没有域名"}
    if not host_allowed(host):
        return {"ok": False, "host": host,
                "error": (f"域名 {host} 不在只读白名单里；可在 .env 的 "
                          "BROWSER_ALLOWED_DOMAINS 里添加后再试")}
    if not BROWSER_ALLOW_LOCAL and _is_private_host(host):
        return {"ok": False, "host": host,
                "error": f"域名 {host} 解析到内网地址，已拒绝访问"}
    return {"ok": True, "url": parsed.geturl(), "host": host, "error": ""}


_TAG_DROP = re.compile(r"<(script|style|noscript|svg|canvas|iframe)\b.*?</\1>",
                       re.I | re.S)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_META_DESC = re.compile(
    r'<meta[^>]+name=["\']description["\'][^>]+content=["\'](.*?)["\']', re.I | re.S)
_BLOCK_END = re.compile(r"</(p|div|li|tr|h[1-6]|section|article|blockquote|pre)>", re.I)
_BR = re.compile(r"<br\s*/?>", re.I)
_TAGS = re.compile(r"<[^>]+>")
_SPACES = re.compile(r"[ \t\u00a0]+")
_BLANKS = re.compile(r"\n{3,}")
_CJK = re.compile(r"[\u4e00-\u9fff]")


def html_to_text(html: str) -> str:
    """无第三方解析器的正文抽取：去脚本样式、按块换行、反转义、压空白"""
    text = _TAG_DROP.sub(" ", html or "")
    text = _BLOCK_END.sub("\n", text)
    text = _BR.sub("\n", text)
    text = _TAGS.sub(" ", text)
    text = unescape(text)
    text = _SPACES.sub(" ", text)
    lines = []
    last = None
    for line in text.split("\n"):
        line = line.strip()
        if not line or line == last:
            continue
        lines.append(line)
        last = line
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def page_title(html: str) -> str:
    m = _TITLE.search(html or "")
    if m:
        title = _SPACES.sub(" ", unescape(_TAGS.sub("", m.group(1)))).strip()
        if title:
            return title[:120]
    m = _META_DESC.search(html or "")
    return "未命名页面"


def _terms(query: str) -> list:
    """把查询拆成关键词：英文按词，中文按二字滑窗"""
    q = (query or "").strip().lower()
    if not q:
        return []
    terms = set(re.findall(r"[a-z0-9_]{2,}", q))
    cjk = "".join(_CJK.findall(q))
    for i in range(len(cjk) - 1):
        terms.add(cjk[i:i + 2])
    if cjk and len(cjk) <= 6:
        terms.add(cjk)
    return [t for t in terms if t]


def _score(text: str, terms: list) -> float:
    if not terms:
        return 0.0
    low = text.lower()
    hit = sum(1 for t in terms if t in low)
    return hit / len(terms)


def _highlight(text: str, terms: list) -> str:
    out = text
    for term in sorted(terms, key=len, reverse=True):
        if not term:
            continue
        out = re.sub(re.escape(term), f"【{term}】", out, flags=re.I)
    return out


def _pick(text: str, terms: list, max_chars: int) -> str:
    """有查询词时按段落覆盖度挑；没有就顺序截取"""
    if len(text) <= max_chars and not terms:
        return text
    paras = [p for p in text.split("\n") if p.strip()]
    if terms:
        scored = sorted(((_score(p, terms), i, p) for i, p in enumerate(paras)),
                        key=lambda x: (-x[0], x[1]))
        best = [p for s, _i, p in scored if s >= 0.25][:8]
        if best:
            return _highlight("\n".join(best), terms)[:max_chars]
        return _highlight("\n".join(paras[:6]), terms)[:max_chars]
    return text[:max_chars]


def _http_get(url: str) -> dict:
    """手动跟随重定向，每一跳都重新过白名单，避免被跳到内网"""
    session = requests.Session()
    session.headers.update({"User-Agent": _UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7"})
    current = url
    for _ in range(_MAX_REDIRECTS + 1):
        check = check_url(current)
        if not check["ok"]:
            raise BrowserBlocked(check["error"])
        resp = session.get(current, timeout=BROWSER_TIMEOUT, allow_redirects=False,
                           stream=True)
        if resp.is_redirect:
            target = urljoin(current, resp.headers.get("Location", ""))
            resp.close()
            current = target
            continue
        body = bytearray()
        for chunk in resp.iter_content(65536):
            body.extend(chunk)
            if len(body) > BROWSER_MAX_BYTES:
                del body[BROWSER_MAX_BYTES:]
                break
        encoding = resp.encoding or "utf-8"
        return {
            "status": resp.status_code,
            "headers": dict(resp.headers),
            "encoding": encoding,
            "body": bytes(body),
            "url": current,
        }
    raise BrowserBlocked("重定向次数过多")


def _browser_exe() -> str:
    if BROWSER_BROWSER_EXE and os.path.isfile(BROWSER_BROWSER_EXE):
        return BROWSER_BROWSER_EXE
    for name in ("msedge", "chrome", "chromium"):
        path = shutil.which(name)
        if path:
            return path
    for path in (
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ):
        if os.path.isfile(path):
            return path
    return ""


def render_dom(url: str, timeout: int = 40) -> dict:
    """用本机 Edge/Chrome 的 headless 模式执行 JS 后取 DOM，不点页面。"""
    check = check_url(url)
    if not check["ok"]:
        return {"ok": False, "error": check["error"]}
    exe = _browser_exe()
    if not exe:
        return {"ok": False, "error": "本机没找到 Edge/Chrome，无法动态渲染"}
    os.makedirs(LOG_DIR, exist_ok=True)
    import tempfile
    profile = tempfile.mkdtemp(prefix="andy_render_")
    cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run",
           "--no-default-browser-check", "--hide-scrollbars",
           f"--user-data-dir={profile}", "--virtual-time-budget=4000",
           "--dump-dom", check["url"]]
    try:
        proc = subprocess.run(cmd, timeout=timeout, capture_output=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return {"ok": False, "error": f"动态渲染失败：{e}"}
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    html = (proc.stdout or b"").decode("utf-8", "replace").strip()
    if not html:
        tail = (proc.stderr or b"")[-200:].decode("utf-8", "ignore")
        return {"ok": False, "error": f"动态渲染没有输出（退出码 {proc.returncode}）{tail}"}
    return {"ok": True, "html": html, "bytes": len(html.encode("utf-8"))}


def screenshot(url: str, path: str = None) -> dict:
    """headless 截图（只打开页面，不点击）。没有 Edge/Chrome 时明确返回不可用"""
    check = check_url(url)
    if not check["ok"]:
        return {"ok": False, "error": check["error"]}
    exe = _browser_exe()
    if not exe:
        return {"ok": False, "error": "本机没找到 Edge/Chrome，无法截图；正文摘取仍可用"}
    os.makedirs(LOG_DIR, exist_ok=True)
    target = path or os.path.join(
        LOG_DIR, f"web_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
    cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars",
           "--no-first-run", "--no-default-browser-check",
           "--window-size=1280,900", f"--screenshot={target}", check["url"]]
    try:
        proc = subprocess.run(cmd, timeout=40, capture_output=True,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        return {"ok": False, "error": f"截图失败：{e}"}
    if not os.path.isfile(target) or os.path.getsize(target) == 0:
        tail = (proc.stderr or b"")[-200:].decode("utf-8", "ignore")
        return {"ok": False, "error": f"截图没有生成（退出码 {proc.returncode}）{tail}"}
    return {"ok": True, "path": target, "bytes": os.path.getsize(target)}


def _log(entry: dict) -> None:
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        line = json.dumps(entry, ensure_ascii=False, default=str)
        with _LOG_LOCK:
            with open(os.path.join(LOG_DIR, "browser.jsonl"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception as e:
        logger.warning("[browser] 记录失败: %s", e)


def history(limit: int = 20) -> list:
    path = os.path.join(LOG_DIR, "browser.jsonl")
    if not os.path.isfile(path):
        return []
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows[-limit:][::-1]


def fetch(url: str, query: str = "", max_chars: int = None,
          want_screenshot: bool = False, dynamic: bool = False) -> dict:
    """只读读一页：返回标题、正文摘录、来源链接、可选截图路径"""
    check = check_url(url)
    if not check["ok"]:
        return {"ok": False, "error": check["error"], "host": check.get("host", "")}
    started = time.perf_counter()
    try:
        page = _http_get(check["url"])
    except BrowserBlocked as e:
        return {"ok": False, "error": str(e)}
    except requests.RequestException as e:
        return {"ok": False, "error": f"请求失败：{e}"}
    if page["status"] >= 400:
        return {"ok": False, "error": f"网页返回 {page['status']}", "url": page["url"]}
    ctype = (page["headers"].get("Content-Type") or "").lower()
    if "html" not in ctype and "text" not in ctype:
        return {"ok": False, "error": f"不是网页正文（{ctype or '未知类型'}），不解析"}
    html = page["body"].decode(page["encoding"], errors="replace")
    final_url = page["url"]
    title = page_title(html)
    text = html_to_text(html)
    rendered = False
    # 静态抓取几乎没内容（SPA / JS 渲染）时自动改用 headless DOM
    if dynamic or len(text) < 200:
        dom = render_dom(final_url)
        if dom.get("ok"):
            dom_text = html_to_text(dom["html"])
            if len(dom_text) > len(text):
                html, text = dom["html"], dom_text
                title = page_title(html) or title
                rendered = True
    terms = _terms(query)
    body = _pick(text, terms, max_chars or BROWSER_MAX_CHARS)
    shot = screenshot(final_url) if want_screenshot else None
    entry = {
        "ts": datetime.now().isoformat(timespec="seconds"),
        "url": final_url,
        "title": title,
        "chars": len(text),
        "query": query,
        "screenshot": (shot or {}).get("path") if shot and shot.get("ok") else "",
        "elapsed_ms": int((time.perf_counter() - started) * 1000),
    }
    _log(entry)
    out = {
        "ok": True,
        "title": title,
        "url": final_url,
        "host": urlparse(final_url).hostname,
        "text": body,
        "chars": len(text),
        "rendered": rendered,
        "truncated": len(body) < len(text),
        "citation": f"[{title}]({final_url})",
        "elapsed_ms": entry["elapsed_ms"],
        "read_only": True,
    }
    if shot is not None:
        out["screenshot"] = shot
    return out


def health_check() -> bool:
    return bool(BROWSER_ALLOWED_DOMAINS)


if __name__ == "__main__":
    import sys
    target = sys.argv[1] if len(sys.argv) > 1 else "https://docs.python.org/3/"
    print(json.dumps(fetch(target, query=sys.argv[2] if len(sys.argv) > 2 else ""),
                     ensure_ascii=False, indent=2)[:2000])
