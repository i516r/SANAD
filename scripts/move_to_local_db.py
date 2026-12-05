"""نقل بيانات SANAD من قاعدة Neon إلى PostgreSQL المحلي.

في .env: OLD_DATABASE_URL = رابط Neon القديم، وDATABASE_URL = الرابط المحلي.
شغّله من جذر المشروع:
    python scripts/move_to_local_db.py
ينشئ القاعدة والجداول محليًا إن لم توجد، وينسخ الصفوف دون تكرار ما هو موجود.
"""

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

SCHEMA = """
DO $$ BEGIN
  CREATE TYPE message_role AS ENUM ('user', 'assistant');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE TABLE IF NOT EXISTS users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email text NOT NULL,
  phone text NOT NULL,
  password_hash text NOT NULL,
  password_salt text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS users_email_unique ON users (email);
CREATE UNIQUE INDEX IF NOT EXISTS users_phone_unique ON users (phone);
CREATE TABLE IF NOT EXISTS sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token_hash text NOT NULL UNIQUE,
  expires_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS sessions_user_id_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON sessions (expires_at);
CREATE TABLE IF NOT EXISTS conversations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversations_user_id_updated_at_idx ON conversations (user_id, updated_at);
CREATE TABLE IF NOT EXISTS messages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  role message_role NOT NULL,
  content text NOT NULL,
  sources jsonb,
  response_complete boolean NOT NULL DEFAULT false,
  processing_token uuid,
  processing_lease_until timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS messages_conversation_created_at_idx ON messages (conversation_id, created_at);
CREATE INDEX IF NOT EXISTS messages_processing_lease_idx ON messages (processing_lease_until);
"""

# ترتيب النسخ يحترم المفاتيح الأجنبية.
TABLES = ["users", "sessions", "conversations", "messages"]


def ensure_database(url: str) -> None:
    """إنشاء قاعدة البيانات المحلية إن لم تكن موجودة."""
    try:
        psycopg.connect(url).close()
        return
    except psycopg.OperationalError as exc:
        if "does not exist" not in str(exc):
            raise
    params = conninfo_to_dict(url)
    name = params["dbname"]
    with psycopg.connect(make_conninfo(url, dbname="postgres"), autocommit=True) as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    print(f"Created database {name}.")


def main() -> None:
    """تجهيز القاعدة المحلية وجداولها، ثم نسخ كل الصفوف من Neon إن وُجد رابطها."""
    source_url = os.environ.get("OLD_DATABASE_URL")
    target_url = os.environ.get("DATABASE_URL")
    # حماية: لا نكمل إن لم يكن الهدف قاعدة محلية.
    if not target_url:
        sys.exit("DATABASE_URL (local) is missing from .env.")
    if "neon.tech" in target_url:
        sys.exit("DATABASE_URL still points to Neon; set it to the local database first.")

    ensure_database(target_url)
    with psycopg.connect(target_url, row_factory=dict_row) as target:
        target.execute(SCHEMA)
        print("Local tables are ready.")
        if not source_url:
            print("OLD_DATABASE_URL not set; skipped copying data.")
            return
        with psycopg.connect(source_url, row_factory=dict_row) as source:
            # نسخ كل جدول صفًا صفًا؛ ON CONFLICT DO NOTHING يتخطى الصفوف الموجودة مسبقًا.
            for table in TABLES:
                rows = source.execute(sql.SQL("SELECT * FROM {}").format(sql.Identifier(table))).fetchall()
                copied = 0
                for row in rows:
                    # عمود المصادر من نوع JSON فيحتاج تغليفًا خاصًا عند الإدراج.
                    if table == "messages" and row.get("sources") is not None:
                        row["sources"] = Jsonb(row["sources"])
                    columns = list(row)
                    statement = sql.SQL("INSERT INTO {} ({}) VALUES ({}) ON CONFLICT DO NOTHING").format(
                        sql.Identifier(table),
                        sql.SQL(", ").join(map(sql.Identifier, columns)),
                        sql.SQL(", ").join(sql.Placeholder() * len(columns)),
                    )
                    copied += target.execute(statement, [row[c] for c in columns]).rowcount
                print(f"{table}: {copied} of {len(rows)} rows copied.")


if __name__ == "__main__":
    main()
