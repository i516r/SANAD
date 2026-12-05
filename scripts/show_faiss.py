"""عرض قاعدة المتجهات FAISS للمناقشة: إحصاءاتها، ثم بحث حي عن أي سؤال.

التشغيل من جذر المشروع:
    .venv\Scripts\python.exe scripts\show_faiss.py
    .venv\Scripts\python.exe scripts\show_faiss.py "كيف أدير مخاطر مشروع؟"
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts" / "api-server"))
sys.stdout.reconfigure(encoding="utf-8")

from python.rag import _INDEX_DIR, _MODEL_NAME, _get_embeddings, ensure_index  # noqa: E402

store = ensure_index()
index = store.index
size_mb = sum(f.stat().st_size for f in _INDEX_DIR.glob("index.*")) / 1024 / 1024
print("=" * 64)
print("FAISS vector database")
print("=" * 64)
print(f"Index files      : {_INDEX_DIR}")
print(f"Size on disk     : {size_mb:.0f} MB (index.faiss + index.pkl)")
print(f"Index type       : {type(index).__name__} (exact search, L2 distance)")
print(f"Stored vectors   : {index.ntotal:,} (one per text part)")
print(f"Vector dimension : {index.d} numbers per text part")
print(f"Embedding model  : {_MODEL_NAME}")

queries = sys.argv[1:] or ["How do I build a risk register?", "كيف أختار منهجية مناسبة لمشروعي؟"]
for query in queries:
    vector = _get_embeddings().embed_query(query)
    print("\n" + "-" * 64)
    print(f"Question : {query}")
    print(f"As vector: [{', '.join(f'{v:.3f}' for v in vector[:6])}, ...] ({len(vector)} numbers)")
    started = time.perf_counter()
    matches = store.similarity_search_with_score(query, k=5)
    print(f"Search time: {(time.perf_counter() - started) * 1000:.0f} ms over {index.ntotal:,} vectors")
    print("Top 5 closest parts (smaller distance = closer meaning):")
    for rank, (doc, distance) in enumerate(matches, 1):
        excerpt = " ".join(doc.page_content.split())[:90]
        print(f"  {rank}. distance {distance:6.2f} | {doc.metadata.get('title', '?')}")
        print(f"     {excerpt}...")
