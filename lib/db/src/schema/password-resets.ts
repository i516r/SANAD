// جدول رموز استعادة كلمة المرور: رمز واحد فعّال لكل مستخدم يُرسل إلى بريده.
// نخزّن SHA-256 للرمز فقط، مع عدد المحاولات الخاطئة ووقت انتهاء الصلاحية.
import { integer, pgTable, text, timestamp, uuid } from "drizzle-orm/pg-core";
import { usersTable } from "./users";

export const passwordResetsTable = pgTable("password_resets", {
  // صاحب الرمز وهو المفتاح الأساسي؛ طلب رمز جديد يستبدل السابق، وحذف المستخدم يحذف رمزه.
  userId: uuid("user_id").primaryKey().references(() => usersTable.id, { onDelete: "cascade" }),
  codeHash: text("code_hash").notNull(), // تجزئة رمز التحقق
  attempts: integer("attempts").notNull().default(0), // عدد المحاولات الخاطئة
  expiresAt: timestamp("expires_at", { withTimezone: true }).notNull(), // وقت انتهاء الرمز
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(), // وقت الإنشاء
});

export type PasswordReset = typeof passwordResetsTable.$inferSelect;
