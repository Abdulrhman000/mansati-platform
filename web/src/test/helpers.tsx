/** fetch مُحاكى فقط (لا شبكة)، وعارض للتطبيق بمزود الجلسة، وفحص axe. */
import { render } from "@testing-library/react";
import axe from "axe-core";
import { vi } from "vitest";
import { App } from "../App";
import type { SessionInfo, User } from "../api/identity";
import { SessionProvider } from "../session";

export interface Call {
  method: string;
  path: string;
  body: unknown;
  headers: Record<string, string>;
}

type Reply = { status: number; json?: unknown } | (() => { status: number; json?: unknown });
export type Routes = Record<string, Reply | Reply[]>;

/** المسارات بمفتاح ``"METHOD /path"`` (بلا ``/api``). القائمة تُستهلك بالترتيب، وآخرها يتكرر. */
export function mockApi(routes: Routes) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    const path = url.replace(/^\/api/, "");
    const key = `${method} ${path.split("?")[0]}`;
    const headers = (init?.headers ?? {}) as Record<string, string>;
    const body = typeof init?.body === "string" ? (JSON.parse(init.body) as unknown) : undefined;
    calls.push({ method, path, body, headers });
    const entry = routes[key];
    if (!entry) return new Response(JSON.stringify({ detail: "not mocked" }), { status: 404 });
    let reply: Reply;
    if (Array.isArray(entry)) reply = entry.length > 1 ? (entry.shift() as Reply) : (entry[0] as Reply);
    else reply = entry;
    const { status, json } = typeof reply === "function" ? reply() : reply;
    return new Response(status === 204 ? null : JSON.stringify(json ?? {}), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock, find: (key: string) => calls.filter((c) => `${c.method} ${c.path.split("?")[0]}` === key) };
}

export const SESSION: SessionInfo = {
  user_id: "11111111-1111-4111-8111-111111111111",
  email: "admin@example.gov",
  display_name: "سارة الأحمد",
  tenant_id: "22222222-2222-4222-8222-222222222222",
  tenant_slug: "moe",
  tenant_name: "وزارة التجربة",
  roles: [{ role: "system_admin", scope_kind: "tenant", scope_id: "" }],
  mfa_enabled: true,
  csrf_token: "csrf-from-session",
};

export const USER: User = {
  id: "33333333-3333-4333-8333-333333333333",
  email: "omar@example.gov",
  display_name: "عمر خالد",
  status: "active",
  roles: [{ role: "reviewer", scope_kind: "tenant", scope_id: "" }],
};

export const UNAUTHORIZED = { status: 401, json: { detail: "يتطلب تسجيل الدخول" } };

export function renderAt(url: string) {
  window.history.replaceState(null, "", url);
  return render(
    <SessionProvider>
      <App />
    </SessionProvider>,
  );
}

/** مخالفات axe (WCAG 2.1 A و AA). ``color-contrast`` يحتاج تخطيطاً حقيقياً فلا يُقاس في jsdom. */
export async function axeViolations(container: Element): Promise<string[]> {
  const result = await axe.run(container, {
    runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
    rules: { "color-contrast": { enabled: false } },
  });
  return result.violations.map((v) => `${v.id}: ${v.help}`);
}
