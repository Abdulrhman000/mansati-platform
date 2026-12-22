import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { EV, EV2, FRAMEWORKS, KEY, LISTS, OTHER, as, evidence, ok, sessionOf } from "./samples";

const ISO = { id: OTHER, code: "ISO-X", framework_type: "iso_standard", versions: [{ version_no: 1, status: "published", name_ar: "معيار تجريبي" }] };
const FILE = `POST /frameworks/${OTHER}/exports/audit-report`;
const ROUTES = {
  ...LISTS, "GET /frameworks": ok([FRAMEWORKS[0], ISO]),
  [`GET /frameworks/${OTHER}/clause-statuses`]: ok({ clauses: [{ code: "4.1", title_ar: "سياق الجهة" }, { code: "10.2", title_ar: "عدم المطابقة" }] }),
  "GET /evidence": [
    ok({ total: 2, limit: 1, offset: 0, items: [evidence()] }),
    ok({ total: 2, limit: 1, offset: 1, items: [evidence({}, { id: EV2, title_ar: "سجل المراجعة" })] }),
  ],
};

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:x");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
});

describe("تقرير تدقيق أيزو", () => {
  it("ملاحظة بفئتها وبندها وأدلتها تُرسل كما كُتبت، والرفض يسمي بنده وحقله", async () => {
    const api = mockApi({
      ...sessionOf(as("reviewer")), ...ROUTES,
      [FILE]: [
        { status: 409, json: { detail: { code: "findings_not_exportable", message: "في نص الملاحظات ما يمنع التصدير", items: [{ clause_code: "4.1", field: "cause_ar", code: "percentage_in_report", message_ar: "لا نسبة في تقرير التدقيق" }] } } },
        ok({}),
      ],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/reports");
    const section = await screen.findByRole("region", { name: "تقرير تدقيق أيزو" });
    expect(within(section).queryByRole("option", { name: "إطار تجريبي" })).toBeNull();
    await user.selectOptions(within(section).getByLabelText("الإطار"), OTHER);
    const form = await within(section).findByRole("form", { name: "ملاحظات التدقيق" });
    const box = within(form).getByRole("group", { name: "الملاحظة 1" });
    const field = (label: string) => within(box).getByLabelText(label);
    expect(within(field("البند")).getAllByRole("option").map((o) => o.textContent)).toEqual(["اختر البند", "4.1 · سياق الجهة", "10.2 · عدم المطابقة"]);
    expect(within(field("الفئة")).getAllByRole("option")).toHaveLength(4);
    await user.selectOptions(field("البند"), "4.1");
    await user.selectOptions(field("الفئة"), "B");
    await user.selectOptions(field("أضف دليلاً"), EV);
    await user.selectOptions(field("أضف دليلاً"), EV2);
    await user.click(within(box).getByRole("button", { name: "أزل: سجل المراجعة" }));
    expect(field("أضف دليلاً")).not.toBeRequired();
    await user.type(field("الملاحظة"), "غابت 7 سجلات");
    await user.click(within(box).getByRole("button", { name: "أسند به: سياسة الخدمات" }));
    await user.type(field("السبب"), "لا مسؤول");
    await user.type(field("التصحيح"), "وُثق");
    await user.type(field("الإجراء التصحيحي"), "تعيين مسؤول");
    fireEvent.change(field("موعد الإجراء"), { target: { value: "2027-01-10" } });
    fireEvent.change(within(form).getByLabelText("تاريخ التقرير"), { target: { value: "2026-12-20" } });
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(form).getByRole("button", { name: "تنزيل التقرير (Word)" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("البند 4.1، السبب: لا نسبة في تقرير التدقيق");
    await user.click(within(form).getByRole("button", { name: "تنزيل التقرير (Word)" }));
    expect(await within(form).findByRole("status")).toHaveTextContent("نُزّل الملف audit-report.docx.");
    expect(api.find(FILE)[1]?.body).toEqual({
      report_date: "2026-12-20",
      findings: [{ clause_code: "4.1", category: "B", evidence_item_ids: [EV], due_on: "2027-01-10", closed_on: null, statement_ar: `غابت 7 سجلات [[EV:${EV}]] `, cause_ar: "لا مسؤول", correction_ar: "وُثق", corrective_action_ar: "تعيين مسؤول" }],
    });
    expect(api.find("GET /evidence").filter((c) => c.path.includes("counted=1")).map((c) => c.path.split("offset=")[1])).toEqual(["0", "1"]);
  });

  it("إضافة ملاحظات وحذفها، والتقرير بلا ملاحظات", async () => {
    const api = mockApi({ ...sessionOf(as("criterion_owner", "criterion", KEY)), ...ROUTES, "GET /evidence": ok({ total: 1, limit: 200, offset: 0, items: [] }), [FILE]: ok({}) });
    const user = userEvent.setup();
    renderAt("/reports");
    await user.selectOptions(within(await screen.findByRole("region", { name: "تقرير تدقيق أيزو" })).getByLabelText("الإطار"), OTHER);
    const form = await screen.findByRole("form", { name: "ملاحظات التدقيق" });
    expect(within(form).getByText("لا دليل محتسباً على هذا المعيار")).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "إضافة ملاحظة" }));
    await user.type(within(within(form).getByRole("group", { name: "الملاحظة 2" })).getByLabelText("السبب"), "الثانية");
    await user.click(within(form).getByRole("button", { name: "احذف الملاحظة 1" }));
    expect(within(within(form).getByRole("group", { name: "الملاحظة 1" })).getByLabelText("السبب")).toHaveValue("الثانية");
    await user.click(within(form).getByRole("button", { name: "احذف الملاحظة 1" }));
    expect(within(form).getByText(/لا ملاحظات\. يصدر التقرير/)).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "تنزيل التقرير (Word)" }));
    await within(form).findByRole("status");
    expect(api.find(FILE)[0]?.body).toMatchObject({ findings: [] });
  });

  it("لا يظهر بلا معيار أيزو منشور، ولا لمن لا يصدّر", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS });
    const first = renderAt("/reports");
    await screen.findByRole("option", { name: "إطار تجريبي" });
    expect(screen.queryByRole("region", { name: "تقرير تدقيق أيزو" })).toBeNull();
    first.unmount();
    mockApi({ ...sessionOf(as("system_admin")), ...ROUTES });
    renderAt("/reports");
    expect(await screen.findByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "تقرير تدقيق أيزو" })).toBeNull();
  });
});
