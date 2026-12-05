// جدول جلسات الدخول: كل تسجيل دخول ينشئ جلسة مرتبطة بكوكي في المتصفح.
// نخزّن SHA-256 للتوكن فقط، فلو تسرّبت قاعدة البيانات لا يمكن استخدام التوكنات.
import { createInsertSchema } from "drizzle-zod";
import { index, pgTable, text, timestamp, uuid } from "drizzle-orm/pg-core";
import { z } from "zod/v4";
import { usersTable } from "./users";

export const sessionsTable = pgTable("sessions", {
  id: uuid("id").defaultRandom().primaryKey(), // معرّف الجلسة
  // صاحب الجلسة؛ حذف المستخدم يحذف جلساته تلقائيًا (cascade).
  userId: uuid("user_id").notNull().references(() => usersTable.id, { onDelete: "cascade" }),
  tokenHash: text("token_hash").notNull().unique(), // تجزئة توكن الكوكي
  expiresAt: timestamp("expires_at", { withTimezone: true }).notNull(), // وقت انتهاء الجلسة
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(), // وقت الإنشاء
}, table => [
  // فهارس لتسريع البحث عن جلسات المستخدم وتنظيف الجلسات المنتهية.
  index("sessions_user_id_idx").on(table.userId),
  index("sessions_expires_at_idx").on(table.expiresAt),
]);

// مخطط Zod للإدخال وأنواع TypeScript للجدول.
export const insertSessionSchema = createInsertSchema(sessionsTable).omit({ id: true, createdAt: true });
export type InsertSession = z.infer<typeof insertSessionSchema>;
export type Session = typeof sessionsTable.$inferSelect;