// جدول المستخدمين: حساب واحد لكل بريد ورقم جوال.
// كلمة المرور لا تُخزَّن أبدًا؛ نخزّن ناتج scrypt (hash) والملح (salt) فقط.
import { createInsertSchema } from "drizzle-zod";
import { pgTable, text, timestamp, uniqueIndex, uuid } from "drizzle-orm/pg-core";
import { z } from "zod/v4";

export const usersTable = pgTable("users", {
  id: uuid("id").defaultRandom().primaryKey(), // معرّف عشوائي فريد للمستخدم
  email: text("email").notNull(), // البريد الإلكتروني (يُحفظ بأحرف صغيرة)
  phone: text("phone").notNull(), // رقم الجوال بصيغة دولية
  passwordHash: text("password_hash").notNull(), // تجزئة كلمة المرور
  passwordSalt: text("password_salt").notNull(), // الملح المستخدم في التجزئة
  createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(), // وقت إنشاء الحساب
}, table => [
  // فهارس فريدة تمنع تسجيل نفس البريد أو نفس الجوال مرتين.
  uniqueIndex("users_email_unique").on(table.email),
  uniqueIndex("users_phone_unique").on(table.phone),
]);

// مخطط Zod للإدخال (بدون الحقول التي تولّدها قاعدة البيانات) وأنواع TypeScript للجدول.
export const insertUserSchema = createInsertSchema(usersTable).omit({ id: true, createdAt: true });
export type InsertUser = z.infer<typeof insertUserSchema>;
export type User = typeof usersTable.$inferSelect;