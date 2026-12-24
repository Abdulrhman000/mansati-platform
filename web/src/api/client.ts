/**
 * عميل الـ API على الأصل نفسه (``/api/`` خلف nginx، Q-51). الجلسة cookie ``HttpOnly`` وحدها؛
 * لا رمز في localStorage. رمز CSRF في الذاكرة (من الدخول أو ``GET /auth/session``)، وإلا من
 * cookie ``__Host-mansati_csrf`` المقروء، ويُرسل في ``X-CSRF-Token`` مع كل طلب يغيّر حالة.
 */
import { FINDING_FIELDS } from "../labels";

export const API_PREFIX = "/api";
export const CSRF_HEADER = "X-CSRF-Token";
export const CSRF_COOKIE = "__Host-mansati_csrf";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

const ROWS_SHOWN = 20;

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string | null;
  /** الرمز الثابت حين يرسل الخادم ``{"code", "message"}``. */
  readonly code: string | null;

  constructor(status: number, detail: string | null, code: string | null = null) {
    super(`HTTP ${status}`);
    this.status = status;
    this.detail = detail;
    this.code = code;
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

function csrfFromCookie(): string | null {
  const prefix = `${CSRF_COOKIE}=`;
  const entry = document.cookie.split(";").map((c) => c.trim()).find((c) => c.startsWith(prefix));
  return entry ? decodeURIComponent(entry.slice(prefix.length)) : null;
}

export type Method = "GET" | "POST" | "PATCH" | "PUT" | "DELETE";

/** نص الخطأ ورمزه: ``detail`` نص، أو كائن ``{"code", "message", "errors"}`` كما في مسارات α. */
function readDetail(data: unknown): [string | null, string | null] {
  const detail = data && typeof data === "object" && "detail" in data ? data.detail : null;
  if (typeof detail === "string") return [detail, null];
  if (!detail || typeof detail !== "object") return [null, null];
  const { message, code, errors, items } = detail as Record<"message" | "code" | "errors" | "items", unknown>;
  const rows = Array.isArray(errors) ? (errors as { line?: unknown; message?: unknown }[]) : [];
  // أخطاء ملف مستورد بسطرها، ليُصلح دون تخمين.
  const lines = rows.filter((r) => typeof r.line === "number").map((r) => {
    const [line, text] = [`السطر ${String(r.line)}`, String(r.message)];
    return text.includes(line) ? text : `${line}: ${text}`; // رسائل الهيكل تحمل الورقة والسطر
  });
  // وأخطاء ملف الأداة بورقتها وخليتها.
  for (const r of rows as { line?: unknown; sheet?: unknown; cell?: unknown; message?: unknown }[])
    if (typeof r.sheet === "string" && typeof r.line !== "number")
      lines.push(`${r.sheet}${typeof r.cell === "string" ? `!${r.cell}` : ""}: ${String(r.message)}`);
  // بنود خالفت شرط التصدير، برمز بندها حين يُذكر.
  for (const i of Array.isArray(items) ? (items as Record<string, unknown>[]) : []) {
    if (typeof i.message_ar !== "string") continue;
    const node = i.node_code ?? i.clause_code;
    const field = FINDING_FIELDS[i.field as keyof typeof FINDING_FIELDS];
    lines.push(typeof node === "string" ? `البند ${node}${field ? `، ${field}` : ""}: ${i.message_ar}` : i.message_ar);
  }
  return [typeof message === "string" ? [message, ...lines.slice(0, ROWS_SHOWN)].join("\n") : null, typeof code === "string" ? code : null];
}

/** نص UTF-8 بترميز base64، لترويسة لا تقبل إلا ASCII. */
function base64(text: string): string {
  return btoa(Array.from(new TextEncoder().encode(text), (b) => String.fromCharCode(b)).join(""));
}

/** رفع ملف بحقوله في ``X-Evidence-Fields`` لا في الرابط: الرابط يُكتب في سجلات الوصول. */
export function uploadWithFields<T>(path: string, file: File, fields: Record<string, string>): Promise<T> {
  return request<T>("POST", path, file, { "X-Evidence-Fields": base64(JSON.stringify(fields)) });
}

/** ملف يعيده الخادم: الرد نفسه بترويساته. */
export const download = (path: string, body: unknown) => send("POST", path, body);

export async function request<T>(method: Method, path: string, body?: unknown, extra?: Record<string, string>): Promise<T> {
  const response = await send(method, path, body, extra);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** ``body`` كائن JSON، أو ``File`` يُرسل بايتاته واسمه في ``X-File-Name`` مرمَّزاً بالنسبة المئوية. */
async function send(method: Method, path: string, body?: unknown, extra?: Record<string, string>): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json", ...extra };
  const init: RequestInit = { method, headers, credentials: "same-origin", cache: "no-store" };
  if (body instanceof File) {
    headers["Content-Type"] = "application/octet-stream";
    headers["X-File-Name"] = encodeURIComponent(body.name);
    init.body = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(body);
  }
  if (!SAFE_METHODS.has(method)) {
    const token = csrfToken ?? csrfFromCookie();
    if (token) headers[CSRF_HEADER] = token;
  }
  let response: Response;
  try {
    response = await fetch(`${API_PREFIX}${path}`, init);
  } catch {
    throw new ApiError(0, null);
  }
  if (!response.ok) {
    let detail: string | null = null;
    let code: string | null = null;
    try {
      [detail, code] = readDetail(await response.json());
    } catch {
      // جسم غير JSON: يكفي رمز الحالة.
    }
    throw new ApiError(response.status, detail, code);
  }
  return response;
}
