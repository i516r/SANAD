"""اختبارات بناء فهرس البحث وتحديثه الجزئي، في مجلد مؤقت وبنموذج تضمين وهمي.

لا تلمس الفهرس الحقيقي ولا تحمّل النموذج؛ تتحقق أن تعديل ملف واحد يعيد فهرسة
ذلك الملف فقط، وأن الملفات المحذوفة تختفي من نتائج البحث.
"""

from __future__ import annotations

import hashlib

import pytest
from langchain_core.embeddings import Embeddings

from . import rag


class _CountingEmbeddings(Embeddings):
    """تضمين وهمي ثابت (من بصمة النص) يعدّ كم نصًا طُلب تضمينه."""

    def __init__(self) -> None:
        self.embedded = 0

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.encode()).digest()
        return [byte / 255 for byte in digest[:16]]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.embedded += len(texts)
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """مجلد معرفة وفهرس مؤقتان، ونموذج وهمي بدل FastEmbed."""
    knowledge = tmp_path / "knowledge"
    knowledge.mkdir()
    index_dir = tmp_path / "index"
    embeddings = _CountingEmbeddings()
    monkeypatch.setattr(rag, "_KNOWLEDGE_DIR", knowledge)
    monkeypatch.setattr(rag, "_INDEX_DIR", index_dir)
    monkeypatch.setattr(rag, "_MANIFEST_PATH", index_dir / "manifest.json")
    monkeypatch.setattr(rag, "_get_embeddings", lambda: embeddings)
    monkeypatch.setattr(rag, "_vector_store", None)
    return knowledge, embeddings


def _write(knowledge, name, body):
    (knowledge / name).write_text(f"# {name}\nCategory: Test\n\n{body}\n", encoding="utf-8")


def _sources(store) -> set[str]:
    return {store.docstore.search(i).metadata["source"] for i in store.index_to_docstore_id.values()}


def _reload():
    """محاكاة إعادة تشغيل السيرفر: نسيان الفهرس المحمّل ثم تحميله من القرص."""
    rag._vector_store = None
    return rag.ensure_index()


def test_only_changed_files_are_reindexed(sandbox):
    """أول تشغيل يبني كل شيء؛ بعد التعديل تُضمَّن مقاطع الملفات المتغيرة والجديدة فقط."""
    knowledge, embeddings = sandbox
    _write(knowledge, "a.md", "alpha")
    _write(knowledge, "b.md", "beta")
    _write(knowledge, "c.md", "gamma")
    assert _sources(rag.ensure_index()) == {"a.md", "b.md", "c.md"}
    assert embeddings.embedded == 3

    embeddings.embedded = 0
    assert _sources(_reload()) == {"a.md", "b.md", "c.md"}
    assert embeddings.embedded == 0  # لا تغيير: لا إعادة تضمين

    _write(knowledge, "b.md", "beta, edited")
    _write(knowledge, "d.md", "delta")
    (knowledge / "c.md").unlink()
    store = _reload()
    assert _sources(store) == {"a.md", "b.md", "d.md"}
    assert embeddings.embedded == 2  # b المعدّل وd الجديد فقط
    texts = [store.docstore.search(i).page_content for i in store.index_to_docstore_id.values()]
    assert any("beta, edited" in text for text in texts)
    assert not any(text.endswith("beta\n") or "gamma" in text for text in texts)


def test_changed_settings_force_full_rebuild(sandbox, monkeypatch):
    """تغيير إعدادات التقطيع يبطل الفهرس المحفوظ فيُبنى كاملًا من جديد."""
    knowledge, embeddings = sandbox
    _write(knowledge, "a.md", "alpha")
    _write(knowledge, "b.md", "beta")
    rag.ensure_index()
    embeddings.embedded = 0
    monkeypatch.setattr(rag, "_CHUNK_OVERLAP", rag._CHUNK_OVERLAP + 1)
    _reload()
    assert embeddings.embedded == 2
