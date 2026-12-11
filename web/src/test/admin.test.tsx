import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { SESSION, UNAUTHORIZED, USER, axeViolations, mockApi, renderAt } from "./helpers";

const SELF = { id: SESSION.user_id, email: SESSION.email, display_name: SESSION.display_name, status: "active", roles: SESSION.roles };
const INVITATION = { token: "t", path: "/invite#secret-token-1", expires_at: "2026-12-12T10:00:00Z", purpose: "invitation" };
const RESET = { token: "t", path: "/mfa-reset#secret-token-2", expires_at: "2026-12-11T10:00:00Z", purpose: "mfa_reset" };

function adminApi(extra: Parameters<typeof mockApi>[0] = {}) {
  return mockApi({
    "GET /auth/session": { status: 200, json: SESSION },
    "GET /users": { status: 200, json: [SELF, USER] },
    ...extra,
  });
}

describe("بدء الجلسة", () => {
  it("GET /auth/session بلا CSRF؛ والجلسة الغائبة تحوّل إلى الدخول", async () => {
    const api = mockApi({ "GET /auth/session": UNAUTHORIZED });
    renderAt("/users");
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(api.calls[0]?.headers["X-CSRF-Token"]).toBeUndefined();
  });

  it("خطأ خادم عند البدء ← رسالة عربية", async () => {
    mockApi({ "GET /auth/session": { status: 503 } });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("حدث خطأ في الخادم");
  });

  it("الأغلفة الفارغة في التنقل، ومستخدم غير مدير لا يرى المستخدمين", async () => {
    mockApi({ "GET /auth/session": { status: 200, json: { ...SESSION, roles: [{ role: "reviewer", scope_kind: "tenant", scope_id: "" }] } } });
    const user = userEvent.setup();
    renderAt("/");
    const nav = await screen.findByRole("navigation", { name: "التنقل الرئيسي" });
    expect(within(nav).queryByRole("link", { name: "المستخدمون" })).toBeNull();
    await user.click(within(nav).getByRole("link", { name: "غرفة القيادة" }));
    expect(await screen.findByRole("heading", { level: 1, name: "غرفة القيادة" })).toBeInTheDocument();
    expect(within(nav).getByRole("link", { name: "غرفة القيادة" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("main")).toHaveFocus();
    window.history.pushState(null, "", "/users");
    window.dispatchEvent(new PopStateEvent("popstate"));
    expect(await screen.findByRole("heading", { name: "الصفحة غير موجودة" })).toBeInTheDocument();
  });
});

describe("إدارة المستخدمين", () => {
  it("القائمة، ودعوة تُظهر الرابط مرة ثم يُخفى، و CSRF في كل طلب يغيّر حالة", async () => {
    const api = adminApi({
      "POST /users": { status: 201, json: { id: "55555555-5555-4555-8555-555555555555", email: "new@example.gov", display_name: "منى", status: "active", roles: [], invitation: INVITATION } },
    });
    const user = userEvent.setup();
    renderAt("/users");
    const table = await screen.findByRole("table", { name: "مستخدمو الجهة" });
    expect(within(table).getByText("omar@example.gov")).toBeInTheDocument();
    expect(within(table).getByText("مراجع")).toBeInTheDocument();
    await user.type(screen.getByLabelText("البريد الإلكتروني"), "new@example.gov");
    await user.type(screen.getByLabelText("الاسم"), "منى");
    await user.click(screen.getByRole("button", { name: "إرسال الدعوة" }));
    const panel = await screen.findByRole("region", { name: "رابط الدعوة" });
    expect(within(panel).getByLabelText("الرابط")).toHaveValue("https://mansati.localhost/invite#secret-token-1");
    expect(within(table).getByText("new@example.gov")).toBeInTheDocument();
    const post = api.find("POST /users")[0];
    expect(post?.body).toEqual({ email: "new@example.gov", display_name: "منى" });
    expect(post?.headers["X-CSRF-Token"]).toBe("csrf-from-session");
    await user.click(screen.getByRole("button", { name: "تم، أخفِ الرابط" }));
    expect(screen.queryByRole("region", { name: "رابط الدعوة" })).toBeNull();
    expect(document.body.innerHTML).not.toContain("secret-token-1");
  });

  it("تعديل الاسم، والتعطيل بعد التأكيد", async () => {
    const api = adminApi({
      [`PATCH /users/${USER.id}`]: [
        { status: 200, json: { ...USER, display_name: "عمر خالد الجديد" } },
        { status: 200, json: { ...USER, display_name: "عمر خالد الجديد", status: "disabled" } },
      ],
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    renderAt("/users");
    await user.click(await screen.findByRole("button", { name: "تعديل عمر خالد" }));
    const field = screen.getByLabelText("الاسم", { selector: "input[name=edit_name]" });
    await user.clear(field);
    await user.type(field, "عمر خالد الجديد");
    await user.click(screen.getByRole("button", { name: "حفظ" }));
    expect(await screen.findByText("عمر خالد الجديد")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "تعطيل عمر خالد الجديد" }));
    expect(api.find(`PATCH /users/${USER.id}`)).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "تعطيل عمر خالد الجديد" }));
    expect(await screen.findByText("معطّل")).toBeInTheDocument();
    const patches = api.find(`PATCH /users/${USER.id}`);
    expect(patches.map((c) => c.body)).toEqual([{ display_name: "عمر خالد الجديد" }, { status: "disabled" }]);
    expect(patches.every((c) => c.headers["X-CSRF-Token"] === "csrf-from-session")).toBe(true);
    expect(confirm).toHaveBeenCalledTimes(2);
  });

  it("إعادة إصدار الدعوة وإعادة تعيين MFA تُظهران رابطهما بالغرض الصحيح (Q-37)", async () => {
    const api = adminApi({
      [`POST /users/${USER.id}/invitation`]: { status: 200, json: INVITATION },
      [`POST /users/${USER.id}/mfa/reset`]: { status: 200, json: RESET },
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderAt("/users");
    await user.click(await screen.findByRole("button", { name: "إعادة إصدار دعوة عمر خالد" }));
    const invite = await screen.findByRole("region", { name: "رابط الدعوة" });
    expect(within(invite).getByLabelText("الرابط")).toHaveValue("https://mansati.localhost/invite#secret-token-1");
    await user.click(screen.getByRole("button", { name: "إعادة تعيين التحقق بخطوتين لـ عمر خالد" }));
    const reset = await screen.findByRole("region", { name: "رابط إعادة تسجيل التحقق" });
    expect(within(reset).getByLabelText("الرابط")).toHaveValue(
      "https://mansati.localhost/mfa-reset#secret-token-2",
    );
    expect(api.find(`POST /users/${USER.id}/mfa/reset`)[0]?.headers["X-CSRF-Token"]).toBe("csrf-from-session");
    // لا إعادة إصدار لدعوة المدير نفسه (Q-23)، ولا تعطيل لنفسه.
    expect(screen.queryByRole("button", { name: `إعادة إصدار دعوة ${SESSION.display_name}` })).toBeNull();
    expect(screen.queryByRole("button", { name: `تعطيل ${SESSION.display_name}` })).toBeNull();
  });

  it("خطأ تعارض ورفض صلاحية برسائل عربية", async () => {
    adminApi({ "POST /users": [{ status: 409, json: { detail: "x" } }, { status: 403 }] });
    const user = userEvent.setup();
    renderAt("/users");
    await user.type(await screen.findByLabelText("البريد الإلكتروني"), "omar@example.gov");
    await user.type(screen.getByLabelText("الاسم"), "عمر");
    await user.click(screen.getByRole("button", { name: "إرسال الدعوة" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("البريد مستخدم من قبل في هذه الجهة");
    await user.click(screen.getByRole("button", { name: "إرسال الدعوة" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ليست لديك صلاحية");
  });

  it("فشل تحميل القائمة", async () => {
    mockApi({ "GET /auth/session": { status: 200, json: SESSION }, "GET /users": { status: 403 } });
    renderAt("/users");
    expect(await screen.findByRole("alert")).toHaveTextContent("ليست لديك صلاحية");
  });
});

describe("تغيير كلمة المرور", () => {
  it("يرسل للمستخدم نفسه، ثم ينهي الجلسة محلياً ويعود إلى الدخول", async () => {
    const api = mockApi({
      "GET /auth/session": { status: 200, json: SESSION },
      [`POST /users/${SESSION.user_id}/password`]: [UNAUTHORIZED, { status: 204 }],
    });
    const user = userEvent.setup();
    renderAt("/account/password");
    await user.type(await screen.findByLabelText("كلمة المرور الحالية"), "old");
    await user.type(screen.getByLabelText("كلمة المرور الجديدة"), "new passphrase");
    await user.type(screen.getByLabelText("تأكيد كلمة المرور الجديدة"), "other");
    await user.click(screen.getByRole("button", { name: "تغيير" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("كلمتا المرور غير متطابقتين");
    await user.clear(screen.getByLabelText("تأكيد كلمة المرور الجديدة"));
    await user.type(screen.getByLabelText("تأكيد كلمة المرور الجديدة"), "new passphrase");
    await user.click(screen.getByRole("button", { name: "تغيير" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("كلمة المرور الحالية غير صحيحة");
    await user.click(screen.getByRole("button", { name: "تغيير" }));
    expect(await screen.findByText(/تغيّرت كلمة المرور/)).toBeInTheDocument();
    expect(window.location.pathname).toBe("/login");
    const calls = api.find(`POST /users/${SESSION.user_id}/password`);
    expect(calls[1]?.body).toEqual({ current_password: "old", new_password: "new passphrase" });
    expect(calls[1]?.headers["X-CSRF-Token"]).toBe("csrf-from-session");
  });
});

describe("منح الأدوار وسحبها (Q-112)", () => {
  it("منح بنطاق معيار وبنطاق الجهة، وسحب، بعد التأكيد و CSRF في كل طلب", async () => {
    const api = adminApi({
      [`POST /users/${USER.id}/roles`]: [{ status: 200, json: { changed: true } }, { status: 200, json: { changed: false } }],
      [`POST /users/${USER.id}/roles/revoke`]: { status: 200, json: { changed: true } },
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    renderAt("/users");
    expect(await screen.findByRole("table", { name: "مستخدمو الجهة" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: `أدوار ${SELF.display_name}` })).toBeNull();
    await user.click(screen.getByRole("button", { name: `أدوار ${USER.display_name}` }));
    const panel = await screen.findByRole("region", { name: `أدوار ${USER.display_name}` });
    await user.selectOptions(within(panel).getByLabelText("الدور"), "criterion_owner");
    await user.type(within(panel).getByLabelText("المعيار (اختياري)"), "1.2");
    await user.click(within(panel).getByRole("button", { name: "منح الدور" }));
    expect(api.find(`POST /users/${USER.id}/roles`)).toHaveLength(0); // رُفض التأكيد
    await user.click(within(panel).getByRole("button", { name: "منح الدور" }));
    expect(await within(panel).findByText("مُنح الدور.")).toBeInTheDocument();
    const granted = api.find(`POST /users/${USER.id}/roles`)[0];
    expect(granted?.body).toEqual({ role: "criterion_owner", scope_kind: "criterion", scope_id: "1.2" });
    expect(granted?.headers["X-CSRF-Token"]).toBe("csrf-from-session");
    expect(within(panel).getByText(/مالك معيار \(1\.2\)/)).toBeInTheDocument();

    await user.selectOptions(within(panel).getByLabelText("الدور"), "system_admin");
    expect(within(panel).queryByLabelText("المعيار (اختياري)")).toBeNull();
    await user.click(within(panel).getByRole("button", { name: "منح الدور" }));
    expect(await within(panel).findByText("الدور ممنوح من قبل.")).toBeInTheDocument();
    expect(api.find(`POST /users/${USER.id}/roles`)[1]?.body).toEqual({ role: "system_admin", scope_kind: "tenant", scope_id: "" });

    await user.click(within(panel).getByRole("button", { name: "سحب مراجع" }));
    expect(await within(panel).findByText("سُحب الدور.")).toBeInTheDocument();
    expect(api.find(`POST /users/${USER.id}/roles/revoke`)[0]?.body).toEqual(USER.roles[0]);
    const table = screen.getByRole("table", { name: "مستخدمو الجهة" });
    expect(within(table).queryByText("مراجع")).toBeNull();
    expect(confirm).toHaveBeenCalledTimes(4);
    expect(await axeViolations(document.body)).toEqual([]);
    await user.click(within(panel).getByRole("button", { name: "إغلاق" }));
    expect(screen.queryByRole("region", { name: `أدوار ${USER.display_name}` })).toBeNull();
  });

  it("رفض الخادم (403) برسالة عربية ولا تغيير محلي", async () => {
    adminApi({ [`POST /users/${USER.id}/roles/revoke`]: { status: 403, json: { detail: "غير مصرح" } } });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderAt("/users");
    await user.click(await screen.findByRole("button", { name: `أدوار ${USER.display_name}` }));
    await user.click(screen.getByRole("button", { name: "سحب مراجع" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("ليست لديك صلاحية");
    expect(within(screen.getByRole("table", { name: "مستخدمو الجهة" })).getByText("مراجع")).toBeInTheDocument();
  });

  it("سحب آخر مدير نظام أو تعطيله (409، Q-212): رسالة الخادم العربية ولا تغيير محلي", async () => {
    const last = "لا يمكن سحب دور مدير النظام من آخر مدير نشط في الجهة أو تعطيله؛ امنح الدور لمستخدم آخر أولاً";
    adminApi({
      [`POST /users/${USER.id}/roles/revoke`]: { status: 409, json: { detail: last } },
      [`PATCH /users/${USER.id}`]: { status: 409, json: { detail: last } },
    });
    vi.spyOn(window, "confirm").mockReturnValue(true);
    const user = userEvent.setup();
    renderAt("/users");
    await user.click(await screen.findByRole("button", { name: `أدوار ${USER.display_name}` }));
    await user.click(screen.getByRole("button", { name: "سحب مراجع" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(last);
    const table = screen.getByRole("table", { name: "مستخدمو الجهة" });
    expect(within(table).getByText("مراجع")).toBeInTheDocument();
    await user.click(within(table).getByRole("button", { name: `تعطيل ${USER.display_name}` }));
    expect(await screen.findByRole("alert")).toHaveTextContent(last);
    expect(within(table).getByRole("button", { name: `تعطيل ${USER.display_name}` })).toBeInTheDocument();
  });
});
