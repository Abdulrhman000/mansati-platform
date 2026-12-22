/** نصوص الواجهة العربية (العربية أولاً، CLAUDE.md §5) ورسائل الأخطاء. */
import { ApiError } from "./api/client";

export const PLATFORM_NAME = "منصتي";

export const ROLE_NAMES: Record<string, string> = {
  system_admin: "مدير النظام",
  criterion_owner: "مالك معيار",
  evidence_contributor: "مساهم في الأدلة",
  reviewer: "مراجع",
};

export const STATUS_NAMES: Record<string, string> = {
  active: "نشط",
  disabled: "معطّل",
};

export const ERRORS = {
  network: "تعذر الاتصال بالخادم. تحقق من الشبكة وحاول مجدداً.",
  auth: "تعذر تسجيل الدخول. تحقق من البيانات وحاول مجدداً.",
  session: "انتهت الجلسة. سجّل الدخول مجدداً.",
  forbidden: "ليست لديك صلاحية لهذا الإجراء.",
  notFound: "العنصر المطلوب غير موجود.",
  conflict: "البريد مستخدم من قبل في هذه الجهة.",
  invalid: "البيانات المدخلة غير صالحة. راجعها وحاول مجدداً.",
  tooMany: "محاولات كثيرة. انتظر قليلاً ثم حاول مجدداً.",
  tooLarge: "الملف أكبر من الحد المسموح.",
  server: "حدث خطأ في الخادم. حاول لاحقاً.",
  unknown: "حدث خطأ غير متوقع.",
  linkInvalid: "الرابط غير صالح أو انتهت مدته أو استُخدم من قبل. اطلب رابطاً جديداً من مدير النظام.",
  linkMissing: "الرابط ناقص: لا يحمل رمزاً. افتح الرابط كما وصلك كاملاً.",
  passwordsDiffer: "كلمتا المرور غير متطابقتين.",
  ssoFailed: "تعذر إكمال الدخول عبر مزود الهوية. حاول مجدداً أو ادخل بكلمة المرور.",
  ssoUnavailable: "تعذر بدء الدخول عبر مزود الهوية.",
} as const;

const ARABIC = /[\u0600-\u06FF]/;

const arabicDetail = (error: ApiError): string | null =>
  error.detail && ARABIC.test(error.detail) ? error.detail : null;

/** رسالة عربية لأي خطأ. لا يُعرض نص الخادم إلا إن كان عربياً (رسائل سياسة كلمة المرور، ورفض سحب
 * آخر مدير نظام أو تعطيله بـ 409، Q-212). */
export function errorMessage(error: unknown, unauthorized: string = ERRORS.auth): string {
  if (!(error instanceof ApiError)) return ERRORS.unknown;
  switch (error.status) {
    case 0:
      return ERRORS.network;
    case 401:
      return unauthorized;
    case 403: // «غير مصرح» وحدها لا تفيد؛ الرخصة والباقة برمز ورسالة
      return (error.code && arabicDetail(error)) || ERRORS.forbidden;
    case 404:
      return arabicDetail(error) ?? ERRORS.notFound;
    case 409:
      return arabicDetail(error) ?? ERRORS.conflict;
    case 413:
      return ERRORS.tooLarge;
    case 422:
      return arabicDetail(error) ?? ERRORS.invalid;
    case 429:
      return ERRORS.tooMany;
    case 503:
      return arabicDetail(error) ?? ERRORS.server;
    default:
      return error.status >= 500 ? ERRORS.server : ERRORS.unknown;
  }
}

/** تاريخ بالعربية بأرقام غربية (0–9) افتراضياً (CLAUDE.md §5). */
export function formatDateTime(iso: string): string {
  return new Intl.DateTimeFormat("ar-u-nu-latn", { dateStyle: "medium", timeStyle: "short" }).format(
    new Date(iso),
  );
}
