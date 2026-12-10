/**
 * عميل الـ API على الأصل نفسه (``/api/`` خلف nginx، Q-51). الجلسة cookie ``HttpOnly`` وحدها؛
 * لا رمز في localStorage. رمز CSRF في الذاكرة (من الدخول أو ``GET /auth/session``)، وإلا من
 * cookie ``__Host-mansati_csrf`` المقروء، ويُرسل في ``X-CSRF-Token`` مع كل طلب يغيّر حالة.
 */
export const API_PREFIX = "/api";
export const CSRF_HEADER = "X-CSRF-Token";
export const CSRF_COOKIE = "__Host-mansati_csrf";
const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export class ApiError extends Error {
  readonly status: number;
  readonly detail: string | null;

  constructor(status: number, detail: string | null) {
    super(`HTTP ${status}`);
    this.status = status;
    this.detail = detail;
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

export type Method = "GET" | "POST" | "PATCH";

export async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = { method, headers, credentials: "same-origin", cache: "no-store" };
  if (body !== undefined) {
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
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data && typeof data.detail === "string") {
        detail = data.detail;
      }
    } catch {
      // جسم غير JSON: يكفي رمز الحالة.
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
