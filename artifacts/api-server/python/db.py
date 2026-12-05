"""مساعدات اتصال صغيرة بـ psycopg لمخطط PostgreSQL القائم."""

from __future__ import annotations

import os
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg
from psycopg.rows import dict_row


def connect() -> psycopg.Connection[dict[str, Any]]:
    """فتح اتصال يعيد الصفوف كقواميس، مع دعم DSN النشر أو إعدادات psycopg الافتراضية."""
    dsn = os.environ.get("DATABASE_URL")
    if dsn:
        return psycopg.connect(dsn, row_factory=dict_row)
    return psycopg.connect(row_factory=dict_row)


@contextmanager
def connection() -> Iterator[psycopg.Connection[dict[str, Any]]]:
    """توفير اتصال ضمن معاملة: commit عند النجاح وrollback عند الاستثناء ثم إغلاقه دائمًا."""
    conn = connect()
    try:
        with conn.transaction():
            yield conn
    finally:
        conn.close()