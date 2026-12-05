// إعداد drizzle-kit: يقرأ تعريف الجداول من src/schema ويطبّقه على PostgreSQL
// عند تشغيل `pnpm --filter @workspace/db run push` (للتطوير فقط).
import { defineConfig } from "drizzle-kit";
import path from "path";

if (!process.env.DATABASE_URL) {
  throw new Error("DATABASE_URL, ensure the database is provisioned");
}

export default defineConfig({
  schema: "./src/schema/index.ts",
  dialect: "postgresql",
  dbCredentials: {
    url: process.env.DATABASE_URL,
  },
});
