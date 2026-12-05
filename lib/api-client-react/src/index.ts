// نقطة تصدير مكتبة العميل: hooks جاهزة لـ React Query (مثل useGetAdvisorStatus)
// مولّدة تلقائيًا من openapi.yaml، مع دالة الطلب المخصصة custom-fetch.
// لا تعدّل ملفات generated/ يدويًا؛ أعد توليدها بأمر codegen.
export * from "./generated/api";
export * from "./generated/api.schemas";
export { setBaseUrl, setAuthTokenGetter } from "./custom-fetch";
export type { AuthTokenGetter } from "./custom-fetch";
