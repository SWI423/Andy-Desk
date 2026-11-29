"""
知识空间 rag.py
- 文档增量导入：PDF / DOCX / MD / TXT
- 按空间（软考/求职/Baymax/课程）分块存取
- 回答时给出 [文档#片段] 来源，便于核对
"""

import hashlib
import os
import re
from pathlib import Path

import config
from core import db

KNOWLEDGE_SPACES = ("软考", "求职", "Baymax", "课程")
CHUNK_SIZE = 520
CHUNK_OVERLAP = 80


def _now() -> str:
    return db.now_iso()


def _read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in (".md", ".txt"):
        raw = path.read_bytes()
        for enc in ("utf-8", "utf-8-sig", "gb18030"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        raise ValueError("文本编码无法识别，请转成 UTF-8")
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError("缺少 pypdf，请先安装 pypdf")
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError:
            raise RuntimeError("缺少 python-docx，请先安装 python-docx")
        doc = Document(str(path))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return "\n".join(parts)
    raise ValueError("只支持 PDF / DOCX / MD / TXT")


def _clean_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _chunk_text(text: str, size: int = CHUNK_SIZE,
                overlap: int = CHUNK_OVERLAP) -> list:
    """按长度切块，尽量在句号/问号/换行处断开，保证片段可独立阅读。"""
    text = _clean_text(text)
    if not text:
        return []
    chunks, start, n = [], 0, len(text)
    while start < n:
        end = min(start + size, n)
        if end < n:
            window = text[start + size // 2:end]
            cut = max(window.rfind("。"), window.rfind("！"),
                      window.rfind("？"), window.rfind("\n"))
            if cut >= 0:
                end = start + size // 2 + cut + 1
        part = text[start:end].strip()
        if part:
            chunks.append(part)
        if end >= n:
            break
        start = max(start + 1, end - overlap)
    return chunks


def _doc_rows(space: str = None):
    if space:
        return db.query(
            "SELECT * FROM knowledge_docs WHERE space=? ORDER BY id DESC", (space,))
    return db.query("SELECT * FROM knowledge_docs ORDER BY id DESC")


def import_file(path: str, space: str = "课程", title: str = None) -> dict:
    """导入或更新一份文档；同一空间内相同内容不会重复入库。"""
    p = Path(path)
    if not p.exists() or not p.is_file():
        return {"ok": False, "error": "文件不存在"}
    if space not in KNOWLEDGE_SPACES:
        return {"ok": False, "error": f"空间必须是：{'/'.join(KNOWLEDGE_SPACES)}"}
    raw = p.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()

    same = db.query_one(
        "SELECT * FROM knowledge_docs WHERE space=? AND sha256=?", (space, digest))
    if same:
        return {"ok": True, "action": "duplicate", "id": same["id"],
                "title": same["title"], "chunks": _chunk_count(same["id"])}

    try:
        text = _read_text(p)
    except Exception as e:
        return {"ok": False, "error": str(e)}
    chunks = _chunk_text(text)
    if not chunks:
        return {"ok": False, "error": "没有抽取到可读文字"}

    title = (title or p.stem).strip() or p.stem
    abs_path = str(p.resolve())
    previous = db.query_one(
        "SELECT * FROM knowledge_docs WHERE space=? AND path=?", (space, abs_path))
    now = _now()
    if previous:
        db.execute(
            """UPDATE knowledge_docs
               SET title=?, filename=?, sha256=?, chars=?, updated_at=?
               WHERE id=?""",
            (title, p.name, digest, len(text), now, previous["id"]),
        )
        db.execute("DELETE FROM knowledge_chunks WHERE doc_id=?", (previous["id"],))
        doc_id, action = previous["id"], "updated"
    else:
        doc_id = db.execute(
            """INSERT INTO knowledge_docs
               (space, title, filename, path, sha256, chars, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (space, title, p.name, abs_path, digest, len(text), now, now),
        )
        action = "created"

    db.executemany(
        "INSERT INTO knowledge_chunks(doc_id, seq, text, created_at) VALUES(?,?,?,?)",
        [(doc_id, i + 1, chunk, now) for i, chunk in enumerate(chunks)],
    )
    return {"ok": True, "action": action, "id": doc_id, "title": title,
            "space": space, "chars": len(text), "chunks": len(chunks)}


def _chunk_count(doc_id: int) -> int:
    row = db.query_one("SELECT COUNT(*) AS n FROM knowledge_chunks WHERE doc_id=?", (doc_id,))
    return int(row["n"]) if row else 0


def list_docs(space: str = None) -> list:
    rows = _doc_rows(space)
    for r in rows:
        r["chunks"] = _chunk_count(r["id"])
    return rows


def get_chunks(doc_id: int, limit: int = 50) -> list:
    return db.query(
        "SELECT * FROM knowledge_chunks WHERE doc_id=? ORDER BY seq LIMIT ?",
        (int(doc_id), limit),
    )


def delete_doc(doc_id: int) -> dict:
    row = db.query_one("SELECT * FROM knowledge_docs WHERE id=?", (int(doc_id),))
    if not row:
        return {"ok": False, "error": "没找到这份文档"}
    db.execute("DELETE FROM knowledge_docs WHERE id=?", (int(doc_id),))
    return {"ok": True, "id": int(doc_id)}


def _terms(text: str) -> set:
    cn = set(re.findall(r"[\u4e00-\u9fff]", text or ""))
    en = {w.lower() for w in re.findall(r"[a-zA-Z]{2,}", text or "")}
    return cn | en


def _score(query: str, content: str) -> float:
    q = _terms(query)
    if not q:
        return 0.0
    c = _terms(content)
    coverage = len(q & c) / len(q)
    phrase = 0.15 if (query or "").strip() and query.strip() in (content or "") else 0.0
    return min(1.0, coverage * 0.75 + phrase + (0.1 if len(q & c) >= 3 else 0.0))


def search_knowledge(query: str, top_k: int = 3, space: str = None,
                     min_score: float = 0.18) -> list:
    """关键词检索片段；不调用在线 embedding，离线也能用。"""
    query = (query or "").strip()
    if not query:
        return []
    rows = db.query(
        """SELECT c.id, c.doc_id, c.seq, c.text, d.title, d.space, d.filename
           FROM knowledge_chunks c JOIN knowledge_docs d ON d.id=c.doc_id
           WHERE (? IS NULL OR d.space=?)
           ORDER BY d.id DESC, c.seq""",
        (space, space),
    )
    hits = []
    for r in rows:
        score = _score(query, r["text"])
        if score >= min_score:
            r = dict(r)
            r["score"] = round(score, 3)
            r["citation"] = f"[{r['title']}#{r['seq']}]"
            hits.append(r)
    hits.sort(key=lambda x: (-x["score"], x["doc_id"], x["seq"]))
    return hits[:max(1, int(top_k))]


def knowledge_stats() -> dict:
    docs = db.query_one("SELECT COUNT(*) AS n FROM knowledge_docs")
    chunks = db.query_one("SELECT COUNT(*) AS n FROM knowledge_chunks")
    spaces = {s: 0 for s in KNOWLEDGE_SPACES}
    for r in db.query("SELECT space, COUNT(*) AS n FROM knowledge_docs GROUP BY space"):
        spaces[r["space"]] = r["n"]
    return {"docs": int(docs["n"] if docs else 0),
            "chunks": int(chunks["n"] if chunks else 0),
            "spaces": spaces}


def health_check() -> bool:
    return True
