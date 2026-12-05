"""نسخ قاعدة المتجهات FAISS إلى قاعدة PostgreSQL باسم sanad_faiss لعرضها في DataGrip.

FAISS ملف فهرس وليس خادم قاعدة بيانات، فلا يتصل به DataGrip مباشرة. هذا السكربت
ينسخ محتواه (المقاطع ومصادرها ومتجهاتها) إلى جداول PostgreSQL للعرض فقط؛
الموقع نفسه يبقى يبحث في FAISS. يستخدم بيانات الاتصال نفسها في DATABASE_URL.

التشغيل من جذر المشروع (أعد تشغيله بعد إضافة ملفات معرفة جديدة):
    .venv\Scripts\python.exe scripts\export_faiss_db.py
"""

from __future__ import annotations

import os
import re
import sys
from collections import Counter
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "artifacts" / "api-server"))
sys.stdout.reconfigure(encoding="utf-8")
load_dotenv(ROOT / ".env")

from python.rag import _CHUNK_OVERLAP, _CHUNK_SIZE, _MODEL_NAME, ensure_index  # noqa: E402

TARGET = "sanad_faiss"
url = os.environ["DATABASE_URL"]
target_url = re.sub(r"/[^/?]+(\?|$)", rf"/{TARGET}\1", url.rsplit("@", 1)[1], count=1)
target_url = url.rsplit("@", 1)[0] + "@" + target_url
admin_url = target_url.replace(f"/{TARGET}", "/postgres", 1)

store = ensure_index()
index = store.index
vectors = index.reconstruct_n(0, index.ntotal)  # float32 بحجم (عدد المقاطع × 384)

with psycopg.connect(admin_url, autocommit=True) as conn:
    if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (TARGET,)).fetchone():
        conn.execute(f"CREATE DATABASE {TARGET}")

chunks, per_file, file_meta = [], Counter(), {}
for vector_id, doc_id in store.index_to_docstore_id.items():
    doc = store.docstore.search(doc_id)
    meta = doc.metadata
    source = meta.get("source", "")
    per_file[source] += 1
    file_meta[source] = (meta.get("title"), meta.get("category"), source.rpartition("/")[0] or "(root)")
    chunks.append((vector_id, source, meta.get("title"), meta.get("category"),
                   meta.get("start_index"), len(doc.page_content), doc.page_content))

with psycopg.connect(target_url) as conn:
    conn.execute("""
    DROP TABLE IF EXISTS vectors, chunks, files, index_info;
    CREATE TABLE index_info (key text PRIMARY KEY, value text NOT NULL);
    CREATE TABLE files (
        source text PRIMARY KEY, title text, category text, folder text, chunk_count integer NOT NULL
    );
    CREATE TABLE chunks (
        vector_id integer PRIMARY KEY, source text NOT NULL REFERENCES files(source),
        title text, category text, start_index integer, length integer NOT NULL, text text NOT NULL
    );
    CREATE TABLE vectors (
        vector_id integer PRIMARY KEY REFERENCES chunks(vector_id),
        dimensions integer NOT NULL, preview text NOT NULL, embedding real[] NOT NULL
    );
    COMMENT ON TABLE chunks IS 'كل مقطع نصي مخزن في FAISS ومصدره';
    COMMENT ON TABLE vectors IS 'المتجه (384 رقمًا) لكل مقطع، بنفس رقمه في FAISS';
    CREATE INDEX chunks_source ON chunks(source);
    """)
    with conn.cursor() as cur:
        with cur.copy("COPY files FROM STDIN") as copy:
            for s, n in sorted(per_file.items()):
                copy.write_row((s, *file_meta[s], n))
        with cur.copy("COPY chunks FROM STDIN") as copy:
            for row in chunks:
                copy.write_row(row)
        with cur.copy("COPY vectors FROM STDIN") as copy:
            for vector_id, _, *_rest in chunks:
                vec = vectors[vector_id]
                copy.write_row((vector_id, len(vec), "[" + ", ".join(f"{v:.4f}" for v in vec[:8]) + ", ...]",
                                [float(v) for v in vec]))
        cur.executemany("INSERT INTO index_info VALUES (%s, %s)", [
            ("index_type", f"{type(index).__name__} (exact search, L2 distance)"),
            ("total_vectors", str(index.ntotal)),
            ("dimensions", str(index.d)),
            ("embedding_model", _MODEL_NAME),
            ("chunk_size", str(_CHUNK_SIZE)),
            ("chunk_overlap", str(_CHUNK_OVERLAP)),
            ("knowledge_files", str(len(per_file))),
        ])
print(f"Copied {index.ntotal:,} vectors from {len(per_file):,} files into the {TARGET} database")
