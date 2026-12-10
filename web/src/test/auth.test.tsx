import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { external } from "../nav";
import { SSO_PROVIDER_KEY } from "../api/identity";
import { SESSION, UNAUTHORIZED, mockApi, renderAt } from "./helpers";

const PROVIDER = "44444444-4444-4444-8444-444444444444";

async function fillLogin(user: ReturnType<typeof userEvent.setup>) {
  await user.type(await screen.findByLabelText("معرّف الجهة"), "moe");
  await user.type(screen.getByLabelText("البريد الإلكتروني"), "admin@example.gov");
  await user.type(screen.getByLabelText("كلمة المرور"), "correct horse");
  await user.click(screen.getByRole("button", { name: "دخول" }));
}

describe("الدخول", () => {
  it("كلمة المرور ثم TOTP، و CSRF من رد الدخول في طلب MFA", async () => {
    const api = mockApi({
      "GET /auth/session": [UNAUTHORIZED, { status: 200, json: SESSION }],
      "POST /auth/login": { status: 200, json: { state: "mfa_pending", csrf_token: "csrf-pending", recovery_codes: [] } },
      "POST /auth/mfa/verify": { status: 200, json: { state: "active", csrf_token: "csrf-active", recovery_codes: [] } },
      "POST /auth/logout": { status: 204 },
    });
    const user = userEvent.setup();
    renderAt("/");
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    await fillLogin(user);
    expect(api.find("POST /auth/login")[0]?.body).toEqual({
      tenant: "moe",
      email: "admin@example.gov",
      password: "correct horse",
    });
    await user.type(await screen.findByLabelText("رمز التحقق من تطبيق المصادقة"), "123456");
    await user.click(screen.getByRole("button", { name: "تحقق" }));
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
    const verify = api.find("POST /auth/mfa/verify")[0];
    expect(verify?.body).toEqual({ code: "123456" });
    expect(verify?.headers["X-CSRF-Token"]).toBe("csrf-pending");
    expect(window.location.pathname).toBe("/");

    await user.click(screen.getByRole("button", { name: "تسجيل الخروج" }));
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(api.find("POST /auth/logout")[0]?.headers["X-CSRF-Token"]).toBe("csrf-from-session");
    expect(await screen.findByText("سُجّل خروجك.")).toBeInTheDocument();
  });

  it("رمز الاسترداد عبر النقطة نفسها، ويعرض الرموز الجديدة إن أُعيدت", async () => {
    const api = mockApi({
      "GET /auth/session": [UNAUTHORIZED, { status: 200, json: SESSION }],
      "POST /auth/login": { status: 200, json: { state: "mfa_pending", csrf_token: "c1", recovery_codes: [] } },
      "POST /auth/mfa/verify": [
        { status: 401, json: { detail: "x" } },
        { status: 200, json: { state: "active", csrf_token: "c2", recovery_codes: ["aaaa-bbbb", "cccc-dddd"] } },
      ],
    });
    const user = userEvent.setup();
    renderAt("/login");
    await fillLogin(user);
    await user.click(await screen.findByRole("button", { name: "استخدم رمز استرداد بدلاً من ذلك" }));
    const field = screen.getByLabelText("رمز الاسترداد");
    await user.type(field, "wrong-code");
    await user.click(screen.getByRole("button", { name: "تحقق" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر تسجيل الدخول");
    await user.type(screen.getByLabelText("رمز الاسترداد"), "abcd-efgh");
    await user.click(screen.getByRole("button", { name: "تحقق" }));
    expect(await screen.findByText("aaaa-bbbb")).toBeInTheDocument();
    expect(api.find("POST /auth/mfa/verify")[1]?.body).toEqual({ code: "abcd-efgh" });
    await user.click(screen.getByRole("button", { name: "متابعة" }));
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
  });

  it("فشل الدخول برسالة عربية واحدة، وانقطاع الشبكة برسالة أخرى", async () => {
    mockApi({ "GET /auth/session": UNAUTHORIZED, "POST /auth/login": UNAUTHORIZED });
    const user = userEvent.setup();
    renderAt("/login");
    await fillLogin(user);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "تعذر تسجيل الدخول. تحقق من البيانات وحاول مجدداً.",
    );
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("offline"))));
    await user.type(screen.getByLabelText("كلمة المرور"), "x");
    await user.click(screen.getByRole("button", { name: "دخول" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر الاتصال بالخادم");
  });
});

describe("بدء SSO", () => {
  it("يجلب رابط المزود ويحفظ معرّفه في sessionStorage وينتقل إليه", async () => {
    const api = mockApi({
      "GET /auth/session": UNAUTHORIZED,
      [`GET /auth/sso/${PROVIDER}/start`]: { status: 200, json: { authorization_url: "https://idp.example/authorize?x=1" } },
    });
    const assign = vi.spyOn(external, "assign").mockImplementation(() => undefined);
    const user = userEvent.setup();
    renderAt(`/login?tenant=moe&sso=${PROVIDER}`);
    await user.click(await screen.findByRole("button", { name: "الدخول عبر مزود الهوية المؤسسي" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://idp.example/authorize?x=1"));
    expect(api.calls.at(-1)?.path).toBe(`/auth/sso/${PROVIDER}/start?tenant=moe`);
    expect(window.sessionStorage.getItem(SSO_PROVIDER_KEY)).toBe(PROVIDER);
  });

  it("يرفض رابطاً غير HTTPS، ولا زر بلا معرّف مزود صالح", async () => {
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      [`GET /auth/sso/${PROVIDER}/start`]: { status: 200, json: { authorization_url: "javascript:alert(1)" } },
    });
    const assign = vi.spyOn(external, "assign").mockImplementation(() => undefined);
    const user = userEvent.setup();
    renderAt(`/login?tenant=moe&sso=${PROVIDER}`);
    await user.click(await screen.findByRole("button", { name: "الدخول عبر مزود الهوية المؤسسي" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر بدء الدخول عبر مزود الهوية");
    expect(assign).not.toHaveBeenCalled();
  });

  it("لا زر SSO بمعرّف غير صالح", async () => {
    mockApi({ "GET /auth/session": UNAUTHORIZED });
    renderAt("/login?sso=not-a-uuid");
    await screen.findByLabelText("معرّف الجهة");
    expect(screen.queryByRole("button", { name: /مزود الهوية/ })).toBeNull();
  });
});

describe("صفحة العودة /sso/callback", () => {
  it("OIDC: يرسل state و code بـ POST ويمحو المعاملات، ثم MFA", async () => {
    window.sessionStorage.setItem(SSO_PROVIDER_KEY, PROVIDER);
    const api = mockApi({
      "GET /auth/session": [UNAUTHORIZED, { status: 200, json: SESSION }],
      [`POST /auth/sso/${PROVIDER}/callback`]: { status: 200, json: { state: "mfa_pending", csrf_token: "csrf-oidc", recovery_codes: [] } },
      "POST /auth/mfa/verify": { status: 200, json: { state: "active", csrf_token: "c", recovery_codes: [] } },
    });
    const user = userEvent.setup();
    renderAt("/sso/callback?code=the-code&state=the-state-value-1234");
    expect(window.location.search).toBe("");
    await user.type(await screen.findByLabelText("رمز التحقق من تطبيق المصادقة"), "654321");
    await user.click(screen.getByRole("button", { name: "تحقق" }));
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
    expect(api.find(`POST /auth/sso/${PROVIDER}/callback`)[0]?.body).toEqual({
      state: "the-state-value-1234",
      code: "the-code",
    });
    expect(api.find("POST /auth/mfa/verify")[0]?.headers["X-CSRF-Token"]).toBe("csrf-oidc");
    expect(window.sessionStorage.getItem(SSO_PROVIDER_KEY)).toBeNull();
  });

  it("OIDC: جلسة نشطة مباشرة؛ والمزود من الاستعلام إن لم يُحفظ", async () => {
    const api = mockApi({
      "GET /auth/session": [UNAUTHORIZED, { status: 200, json: SESSION }],
      [`POST /auth/sso/${PROVIDER}/callback`]: { status: 200, json: { state: "active", csrf_token: "c", recovery_codes: [] } },
    });
    renderAt(`/sso/callback?provider=${PROVIDER}&code=c&state=s-0123456789abcdef`);
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
    expect(api.find(`POST /auth/sso/${PROVIDER}/callback`)).toHaveLength(1);
  });

  it.each([
    ["رد مرفوض من الـ API", `?code=c&state=s`, true],
    ["خطأ من المزود", `?error=access_denied&state=s`, false],
    ["بلا مزود معروف", `?code=c&state=s`, false],
  ])("OIDC يفشل: %s", async (_name, query, withProvider) => {
    if (withProvider) window.sessionStorage.setItem(SSO_PROVIDER_KEY, PROVIDER);
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      [`POST /auth/sso/${PROVIDER}/callback`]: UNAUTHORIZED,
    });
    renderAt(`/sso/callback${query}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر إكمال الدخول عبر مزود الهوية");
    expect(window.location.search).toBe("");
  });

  it("SAML active: يبدأ الجلسة من GET /auth/session (cookies ضبطها ACS)", async () => {
    const api = mockApi({ "GET /auth/session": { status: 200, json: SESSION } });
    renderAt("/sso/callback?saml=active");
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
    expect(api.calls.every((c) => c.method === "GET")).toBe(true);
  });

  it("SAML mfa_pending: CSRF من cookie الذي ضبطه ACS", async () => {
    document.cookie = "__Host-mansati_csrf=csrf-from-cookie; path=/; Secure";
    const api = mockApi({
      "GET /auth/session": [UNAUTHORIZED, { status: 200, json: SESSION }],
      "POST /auth/mfa/verify": { status: 200, json: { state: "active", csrf_token: "c", recovery_codes: [] } },
    });
    const user = userEvent.setup();
    renderAt("/sso/callback?saml=mfa_pending");
    expect(window.location.search).toBe("");
    await user.type(await screen.findByLabelText("رمز التحقق من تطبيق المصادقة"), "111222");
    await user.click(screen.getByRole("button", { name: "تحقق" }));
    expect(await screen.findByRole("heading", { name: /مرحباً/ })).toBeInTheDocument();
    expect(api.find("POST /auth/mfa/verify")[0]?.headers["X-CSRF-Token"]).toBe("csrf-from-cookie");
  });

  it.each(["failed", "anything-else"])("SAML %s: رسالة فشل عربية ورابط للدخول", async (value) => {
    mockApi({ "GET /auth/session": UNAUTHORIZED });
    renderAt(`/sso/callback?saml=${value}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر إكمال الدخول");
    expect(screen.getByRole("link", { name: "العودة إلى تسجيل الدخول" })).toHaveAttribute("href", "/login");
  });

  it("SAML active بلا جلسة فعلية ← فشل", async () => {
    mockApi({ "GET /auth/session": UNAUTHORIZED });
    renderAt("/sso/callback?saml=active");
    expect(await screen.findByRole("alert")).toHaveTextContent("تعذر إكمال الدخول");
  });
});

describe("اكتشاف الدخول الموحّد بلا رابط من المدير (Q-108)", () => {
  it("الجهة وحدها تكفي: الاكتشاف ثم البدء بالمزود المختار", async () => {
    const assign = vi.spyOn(external, "assign").mockImplementation(() => undefined);
    const api = mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "GET /auth/sso/discover": { status: 200, json: { providers: [{ id: PROVIDER, name: "Entra الجهة" }] } },
      [`GET /auth/sso/${PROVIDER}/start`]: { status: 200, json: { authorization_url: "https://idp.example/authorize?x=1" } },
    });
    const user = userEvent.setup();
    renderAt("/login");
    await user.type(await screen.findByLabelText("معرّف الجهة"), "moe");
    await user.click(screen.getByRole("button", { name: "عرض طرق الدخول الموحّد لجهتك" }));
    expect(api.find("GET /auth/sso/discover")[0]?.path).toBe("/auth/sso/discover?tenant=moe");
    await user.click(await screen.findByRole("button", { name: "الدخول عبر Entra الجهة" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("https://idp.example/authorize?x=1"));
    expect(window.sessionStorage.getItem(SSO_PROVIDER_KEY)).toBe(PROVIDER);
    expect(api.find(`GET /auth/sso/${PROVIDER}/start`)[0]?.path).toBe(`/auth/sso/${PROVIDER}/start?tenant=moe`);
  });

  it("جهة بلا مزود أو مجهولة: رسالة واحدة؛ وتغيير الجهة يمحو القائمة؛ وحد المعدل برسالة عربية", async () => {
    mockApi({
      "GET /auth/session": UNAUTHORIZED,
      "GET /auth/sso/discover": [
        { status: 200, json: { providers: [] } },
        { status: 200, json: { providers: [{ id: PROVIDER, name: "مزود" }] } },
        { status: 429, json: { detail: "طلبات كثيرة" } },
      ],
    });
    const user = userEvent.setup();
    renderAt("/login");
    const tenant = await screen.findByLabelText("معرّف الجهة");
    const find = screen.getByRole("button", { name: "عرض طرق الدخول الموحّد لجهتك" });
    expect(find).toBeDisabled();
    await user.type(tenant, "nope");
    await user.click(find);
    expect(await screen.findByText("لا دخول موحّداً مفعّلاً لهذه الجهة.")).toBeInTheDocument();
    await user.click(find);
    expect(await screen.findByRole("button", { name: "الدخول عبر مزود" })).toBeInTheDocument();
    await user.type(tenant, "x");
    expect(screen.queryByRole("button", { name: "الدخول عبر مزود" })).toBeNull();
    await user.click(find);
    expect(await screen.findByRole("alert")).toHaveTextContent("محاولات كثيرة");
  });
});
