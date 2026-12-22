import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, FW, KEY, LISTS, NODE, OTHER, UNIT, as, ok, sessionOf } from "./samples";

const unit = (id: string, name_ar: string, level: string, parent_id: string | null, status = "active") => ({ id, code: `C-${level}`, name_ar, level, parent_id, status });
const GRAPH = {
  units: [unit(UNIT, "قطاع الخدمات", "sector", null), unit(NODE, "إدارة المتعاملين", "department", UNIT), unit(DRAFT, "قسم منقول", "section", OTHER, "inactive")],
  positions: [
    { id: FW, code: "P1", title_ar: "رئيس القطاع", unit_id: UNIT },
    { id: OTHER, code: "P2", title_ar: "مدير الإدارة", unit_id: NODE },
  ],
  people: [{ id: DRAFT, name_ar: "***", position_id: FW }, { id: NODE, name_ar: "***", position_id: null }],
  links: [], masked: true,
};
const UNITS = ok({ units: [{ id: NODE, name_ar: "إدارة المتعاملين" }] });

const SOP = { id: OTHER, code: "SOP-1", title_ar: "استقبال الطلب", unit_id: UNIT, needs_review: 1 };
const DETAILS = {
  "GET /org/sops": ok([SOP, { ...SOP, id: DRAFT, code: "SOP-2", title_ar: "إجراء بلا خطوات", needs_review: 0 }]),
  [`GET /org/units/${UNIT}`]: ok({ mandates: [{ code: "M1", text_ar: "خدمة المتعاملين" }] }),
  [`GET /org/units/${NODE}`]: ok({ mandates: [] }),
  [`GET /org/sops/${DRAFT}`]: ok({ code: "SOP-2", steps: [] }),
  [`GET /org/sops/${OTHER}`]: ok({ code: "SOP-1", steps: [
    { id: FW, step_no: 1, title_ar: "تسجيل الطلب", mandate_code: "M1", task_class: "approval_gated", raci: [
      { role: "R", position_id: FW, position_code: "P1", needs_review: true, review_reason: "position_changed" },
      { role: "A", position_id: UNIT, position_code: "P-OUT", needs_review: false, review_reason: null },
    ] },
    { id: UNIT, step_no: 2, title_ar: "إغلاق الطلب", mandate_code: "M1", task_class: "scheduled", raci: [] },
  ] }),
};

