// جدول المرفقات: الملفات التي يرفقها المستخدم برسالته (PDF، Word، Excel، PowerPoint، صور).
import { customType, index, integer, pgTable, text, timestamp, uuid } from "drizzle-orm/pg-core";
import { messagesTable } from "./messages";

// محتوى الملف الثنائي (bytea في PostgreSQL).
const bytea = customType<{ data: Buffer }>({ dataType: () => "bytea" });

export const messageAttachmentsTable = pgTable("message_attachments", {
  id: uuid("id").defaultRandom().primaryKey(), // معرّف المرفق
  // الرسالة التابع لها؛ حذف الرسالة (أو محادثتها) يحذف مرفقاتها.
  messageId: uuid("message_id").notNull().references(() => messagesTable.id, { onDelete: "cascade" }),
  name: text("name").notNull(), // اسم الملف كما رفعه المستخدم
  kind: text("kind").notNull(), // طريقة إرساله للنموذج: image أو pdf أو text
  mediaType: text("media_type").notNull(), // نوع MIME
  size: integer("size").notNull(), // الحجم بالبايت
  position: integer("position").notNull().default(0), // ترتيبه بين مرفقات الرسالة
  data: bytea("data").notNull(), // محتوى الملف
  extractedText: text("extracted_text"), // النص المستخرج من Word/Excel/PowerPoint
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
}, table => [
  index("message_attachments_message_idx").on(table.messageId),
]);

export type MessageAttachment = typeof messageAttachmentsTable.$inferSelect;
