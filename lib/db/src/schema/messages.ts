// جدول الرسائل: رسائل المستخدم وردود المستشار داخل كل محادثة.
import { createInsertSchema } from "drizzle-zod";
import { boolean, index, jsonb, pgEnum, pgTable, text, timestamp, uuid } from "drizzle-orm/pg-core";
import { z } from "zod/v4";
import { conversationsTable } from "./conversations";

// دور الرسالة: user = سؤال المستخدم، assistant = رد المستشار.
export const messageRole = pgEnum("message_role", ["user", "assistant"]);
// مصدر معرفي استُخدم في الرد (عنوان المرجع وفئته) ويظهر تحت الرد في الواجهة.
export type MessageSource = { title: string; category: string };

export const messagesTable = pgTable("messages", {
  id: uuid("id").defaultRandom().primaryKey(), // معرّف الرسالة
  // المحادثة التابعة لها؛ حذف المحادثة يحذف رسائلها.
  conversationId: uuid("conversation_id").notNull().references(() => conversationsTable.id, { onDelete: "cascade" }),
  role: messageRole("role").notNull(), // من كتب الرسالة
  content: text("content").notNull(), // نص الرسالة (Markdown في ردود المستشار)
  sources: jsonb("sources").$type<MessageSource[] | null>(), // المراجع المسترجعة (لردود المستشار فقط)
  // هل اكتمل رد المستشار على هذا السؤال؟ يُستخدم لإظهار زر "إعادة المحاولة" عند الفشل.
  responseComplete: boolean("response_complete").notNull().default(false),
  // "قفل" مؤقت يمنع توليد ردّين لنفس السؤال في وقت واحد (مثلًا ضغطتين متتاليتين).
  processingToken: uuid("processing_token"),
  processingLeaseUntil: timestamp("processing_lease_until", { withTimezone: true }), // انتهاء القفل
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(), // وقت الإرسال
}, table => [
  // فهرس لقراءة رسائل المحادثة بالترتيب الزمني بسرعة.
  index("messages_conversation_created_at_idx").on(table.conversationId, table.createdAt),
  // فهرس للبحث عن الأقفال المنتهية.
  index("messages_processing_lease_idx").on(table.processingLeaseUntil),
]);

// مخطط Zod للإدخال وأنواع TypeScript للجدول.
export const insertMessageSchema = createInsertSchema(messagesTable).omit({
  id: true, createdAt: true, responseComplete: true, processingToken: true, processingLeaseUntil: true,
});
export type InsertMessage = z.infer<typeof insertMessageSchema>;
export type Message = typeof messagesTable.$inferSelect;