describe("الهيكل", () => {
  it("اختصاصات الوحدة وإجراءاتها وخطواتها بمسؤولياتها، وعلامات المراجعة بأسبابها", async () => {
    const api = mockApi({ ...sessionOf(as("reviewer")), ...LISTS, "GET /org/units": UNITS, "GET /org/graph": ok(GRAPH), ...DETAILS });
    const user = userEvent.setup();
    const { container } = renderAt("/organization");
    const waiting = await screen.findByRole("region", { name: "تعيينات RACI تنتظر المراجعة" });
    expect(within(waiting).getAllByRole("listitem")).toHaveLength(1);
    await user.click(within(waiting).getByRole("button", { name: "SOP-1 استقبال الطلب" }));
    const steps = await within(waiting).findByRole("table", { name: "خطوات الإجراء SOP-1" });
    const [, first, second] = within(steps).getAllByRole("row");
    expect(first).toHaveTextContent("1 · تسجيل الطلبتتطلب اعتماداًM1");
    expect(first).toHaveTextContent("منفذ (R): رئيس القطاع ينتظر المراجعة: تغيّرت الوظيفة أو خط رفعها");
    expect(first).toHaveTextContent("مساءل (A): P-OUT");
    expect(second).toHaveTextContent("مجدولةM1لا تعيين لهذه الخطوة");
    await user.click(screen.getByRole("button", { name: "الاختصاصات والإجراءات: قطاع الخدمات" }));
    const details = await screen.findByRole("region", { name: "اختصاصات قطاع الخدمات وإجراءاتها" });
    expect(details).toHaveTextContent("M1 خدمة المتعاملين");
    await user.click(within(details).getByRole("button", { name: "SOP-2 إجراء بلا خطوات" }));
    expect(await within(details).findByText("لا خطوات مسجلة لهذا الإجراء.")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(details).getByRole("button", { name: "SOP-2 إجراء بلا خطوات" }));
    expect(within(details).queryByText("لا خطوات مسجلة لهذا الإجراء.")).toBeNull();
    await user.click(screen.getByRole("button", { name: "الاختصاصات والإجراءات: إدارة المتعاملين", hidden: true }));
    expect(await screen.findByText("لا اختصاصات مسجلة.")).toBeInTheDocument();
    expect(screen.getByText("لا إجراءات مسجلة.")).toBeInTheDocument();
    expect(api.find("GET /org/sops")).toHaveLength(1);
  });

  it("شجرة الوحدات بوظائفها، والوحدة التي غاب أصلها تظهر رأساً، والأسماء المحجوبة تُشرح", async () => {
    const api = mockApi({ ...sessionOf(as("reviewer")), ...LISTS, "GET /org/units": UNITS, "GET /org/graph": ok(GRAPH), "GET /org/sops": ok([]) });
    const user = userEvent.setup();
    const { container } = renderAt("/organization");
    const sector = (await screen.findByText("قطاع الخدمات")).closest("li") as HTMLElement;
    expect(sector).toHaveTextContent("(قطاع، C-sector)");
    expect(within(sector).getByRole("list", { name: "وظائف قطاع الخدمات" })).toHaveTextContent("رئيس القطاع: ***");
    expect(within(sector).getByText("مدير الإدارة").closest("li")).toHaveTextContent("شاغرة");
    expect(within(sector).queryByText("قسم منقول")).toBeNull();
    expect(screen.getByText("قسم منقول").closest("li")).toHaveTextContent("غير نشطة");
    expect(screen.getByText(/محجوبة عن دورك/)).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "استيراد الهيكل" })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("checkbox"));
    await user.selectOptions(screen.getByLabelText("اعرض"), "إدارة المتعاملين");
    await waitFor(() => expect(api.find("GET /org/graph").at(-1)?.path).toBe(`/org/graph?root=${NODE}&include_inactive=true`));
  });

  it("من منحته إدارة تُفتح له وحدته بلا طلب الهيكل كله، ومن منحته معيار يُشرح له", async () => {
    const api = mockApi({ ...sessionOf(as("evidence_contributor", "department", NODE)), ...LISTS, "GET /org/units": UNITS, "GET /org/graph": ok({ ...GRAPH, units: [], positions: [], people: [] }), "GET /org/sops": ok([]) });
    const { unmount } = renderAt("/organization");
    expect(await screen.findByText("لا وحدات في هذا الهيكل بعد.")).toBeInTheDocument();
    expect(new Set(api.find("GET /org/graph").map((c) => c.path))).toEqual(new Set([`/org/graph?root=${NODE}`]));
    expect(screen.queryByRole("option", { name: "الهيكل كله" })).toBeNull();
    unmount();
    mockApi({ ...sessionOf(as("reviewer", "criterion", KEY)), ...LISTS });
    renderAt("/organization");
    expect(await screen.findByText(/منحتك على معيار/)).toBeInTheDocument();
  });

  it("الاستيراد: أخطاء الصفوف بأسطرها، ثم النتيجة وتحديث الشجرة، وملف CSV يُسأل عن محتواه", async () => {
    const api = mockApi({
      ...sessionOf(as("system_admin")), ...LISTS, "GET /org/units": UNITS, "GET /org/graph": ok(GRAPH), "GET /org/sops": ok([]),
      "POST /org/import": [
        { status: 422, json: { detail: { code: "invalid_rows", message: "لم يُستورد شيء", errors: [{ line: 4, message: "الوحدات، السطر 4: الرمز مكرر" }] } } },
        ok({ file_id: FW, units: { created: 3, updated: 1 }, people: { created: 0, updated: 0 }, raci_marked: 2, ignored_sheets: ["ملاحظات"] }),
        ok({ file_id: FW, units: { created: 0, updated: 0 }, raci_marked: 0, ignored_sheets: [] }),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/organization");
    const form = await screen.findByRole("form", { name: "استيراد الهيكل" });
    const send = within(form).getByRole("button", { name: "استيراد" });
    expect(send).toBeDisabled();
    await user.upload(within(form).getByLabelText("الملف"), new File(["x"], "هيكل.xlsx"));
    expect(within(form).queryByLabelText("محتوى ملف CSV")).toBeNull();
    fireEvent.submit(form);
    expect(await within(form).findByRole("alert")).toHaveTextContent(/^لم يُستورد شيء الوحدات، السطر 4: الرمز مكرر$/);
    const before = api.find("GET /org/graph").length;
    fireEvent.submit(form);
    const table = await within(form).findByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(table).toHaveTextContent("الوحدات31");
    expect(form).toHaveTextContent("تعيينات RACI تنتظر المراجعة بعد التغيير: 2");
    expect(form).toHaveTextContent("ملاحظات");
    await waitFor(() => expect(api.find("GET /org/graph").length).toBeGreaterThan(before));
    expect(await axeViolations(container)).toEqual([]);
    await user.upload(within(form).getByLabelText("الملف"), new File(["x"], "p.CSV"));
    await user.selectOptions(within(form).getByLabelText("محتوى ملف CSV"), "الوظائف");
    fireEvent.submit(form);
    expect(await within(form).findByText("لا فرق بين الملف والهيكل المسجل.")).toBeInTheDocument();
    expect(api.find("POST /org/import").map((c) => c.path)).toEqual(["/org/import", "/org/import", "/org/import?entity=positions"]);
  });
});
