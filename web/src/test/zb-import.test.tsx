import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Adopted, Change, PlatformNotice, Review, ToolAccount } from "../api/zb";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { as, ok, sessionOf } from "./samples";

const URL_ = "/zero-bureaucracy";
const REVIEW = "GET /zb/rulesets/review";
const PLATFORM = "GET /zb/rulesets/platform";
const APPROVE = "POST /zb/rulesets/approve";
const IMPORT = "POST /zb/import-tool";
const ADOPT = "POST /zb/rulesets/platform";
const refusal = (status: number, code: string, message: string, more = {}) => ({ status, json: { detail: { code, message, ...more } } });
const change = (label_ar: string, before_ar: string | null, after_ar: string | null): Change => ({ field: label_ar, label_ar, before_ar, after_ar });

const account = (over: Partial<ToolAccount> = {}): ToolAccount => ({
  import_no: 4,
  imported_at: "2026-12-20T08:00:00+00:00",
  edited_after: false,
  tool_version: "2.0",
  notice_ar: "عتبة الانتظار في الأداة بأيام العمل، والمنصة تقيسها بأيام تقويمية",
  items: [
    { area: "patterns", sheet: "48_Pattern_Library", cell: "D14", label: "WP-09", value: "3", status: "imported", target: "t", target_ar: "النمط WP-09، العتبة", reason: null, ksa: false },
    { area: "formulas", sheet: "44_Procedure_Registry", cell: "X6", label: "PAT", value: null, status: "matched", target: null, target_ar: null, reason: "same_logic", ksa: false },
    { area: "settings", sheet: "01B_Settings_Engine", cell: "B40", label: "C_Currency", value: "ريال", status: "not_imported", target: null, target_ar: null, reason: "currency", ksa: true },
  ],
  sheets: [
    { sheet: "48_Pattern_Library", reason: "read", ksa: false },
    { sheet: "07_SADAD", reason: "register", ksa: true },
  ],
  reasons: { same_logic: "المنطق نفسه في المحرك", currency: "عملة نسخة السعودية", read: "قُرئت", register: "سجل إدخال لا قواعد" },
  areas: { patterns: "أنماط الهدر", formulas: "المعادلات", settings: "الإعدادات" },
  counts: { imported: 1, matched: 1, not_imported: 1, sheets: 2 },
  ...over,
});

const IN_FORCE = { version: 1, approved_at: "2026-11-01T08:00:00+00:00", platform_version: 1, inferred: true };
const LATEST = { version: 2, status: "draft" as const, content_sha256: "sha-2", edited_by_reader: false };
const review = (over: Partial<Review> = {}): Review => ({
  latest: LATEST,
  in_force: IN_FORCE,
  platform_version: 2,
  changes: [change("النمط WP-09، العتبة، القيمة", "1", "3")],
  from_platform: [change("النمط WP-10، العتبة، القيمة", null, "7")],
  import: account(),
  ...over,
});
const EMPTY = review({ latest: null, in_force: null, changes: [], from_platform: [], import: null });
const notice = (over: Partial<PlatformNotice> = {}): PlatformNotice => ({
  platform_version: 2, in_force: IN_FORCE, newer: false, draft_version: null, base_sha256: "sha-1", differences: [], ...over,
});
const NEWER = notice({
  newer: true,
  differences: [
    { field: "patterns.WP-09.threshold", label_ar: "النمط WP-09، العتبة", state: "conflict", source_only: false, changes: [change("القيمة", "4", "1")] },
    { field: "dictionary.زيارة", label_ar: "العبارة «زيارة»", state: "update", source_only: false, changes: [change("الأولوية", null, "39")] },
    { field: "ranking.risk", label_ar: "معيار الترتيب «المخاطر»", state: "own", source_only: true, changes: [] },
  ],
});
/** قائمة الإجراءات فوق القواعد في الشاشة نفسها؛ اختبارها في ``zb-procedures.test.tsx``. */
const PROCEDURES = { "GET /zb/procedures": ok({ total: 0, limit: 20, offset: 0, items: [] }) };
const REVIEWER = { ...sessionOf(as("reviewer")), ...PROCEDURES };
const ADMIN = sessionOf(as("system_admin"));
const tool = () => new File(["x"], "أداة.xlsx");
const choose = async (user: ReturnType<typeof userEvent.setup>, file = tool()) => {
  const node = await screen.findByRole("form", { name: "استيراد ملف الأداة" });
  await user.upload(within(node).getByLabelText("ملف الأداة (Excel)"), file);
  expect(within(node).getByRole("button", { name: "استيراد" })).toBeEnabled();
  return { ...within(node), submit: () => fireEvent.submit(node) };
};

