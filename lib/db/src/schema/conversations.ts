// جدول المحادثات: كل مستخدم يملك عدة محادثات خاصة به تظهر في القائمة الجانبية.
import { createInsertSchema } from "drizzle-zod";
import { index, pgTable, text, timestamp, uuid } from "drizzle-orm/pg-core";
import { z } from "zod/v4";
import { usersTable } from "./users";

export const conversationsTable = pgTable("conversations", {
  id: uuid("id").defaultRandom().primaryKey(), // معرّف المحادثة
  // صاحب المحادثة؛ حذف المستخدم يحذف محادثاته.
  userId: uuid("user_id").notNull().references(() => usersTable.id, { onDelete: "cascade" }),
  title: text("title").notNull().default(""), // عنوان المحادثة (فارغ حتى أول رسالة)
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(), // وقت الإنشاء
  updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(), // آخر نشاط (للترتيب)
}, table => [
  // فهرس لعرض محادثات المستخدم مرتبة من الأحدث بسرعة.
  index("conversations_user_id_updated_at_idx").on(table.userId, table.updatedAt),
]);

// مخطط Zod للإدخال وأنواع TypeScript للجدول.
export const insertConversationSchema = createInsertSchema(conversationsTable).omit({ id: true, createdAt: true, updatedAt: true });
export type InsertConversation = z.infer<typeof insertConversationSchema>;
export type Conversation = typeof conversationsTable.$inferSelect;