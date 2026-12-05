// مكتبة قاعدة البيانات المشتركة (TypeScript): تعريف الجداول واتصال Drizzle.
// ملاحظة: خادم API الفعلي مكتوب بـ Python ويتصل عبر psycopg (python/db.py)؛
// هذه المكتبة هي "المرجع" لشكل الجداول وتُستخدم لأدوات قاعدة البيانات فقط.
import { drizzle } from "drizzle-orm/node-postgres";
import pg from "pg";
import * as schema from "./schema";

const { Pool } = pg;

// التوقف فورًا إن لم يُحدَّد رابط قاعدة البيانات بدل فشل غامض لاحقًا.
if (!process.env.DATABASE_URL) {
  throw new Error(
    "DATABASE_URL must be set. Did you forget to provision a database?",
  );
}

// مجموعة اتصالات PostgreSQL وكائن Drizzle المرتبط بالجداول.
export const pool = new Pool({ connectionString: process.env.DATABASE_URL });
export const db = drizzle(pool, { schema });

export * from "./schema";
