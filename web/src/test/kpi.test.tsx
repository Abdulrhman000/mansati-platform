import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { KpiSeries } from "../api/excellence";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { EV, EV2, LISTS, NODE, REQ, SERIES, UNIT, as, evidence, ok, pickFramework, sessionOf } from "./samples";

const CONTRIBUTOR = as("evidence_contributor");
const id = SERIES[0];
const item = `/evidence?item=${EV}`;
const sources = (items = [evidence({}, { id: EV2, title_ar: "كشف القياس" })], total = items.length) =>
  ok({ total, limit: 200, offset: 0, items });
const series = (over: Partial<KpiSeries> = {}): KpiSeries => ({
  id, name_ar: "رضا الزوار", unit: "percent", target: null, baseline: null, methodology: null,
  values: [{ period: "2024", value: "78", source_evidence_item_id: EV2 }], ...over,
});
const detail = (kpi = series(), doc = {}, over = {}) =>
  ok(evidence({ kpi_series: kpi, ...over }, { kind: "kpi_series", status: "draft", file: null, ...doc }));

describe("سلسلة مؤشر", () => {
  it("سلسلة جديدة بخط أساس كامل أو بلا خط أساس، ورابطها بعد الحفظ", async () => {
    const api = mockApi({
      ...sessionOf(CONTRIBUTOR), ...LISTS, "GET /evidence": sources(),
      "POST /kpi-series": ok({ id, evidence_id: EV }),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/evidence?view=kpi");
    expect(await screen.findByRole("link", { name: "مؤشر جديد" })).toHaveAttribute("aria-current", "page");
    await pickFramework(user);
    await user.selectOptions(await screen.findByLabelText("البند"), NODE);
    await user.selectOptions(screen.getByLabelText("متطلب الدليل"), REQ);
    await user.type(screen.getByLabelText("اسم المؤشر"), " رضا الزوار ");
    await user.selectOptions(screen.getByLabelText("وحدة القياس"), "percent");
    const save = screen.getByRole("button", { name: "حفظ السلسلة" });
    expect(save).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("اتجاه التحسن"), "higher_is_better");
    expect(save).toBeEnabled();
    await user.type(screen.getByLabelText("فترة خط الأساس"), "2023");
    expect(save).toBeDisabled(); // خط أساس ناقص
    await user.type(screen.getByLabelText("قيمة خط الأساس"), "70");
    await user.selectOptions(screen.getByLabelText("مصدر خط الأساس"), EV2);
    await user.type(screen.getByLabelText("المستهدف (اختياري)"), "90");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(save);
    expect(await screen.findByRole("link", { name: /افتح السلسلة/ })).toHaveAttribute("href", item);
    expect(api.find("POST /kpi-series")[0]?.body).toEqual({
      name_ar: "رضا الزوار", unit: "percent", direction: "higher_is_better", target: "90",
      subcriterion_id: NODE, requirement_id: REQ,
      baseline: { period: "2023", value: "70", source_evidence_item_id: EV2 },
    });
    expect(api.find("GET /evidence")[0]?.path).toContain("status=approved");
  });

  it("تُضاف القيم في المسودة بمصدر معتمد، ولا تُكرر فترة محفوظة", async () => {
    const api = mockApi({
      ...sessionOf(CONTRIBUTOR), ...LISTS, "GET /evidence": sources(undefined, 300),
      [`GET /evidence/${EV}`]: detail(),
      [`POST /kpi-series/${id}/values`]: ok({ id, added: 1 }),
    });
    const user = userEvent.setup();
    const { container } = renderAt(item);
    const form = within(await screen.findByRole("form", { name: "إضافة قيمة" }));
    expect(await form.findByText("تظهر أحدث الأدلة المعتمدة فقط.")).toBeInTheDocument();
    expect(api.find("GET /evidence").map((c) => c.path)).toEqual(["/evidence?status=approved&limit=200"]);
    await user.type(form.getByLabelText("الفترة"), "2024");
    await user.type(form.getByLabelText("القيمة"), "81.5");
    await user.selectOptions(form.getByLabelText("الدليل المصدر"), EV2);
    const add = form.getByRole("button", { name: "إضافة القيمة" });
    expect(form.getByText("لهذه الفترة قيمة محفوظة.")).toBeInTheDocument();
    expect(add).toBeDisabled();
    await user.clear(form.getByLabelText("الفترة"));
    await user.type(form.getByLabelText("الفترة"), "2025");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(add);
    expect(await screen.findByText("أُضيفت القيمة.")).toBeInTheDocument();
    expect(api.find(`POST /kpi-series/${id}/values`)[0]?.body).toEqual({
      values: [{ period: "2025", value: "81.5", source_evidence_item_id: EV2 }],
    });
  });

  it("ملف القيم: خطأ الصف يظهر بسطره، ثم يُقبل المصحح", async () => {
    const errors = [{ line: 3, code: "invalid_period", message: "الفترة بصيغة 2025" }];
    const api = mockApi({
      ...sessionOf(CONTRIBUTOR), ...LISTS, "GET /evidence": sources(),
      [`GET /evidence/${EV}`]: detail(),
      [`POST /kpi-series/${id}/import`]: [
        { status: 422, json: { detail: { code: "invalid_rows", message: "رُفض الملف كاملاً", errors, total: 1 } } },
        ok({ id, added: 2 }),
      ],
    });
    const user = userEvent.setup();
    renderAt(item);
    const form = await screen.findByRole("form", { name: "استيراد القيم من ملف" });
    expect(await within(form).findByText(EV2)).toBeInTheDocument();
    await user.upload(within(form).getByLabelText("ملف القيم"), new File(["x"], "v.csv"));
    fireEvent.submit(form);
    expect(await within(form).findByRole("alert")).toHaveTextContent("السطر 3: الفترة بصيغة 2025");
    fireEvent.submit(form);
    expect(await screen.findByText("أُضيفت القيم من الملف. عددها: 2")).toBeInTheDocument();
    expect(api.find(`POST /kpi-series/${id}/import`)[0]?.headers["X-File-Name"]).toBe("v.csv");
  });

  it("المنهجية تُحفظ كاملة على المعتمد، وما سُجل منها يبقى", async () => {
    const recorded = { formula_ar: "الراضون ÷ الكل", source_ar: "استبيان", owner_unit_id: EV2, frequency: null };
    const api = mockApi({
      ...sessionOf(CONTRIBUTOR), ...LISTS,
      [`GET /evidence/${EV}`]: detail(series({ methodology: recorded }), { status: "approved" }),
      [`PUT /kpi-series/${id}/methodology`]: ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt(item);
    const form = within(await screen.findByRole("form", { name: "منهجية القياس" }));
    expect(screen.queryByRole("form", { name: "إضافة قيمة" })).toBeNull();
    expect(form.getByRole("option", { name: /المالك المسجل/ })).toBeInTheDocument();
    await user.selectOptions(form.getByLabelText("دورية القياس (اختياري)"), "annual");
    await user.selectOptions(form.getByLabelText("الوحدة المالكة للمؤشر (اختياري)"), UNIT);
    await user.type(form.getByLabelText("العينة (اختياري)"), "كل الزوار");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(form.getByRole("button", { name: "حفظ المنهجية" }));
    expect(await screen.findByText("حُفظت منهجية القياس.")).toBeInTheDocument();
    expect(api.find(`PUT /kpi-series/${id}/methodology`)[0]?.body).toEqual({
      methodology: { formula_ar: "الراضون ÷ الكل", source_ar: "استبيان", sample_ar: "كل الزوار", frequency: "annual", owner_unit_id: UNIT },
    });
  });

  it("لا تحرير لمراجع ولا لسلسلة مقفلة، وبلا مصدر معتمد يُقال ما يلزم", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, [`GET /evidence/${EV}`]: detail() });
    const first = renderAt(item);
    expect(await screen.findByRole("table", { name: "القيم بفتراتها" })).toBeInTheDocument();
    expect(screen.queryByRole("form")).toBeNull();
    first.unmount();
    mockApi({ ...sessionOf(CONTRIBUTOR), ...LISTS, [`GET /evidence/${EV}`]: detail(series(), {}, { locked: true }) });
    const second = renderAt(item);
    expect(await screen.findByRole("table", { name: "القيم بفتراتها" })).toBeInTheDocument();
    expect(screen.queryByRole("form")).toBeNull();
    second.unmount();
    mockApi({ ...sessionOf(CONTRIBUTOR), ...LISTS, "GET /evidence": sources([]) });
    const third = renderAt("/evidence?view=kpi");
    expect(await screen.findByText(/لا ملف معتمداً في نطاقك بعد/)).toBeInTheDocument();
    third.unmount();
    mockApi({ ...sessionOf(CONTRIBUTOR), ...LISTS });
    renderAt("/evidence?view=kpi");
    expect(await screen.findByText("تعذر تحميل الأدلة المعتمدة.")).toBeInTheDocument();
  });

  it("سلسلة بلا قيمة لا تُرسل: الإرسال يقفل قيمها", async () => {
    mockApi({ ...sessionOf(CONTRIBUTOR), ...LISTS, "GET /evidence": sources(), [`GET /evidence/${EV}`]: detail(series({ values: [] })) });
    renderAt(item);
    expect(await screen.findByText(/أضف قيمة واحدة على الأقل/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "إرسال إلى المراجعة" })).toBeNull();
  });
});
