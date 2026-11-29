"""知识空间：导入、去重、检索与来源引用。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import db, rag


def _tmp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "knowledge_test.db"))
    monkeypatch.setattr(db, "_CONN", None)
    db.init_db()
    return db


def test_markdown_import_search_and_citation(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    p = tmp_path / "软考笔记.md"
    p.write_text("# 关键路径\n关键路径是项目网络图中最长的一条路径。", encoding="utf-8")
    r = rag.import_file(str(p), space="软考")
    assert r["ok"] and r["action"] == "created"
    assert r["chunks"] >= 1

    hits = rag.search_knowledge("关键路径 最长", top_k=1, space="软考")
    assert hits
    assert hits[0]["citation"].startswith("[软考笔记#")
    assert "最长" in hits[0]["text"]

    again = rag.import_file(str(p), space="软考")
    assert again["action"] == "duplicate"
    assert rag.knowledge_stats()["docs"] == 1


def test_docx_import_and_update_replaces_chunks(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    from docx import Document
    p = tmp_path / "求职笔记.docx"
    doc = Document()
    doc.add_paragraph("简历要突出 Java 后端项目经验。")
    doc.save(p)
    r = rag.import_file(str(p), space="求职")
    assert r["ok"] and r["action"] == "created"
    assert rag.list_docs("求职")[0]["chunks"] >= 1

    doc = Document()
    doc.add_paragraph("面试前复习 SpringBoot 与 MySQL 索引。")
    doc.save(p)
    r2 = rag.import_file(str(p), space="求职")
    assert r2["ok"] and r2["action"] == "updated"
    hits = rag.search_knowledge("MySQL 索引", top_k=1, space="求职")
    assert hits and "索引" in hits[0]["text"]


def test_pdf_import_extracts_text(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    fitz = pytest.importorskip("fitz", reason="生成测试 PDF 需要 PyMuPDF")
    p = tmp_path / "critical_path.pdf"
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Critical path is the longest path in a project network.")
    doc.save(p)
    doc.close()
    r = rag.import_file(str(p), space="软考")
    assert r["ok"] and r["chunks"] >= 1
    hits = rag.search_knowledge("longest path", top_k=1, space="软考")
    assert hits and "longest path" in hits[0]["text"]


def test_build_context_injects_citation(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    from core import embedding, memory
    monkeypatch.setattr(embedding, "_OVERRIDE", lambda texts: None)
    p = tmp_path / "软考笔记.md"
    p.write_text("关键路径是项目网络图中最长的一条路径。", encoding="utf-8")
    rag.import_file(str(p), space="软考")
    ctx = memory.build_context("关键路径 最长")
    assert "知识库摘录" in ctx["text"]
    assert "[软考笔记#" in ctx["text"]


def test_space_filter_and_delete(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path, monkeypatch)
    p1 = tmp_path / "A.md"
    p2 = tmp_path / "B.md"
    p1.write_text("软考重点：数据流图。", encoding="utf-8")
    p2.write_text("课程重点：概率论。", encoding="utf-8")
    rag.import_file(str(p1), space="软考")
    rag.import_file(str(p2), space="课程")
    assert len(rag.search_knowledge("重点", top_k=5, space="软考")) == 1
    assert rag.knowledge_stats()["docs"] == 2
    doc_id = rag.list_docs("软考")[0]["id"]
    assert rag.delete_doc(doc_id)["ok"]
    assert rag.list_docs("软考") == []