describe("المعتمد", () => {
  it("يرى الحساب كاملاً قبل زر الاعتماد، ولا يُفعَّل الزر إلا بإقراره", async () => {
    const after = review({ latest: { ...LATEST, status: "approved" }, in_force: { ...IN_FORCE, version: 2 }, changes: [] });
    const api = mockApi({ ...REVIEWER, [REVIEW]: [ok(review()), ok(after)], [APPROVE]: ok({ version: 2 }) });
    const user = userEvent.setup();
    const { container } = renderAt(URL_);
    const button = await screen.findByRole("button", { name: "اعتماد المسودة رقم 2" });
    expect(button).toBeDisabled();
    const table = (name: string | RegExp) => within(screen.getByRole("table", { name }));
    expect(table("ما يتغير عن النسخة السارية (رقم 1)").getByRole("row", { name: "النمط WP-09، العتبة، القيمة 1 3" })).toBeInTheDocument();
    expect(table(/ما يخالف قواعد المنصة/).getByRole("row", { name: /WP-10.* لا قيمة 7/ })).toBeInTheDocument();
    expect(table("ما لم يُستورد، وسببه").getByRole("row", { name: /C_Currency يخص السعودية الإعدادات 01B_Settings_Engine!B40 ريال عملة نسخة السعودية/ })).toBeInTheDocument();
    expect(table("ما استُورد").getByRole("row", { name: /WP-09 أنماط الهدر 48_Pattern_Library!D14 3 النمط WP-09، العتبة/ })).toBeInTheDocument();
    expect(table(/ما طابق منطق المنصة/).getByRole("row", { name: /المنطق نفسه في المحرك/ })).toBeInTheDocument();
    expect(table("أوراق الملف").getByRole("row", { name: /07_SADAD يخص السعودية سجل إدخال لا قواعد/ })).toBeInTheDocument();
    // التنبيه بأيام العمل، وكل ما في الحساب قبل الزر
    for (const shown of [screen.getByText(/بأيام العمل، والمنصة تقيسها بأيام تقويمية/), ...screen.getAllByRole("table")])
      expect(shown.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("form", { name: "استيراد ملف الأداة" })).toBeNull();
    expect(api.find(PLATFORM)).toHaveLength(0);
    expect(await axeViolations(container)).toEqual([]);

    await user.click(screen.getByRole("checkbox", { name: /قرأت الحساب/ }));
    await user.click(button);
    expect(await screen.findByText("اعتُمدت النسخة رقم 2، وهي السارية الآن.")).toBeInTheDocument();
    expect(api.find(APPROVE)[0]?.body).toEqual({ version: 2, content_sha256: "sha-2", import_no: 4 });
    expect(await screen.findByText("لا مسودة تنتظر الاعتماد.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /اعتماد/ })).toBeNull();
  });

  it("لا زر قبل وصول الحساب، ولا حين يتعذر", async () => {
    mockApi({ ...REVIEWER, [REVIEW]: [{ status: 500 }, ok(review())] });
    const user = userEvent.setup();
    renderAt(URL_);
    expect(await screen.findByRole("alert")).toHaveTextContent("حدث خطأ في الخادم");
    expect(screen.queryByRole("button", { name: /اعتماد/ })).toBeNull();
    await user.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByRole("button", { name: /اعتماد المسودة/ })).toBeDisabled();
  });

  it("مسودة تغيّرت بعد القراءة: يُعرض الرفض والحساب الجديد، ويسقط الإقرار", async () => {
    const second = review({ import: account({ import_no: 5, edited_after: true }) });
    const api = mockApi({
      ...REVIEWER, [REVIEW]: [ok(review()), ok(second)],
      [APPROVE]: refusal(409, "draft_changed", "هذه ليست مسودة القواعد الحالية؛ اقرأها ثم اعتمدها"),
    });
    const user = userEvent.setup();
    renderAt(URL_);
    await user.click(await screen.findByRole("checkbox", { name: /قرأت الحساب/ }));
    await user.click(screen.getByRole("button", { name: /اعتماد المسودة/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("هذه ليست مسودة القواعد الحالية");
    expect(await screen.findByText(/تغيّرت القواعد بعد هذا الاستيراد/)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /قرأت الحساب/ })).not.toBeChecked();
    expect(screen.getByRole("button", { name: /اعتماد المسودة/ })).toBeDisabled();
    expect(api.find(REVIEW)).toHaveLength(2);
  });

  it("من شارك في التحرير لا يعتمد، وأول نسخة تُقارن بالمنصة", async () => {
    mockApi({
      ...REVIEWER,
      [REVIEW]: ok(review({
        latest: { ...LATEST, version: 1, edited_by_reader: true }, in_force: null, changes: [], from_platform: [],
        import: account({ items: [], tool_version: null }),
      })),
    });
    renderAt(URL_);
    expect(await screen.findByText("شاركت في تحرير هذه المسودة، فيعتمدها مراجع غيرك.")).toBeInTheDocument();
    expect(screen.getByText(/ما يختلف عن قواعد المنصة.*لا قيمة تتغير/)).toBeInTheDocument();
    expect(screen.getByText("ما استُورد: لا شيء.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /اعتماد/ })).toBeNull();
  });
});

describe("من يدير القواعد", () => {
  it("يرفع الملف ببصمة ما قرأه، ويرى حسابه، ولا زر اعتماد له", async () => {
    const mine = review({ latest: { ...LATEST, version: 1, edited_by_reader: true }, in_force: null });
    const api = mockApi({
      ...ADMIN, [PLATFORM]: ok(notice({ in_force: null })), [REVIEW]: [ok(EMPTY), ok(mine)], [IMPORT]: ok({ version: 1 }),
    });
    const user = userEvent.setup();
    const { container } = renderAt(URL_);
    expect(await screen.findByText(/لا قواعد لجهتك بعد/)).toBeInTheDocument();
    const form = await choose(user);
    form.submit();
    expect(await form.findByText(/حُفظت المسودة رقم 1\. لا تسري قبل أن يعتمدها مراجع/)).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "ما لم يُستورد، وسببه" })).toBeInTheDocument();
    const [sent] = api.find(IMPORT);
    expect(sent?.path).toBe("/zb/import-tool");
    expect(sent?.headers["X-File-Name"]).toBe(encodeURIComponent("أداة.xlsx"));
    expect(screen.queryByRole("button", { name: /اعتماد/ })).toBeNull();
    expect(screen.queryByText("للمنصة نسخة قواعد أحدث")).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("لا يكتب فوق مسودة قائمة بلا تأكيد، ويعرض أخطاء الملف بخلاياها", async () => {
    const api = mockApi({
      ...ADMIN, [PLATFORM]: ok(notice()), [REVIEW]: ok(review()),
      [IMPORT]: refusal(422, "invalid_request", "مرفوض ولم يُحفظ منه شيء: 2 خطأ", {
        errors: [
          { sheet: "48_Pattern_Library", cell: "D14", code: "invalid_value", message: "قيمة لازمة غير موجودة" },
          { sheet: "01B_Settings_Engine", cell: null, code: "missing_setting", message: "الإعداد PAT_T3B غير موجود" },
        ],
      }),
    });
    const user = userEvent.setup();
    renderAt(URL_);
    const form = await choose(user);
    const asked = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    form.submit();
    expect(asked).toHaveBeenCalledWith(expect.stringContaining("المسودة رقم 2 لم تُعتمد"));
    expect(api.find(IMPORT)).toHaveLength(0);
    form.submit();
    const alert = await form.findByRole("alert");
    expect(alert).toHaveTextContent("48_Pattern_Library!D14: قيمة لازمة غير موجودة");
    expect(alert).toHaveTextContent("01B_Settings_Engine: الإعداد PAT_T3B غير موجود");
    expect(api.find(IMPORT)[0]?.path).toBe("/zb/import-tool?base_sha256=sha-2");
  });

  it("تنبيه النسخة الأحدث بفروقه، ولا يُرسل شيء قبل طلبه، وقيمة الجهة تبقى ما لم تُختر غيرها", async () => {
    const made: Adopted = {
      ...review({ import: null }), kept_ar: ["النمط WP-02، نوع الهدر"], moved: [{ phrase: "عبارة الجهة", before: 24, after: 39 }],
    };
    const api = mockApi({
      ...ADMIN, [PLATFORM]: ok(NEWER), [REVIEW]: ok(review({ latest: { ...LATEST, version: 1, status: "approved" }, import: null })),
      [ADOPT]: [refusal(409, "platform_changed", "تغيّرت نسخة المنصة بعد قراءتك"), ok(made)],
    });
    const user = userEvent.setup();
    const { container } = renderAt(URL_);
    const form = within(await screen.findByRole("form", { name: "نسخة أحدث من قواعد المنصة" }));
    expect(form.getByText(/لم يتغير عندكم شيء/)).toBeInTheDocument();
    expect(form.getByText(/استُنتج بأقرب نسخة/)).toBeInTheDocument();
    expect(form.getByRole("row", { name: /العبارة «زيارة» غيّرته المنصة وحدها .*لا قيمة.*39 قيمة المنصة/ })).toBeInTheDocument();
    expect(form.getByRole("row", { name: /المخاطر» غيّرتموه وحدكم؛ يبقى نص المصدر وحده قيمتكم/ })).toBeInTheDocument();
    const box = form.getByRole("checkbox", { name: "خذ قيمة المنصة: النمط WP-09، العتبة" });
    expect(box).not.toBeChecked();
    expect(form.getAllByRole("checkbox")).toHaveLength(1);
    expect(await axeViolations(container)).toEqual([]);
    expect(await screen.findByText("هذه النسخة لم تُستورد من ملف.")).toBeInTheDocument();
    expect(api.calls.every((c) => c.method === "GET")).toBe(true);

    const send = form.getByRole("button", { name: "إعداد مسودة بالنسخة الأحدث" });
    await user.click(box);
    await user.click(box);
    await user.click(send);
    expect(await form.findByRole("alert")).toHaveTextContent("تغيّرت نسخة المنصة بعد قراءتك");
    await waitFor(() => expect(send).toBeEnabled());
    await user.click(box);
    await user.click(send);
    expect(await form.findByText(/حُفظت المسودة رقم 2/)).toBeInTheDocument();
    expect(form.getByText("النمط WP-02، نوع الهدر")).toBeInTheDocument();
    expect(form.getByText("عبارة الجهة").closest("li")).toHaveTextContent("من 24 إلى 39");
    const base = { platform_version: 2, base_sha256: "sha-1", replace_draft: false };
    expect(api.find(ADOPT).map((c) => c.body)).toEqual([{ ...base, take: [] }, { ...base, take: ["patterns.WP-09.threshold"] }]);
  });

  it("المسودة القائمة لا تُستبدل بالنسخة الأحدث إلا بتأكيد", async () => {
    const api = mockApi({
      ...ADMIN, [PLATFORM]: ok({ ...NEWER, draft_version: 2, in_force: { ...IN_FORCE, inferred: false } }), [REVIEW]: ok(review()),
      [ADOPT]: ok({ ...review(), kept_ar: [], moved: [] }),
    });
    const user = userEvent.setup();
    renderAt(URL_);
    const asked = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const send = await screen.findByRole("button", { name: "إعداد مسودة بالنسخة الأحدث" });
    await user.click(send);
    expect(asked).toHaveBeenCalledWith(expect.stringContaining("المسودة رقم 2 لم تُعتمد"));
    expect(api.find(ADOPT)).toHaveLength(0);
    await user.click(send);
    await waitFor(() => expect(api.find(ADOPT)[0]?.body).toMatchObject({ replace_draft: true }));
  });
});

it("القارئ بلا إدارة ولا اعتماد يقرأ الحساب وحده، ومن نطاقه أضيق يُقال له السبب", async () => {
  mockApi({ ...sessionOf(as("evidence_contributor")), [REVIEW]: ok(review()) });
  const { unmount } = renderAt(URL_);
  expect(await screen.findByRole("table", { name: "أوراق الملف" })).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "الاعتماد" })).toBeNull();
  unmount();
  const api = mockApi(sessionOf(as("reviewer", "criterion", "DEMO:1")));
  renderAt(URL_);
  expect(await screen.findByText(/تُقرأ القواعد بصلاحية على الجهة كلها/)).toBeInTheDocument();
  expect(api.find(REVIEW)).toHaveLength(0);
});
