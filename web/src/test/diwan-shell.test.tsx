import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import indexHtml from "../../index.html?raw";
import { AREAS } from "../areas";
import { SESSION, UNAUTHORIZED, USER, axeViolations, mockApi, renderAt } from "./helpers";
import { withDiwan } from "./diwan-helpers";

const session = { "GET /auth/session": { status: 200, json: SESSION } };
const group = (over: object) => ({ kind: "evidence", title_ar: "أدلة تنتظر الاعتماد", available: true, reason_ar: null, total: 0, own: 0, items: [], ...over });
const inbox = (...groups: object[]) => ({ status: 200, json: { groups, shown_per_group: 20, not_covered_ar: [] } });
const root = document.documentElement;

describe("علم الديوان", () => {
  it("مطفأ أصلاً: الهيكل القديم كما هو، ولا سمة على الوثيقة", async () => {
    expect(indexHtml).toMatch(/<meta name="mansati-shell" content="classic" \/>/);
    mockApi(session);
    renderAt("/");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("مرحباً");
    expect(root.dataset.shell).toBeUndefined();
    expect(root.dataset.theme).toBeUndefined();
  });
});

describe("هيكل الديوان", () => {
  withDiwan();
  afterEach(() => vi.unstubAllGlobals());

  it("كل شاشة قائمة تُفتح من التنقل، وما لا شاشة له لا رابط له", async () => {
    mockApi({ ...session, "GET /cockpit/inbox": inbox() });
    renderAt("/");
    const nav = await screen.findByRole("navigation", { name: "التنقل الرئيسي" });
    await userEvent.click(within(nav).getByRole("button", { name: "الشاشات" }));
    const paths = within(nav).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(paths).toEqual(expect.arrayContaining([...AREAS.map((a) => a.path).filter((p) => p !== "/setup"), "/users"]));
    expect(paths).not.toContain("/setup");
    expect(new Set(paths).size).toBe(paths.length);
  });

  it("ليس لغير مدير النظام رابط المستخدمين، ورابط التخطي أول ما يُبلغ بلوحة المفاتيح", async () => {
    mockApi({ "GET /auth/session": { status: 200, json: { ...SESSION, roles: USER.roles } }, "GET /cockpit/inbox": inbox() });
    renderAt("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "الشاشات" }));
    expect(screen.queryByRole("link", { name: "المستخدمون" })).toBeNull();
    act(() => (document.activeElement as HTMLElement).blur());
    await user.tab();
    expect(screen.getByRole("link", { name: "تخطَّ إلى المحتوى" })).toHaveFocus();
  });

  it("لوحة الشاشات بلوحة المفاتيح: تفتح، وتغلقها Escape بعودة التركيز، ويغلقها الخروج منها والانتقال", async () => {
    mockApi({ ...session, "GET /cockpit/inbox": inbox(), "GET /users": { status: 200, json: [USER] } });
    const { container } = renderAt("/");
    const user = userEvent.setup();
    const opener = await screen.findByRole("button", { name: "الشاشات" });
    opener.focus();
    await user.keyboard("{Enter}");
    expect(opener).toHaveAttribute("aria-expanded", "true");
    expect(await axeViolations(container)).toEqual([]);
    await user.tab();
    expect(screen.getByRole("link", { name: "الأطر" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(opener).toHaveAttribute("aria-expanded", "false");
    expect(opener).toHaveFocus();
    await user.keyboard("{Enter}");
    await user.click(screen.getByRole("heading", { level: 1 }));
    expect(opener).toHaveAttribute("aria-expanded", "false");
    await user.click(opener);
    await user.click(screen.getByRole("link", { name: "المستخدمون" }));
    // شاشة قديمة داخل الهيكل، والتركيز في محتواها.
    expect(await screen.findByText(USER.email)).toBeInTheDocument();
    expect(opener).toHaveAttribute("aria-expanded", "false");
    expect(opener).toHaveAttribute("data-current");
    expect(screen.getByRole("main")).toHaveFocus();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("المظهر من الجهاز حتى يختار المستخدم، ويبقى اختياره", async () => {
    let dark = true;
    const heard = new Set<() => void>();
    vi.stubGlobal("matchMedia", () => ({
      get matches() { return dark; },
      addEventListener: (_: string, f: () => void) => heard.add(f),
      removeEventListener: (_: string, f: () => void) => heard.delete(f),
    }));
    mockApi({ ...session, "GET /cockpit/inbox": inbox() });
    const view = renderAt("/");
    await screen.findByRole("button", { name: "المظهر الفاتح" });
    expect(root.dataset).toMatchObject({ shell: "diwan", theme: "dark" });
    dark = false;
    act(() => heard.forEach((f) => f()));
    expect(root.dataset.theme).toBe("light");
    await userEvent.click(screen.getByRole("button", { name: "المظهر الداكن" }));
    expect(root.dataset.theme).toBe("dark");
    view.unmount();
    expect(root.dataset.theme).toBeUndefined();
    renderAt("/");
    await screen.findByRole("button", { name: "المظهر الفاتح" });
    expect(root.dataset.theme).toBe("dark");
  });

  it("الحساب: البريد وتغيير كلمة المرور والخروج", async () => {
    mockApi({ "GET /auth/session": [{ status: 200, json: SESSION }, UNAUTHORIZED], "GET /cockpit/inbox": inbox(), "POST /auth/logout": { status: 204 } });
    renderAt("/");
    await userEvent.click(await screen.findByRole("button", { name: SESSION.display_name }));
    expect(screen.getByText(SESSION.email)).toBeVisible();
    expect(screen.getByRole("link", { name: "تغيير كلمة المرور" })).toHaveAttribute("href", "/account/password");
    await userEvent.click(screen.getByRole("button", { name: "تسجيل الخروج" }));
    await waitFor(() => expect(window.location.pathname).toBe("/login"));
    expect(root.dataset.shell).toBe("diwan");
  });

  it("مساحة بلا شاشة ومسار مجهول: لا وعد ولا رمز داخلي", async () => {
    mockApi(session);
    renderAt("/setup");
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("الصفحة غير موجودة");
  });
});

describe("اليوم: قرارات الاعتماد", () => {
  withDiwan();

  it("ما ينتظر القرار بعدده وأقدمه، وما لا يظهر للقارئ يُقال", async () => {
    mockApi({ ...session, "GET /cockpit/inbox": inbox(
      group({ total: 3, items: [{ id: "a", title_ar: "محضر", since: "2026-12-20T08:00:00Z" }] }),
      group({ kind: "draft", title_ar: "مسودات" }),
      group({ kind: "persona", title_ar: "بيانات القيادات", available: false, reason_ar: "x", total: null }),
    ) });
    const { container } = renderAt("/");
    const waiting = await screen.findByRole("region", { name: "ينتظرك" });
    const row = (await within(waiting).findByRole("heading", { name: "أدلة تنتظر الاعتماد" })).closest("li");
    expect(row).toHaveTextContent("تنتظر قرارك: 3. أقدمها منذ الأحد");
    expect(within(waiting).queryByText("مسودات")).toBeNull();
    expect(waiting).toHaveTextContent("أقسام من الاعتماد لا تظهر لك");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("لا شيء ينتظر، والخطأ مع إعادة المحاولة", async () => {
    mockApi({ ...session, "GET /cockpit/inbox": [{ status: 500 }, inbox(group({}))] });
    renderAt("/");
    expect(await screen.findByRole("alert")).toHaveTextContent("لم يكتمل الطلب");
    await userEvent.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByText("لا قرار ينتظرك الآن.")).toBeInTheDocument();
  });
});
