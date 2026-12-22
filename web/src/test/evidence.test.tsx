import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { CONFLICT, EV, EV2, FW, KEY, LISTS, NODE, REQ, SERIES, UNIT, as, evidence, ok, pickFramework, sessionOf } from "./samples";

// jsdom لا يرى ملف ``user.upload`` في فحص ``required``، فيُرسل النموذج بحدثه بعد التأكد من تفعيل الزر.
const page = (items = [evidence()], total = items.length) => ok({ total, limit: 50, offset: 0, items });
const item = `/evidence?item=${EV}`;
/** حقول الدليل كما يفكها الخادم من ترويستها. */
const sentFields = (call?: { headers: Record<string, string> }): unknown =>
  JSON.parse(new TextDecoder().decode(Uint8Array.from(atob(call?.headers["X-Evidence-Fields"] ?? ""), (c) => c.charCodeAt(0))));
const REVIEWER = as("reviewer");
const CHANGED = {
  reason: "changed",
  changed_fields: ["title_ar", "evidence"],
  from_version_no: 1,
  to_version_no: 2,
};
const suspended = () => evidence({ counted: false, suspended: true, review: [CHANGED] });
const DIFF = {
  [`GET /frameworks/${FW}/versions/2`]: ok({ nodes: [{ id: NODE, code: "1.2", title_ar: "جديد" }] }),
  [`GET /frameworks/${FW}/diff`]: ok({
    changed: [
      {
        code: "1.2",
        fields: ["title_ar", "evidence", "obligation", "results_periods", "rubric"],
        from: { title_ar: "العنوان القديم", evidence: [{ description_ar: "سياسة" }], results_periods: [], rubric: null },
        to: { title_ar: "العنوان الجديد", evidence: [{ description_ar: "سياسة معتمدة" }], results_periods: ["2025"], obligation: "mandatory", rubric: { a: 1 } },
      },
    ],
  }),
};

describe("سجل الأدلة", () => {
  it("يعرض حالة كل دليل وسبب عدم احتسابه، ويصفّي ويقلّب الصفحات", async () => {
    const items = [
      evidence(),
      evidence({ counted: false, disputed: true }, { id: EV2, title_ar: "مؤشر الرضا", kind: "kpi_series" }),
      evidence({ counted: false, not_adopted: true }, { id: "a" }),
      evidence({ counted: false }, { id: "b", superseded_by: EV }),
      evidence({ counted: false }, { id: "c", status: "draft" }),
    ];
    const api = mockApi({ ...sessionOf(REVIEWER), ...LISTS, "GET /evidence": page(items, 120) });
    const user = userEvent.setup();
    const { container } = renderAt("/evidence");
    const table = await screen.findByRole("table", { name: "الأدلة في نطاقك: 120" });
    for (const text of ["محتسب", "موقوف: رقمه محل تعارض ينتظر قرار إنسان", "غير محتسب: حُسم التعارض لمصدر آخر", "غير محتسب: حل بديل محله", "غير محتسب"])
      expect(within(table).getByRole("cell", { name: text })).toBeInTheDocument();
    expect(within(table).getAllByText(KEY)[0]).toHaveAttribute("dir", "ltr");
    expect(await axeViolations(container)).toEqual([]);
    expect(api.find("GET /evidence")[0]?.path).toContain("root=1");

    await user.click(screen.getByRole("button", { name: "التالي" }));
    await waitFor(() => expect(api.find("GET /evidence").at(-1)?.path).toContain("offset=50"));
    await user.click(await screen.findByRole("button", { name: "السابق" }));
    await waitFor(() => expect(api.find("GET /evidence").at(-1)?.path).toContain("offset=0"));
    await user.selectOptions(screen.getByLabelText("المعروض"), "موقوف لتغيّر بنده");
    await pickFramework(user);
    await waitFor(() => expect(api.find("GET /evidence").at(-1)?.path).toMatch(new RegExp(`framework_id=${FW}.*suspended=1`)));
    expect(api.find("GET /evidence").at(-1)?.path).not.toContain("root=1");
    // المراجع لا يرفع
    expect(screen.queryByRole("form", { name: "رفع دليل" })).toBeNull();
  });

  it("تبويب المراجعة يطلب ما ينتظرها، والقائمة الفارغة تُقال", async () => {
    const api = mockApi({ ...sessionOf(REVIEWER), ...LISTS, "GET /evidence": page([]) });
    const user = userEvent.setup();
    renderAt("/evidence");
    await user.click(await screen.findByRole("link", { name: "ما ينتظر المراجعة" }));
    expect(await screen.findByRole("heading", { level: 1, name: "أدلة تنتظر المراجعة" })).toBeInTheDocument();
    expect(await screen.findByText("لا أدلة بهذا الوصف في نطاقك.")).toBeInTheDocument();
    expect(api.find("GET /evidence").at(-1)?.path).toContain("needs_review=1");
    expect(screen.getByRole("link", { name: "ما ينتظر المراجعة" })).toHaveAttribute("aria-current", "page");
  });

  it("الرفض من الخادم والخطأ والدور الذي لا يقرأ", async () => {
    mockApi({ ...sessionOf(REVIEWER), ...LISTS, "GET /evidence": [{ status: 403, json: { detail: "forbidden" } }, page()] });
    const user = userEvent.setup();
    const { unmount } = renderAt("/evidence");
    expect(await screen.findByRole("alert")).toHaveTextContent("ليست لديك صلاحية");
    await user.click(screen.getByRole("button", { name: "إعادة المحاولة" }));
    expect(await screen.findByRole("table")).toBeInTheDocument();
    unmount();
    const api = mockApi({ ...sessionOf(as("system_admin")), ...LISTS });
    renderAt("/evidence");
    expect(await screen.findByText(/دورك الحالي لا يشملها/)).toBeInTheDocument();
    expect(api.find("GET /evidence")).toHaveLength(0);
  });
});

describe("رفع دليل", () => {
  it("يرفع الملف لمتطلب بند في نطاق الرافع ويفتح طريق الإرسال", async () => {
    const api = mockApi({
      ...sessionOf(as("evidence_contributor")),
      ...LISTS,
      "GET /evidence": page([]),
      "POST /evidence": ok({ id: EV2, sub_evidence: [], rejected_attachments: [{ name: "x", code: "y" }], attachments_not_extracted: 1 }),
    });
    const user = userEvent.setup();
    const { container } = renderAt(`/evidence?framework=${FW}&node=${NODE}&requirement=${REQ}`);
    const form = await screen.findByRole("form", { name: "رفع دليل" });
    const save = within(form).getByRole("button", { name: "حفظ مسودة" });
    expect(await within(form).findByLabelText("متطلب الدليل")).toHaveValue(REQ);
    expect(save).toBeDisabled();
    await user.type(within(form).getByLabelText("عنوان الدليل"), "سياسة جديدة");
    await user.selectOptions(await within(form).findByLabelText("الوحدة (اختياري)"), UNIT);
    const file = new File(["%PDF"], "سياسة.pdf", { type: "application/pdf" });
    await user.upload(within(form).getByLabelText("الملف"), file);
    expect(await axeViolations(container)).toEqual([]);
    expect(save).toBeEnabled();
    fireEvent.submit(form);
    expect(await within(form).findByText(/مرفقات لم تُقبل أو لم تُستخرج: 2/)).toBeInTheDocument();
    const [sent] = api.find("POST /evidence");
    expect(sent?.path).not.toContain("?");
    expect(sentFields(sent)).toEqual({ title_ar: "سياسة جديدة", subcriterion_id: NODE, requirement_id: REQ, unit_id: UNIT });
    expect(sent?.headers["X-File-Name"]).toBe(encodeURIComponent("سياسة.pdf"));
    expect(sent?.headers["Content-Type"]).toBe("application/octet-stream");
    expect(within(form).getByRole("link", { name: /افتح الدليل المحفوظ/ })).toHaveAttribute("href", `/evidence?item=${EV2}`);
    // الملف نفسه لا يُرفع مرتين بضغطة ثانية
    expect(save).toBeDisabled();
  });

  it("ملف أكبر من الحد يُقال بلا فقد ما كُتب، ونطاق بلا بنود يُشرح", async () => {
    mockApi({
      ...sessionOf(as("evidence_contributor")),
      ...LISTS,
      "GET /evidence": page([]),
      "POST /evidence": { status: 413 },
    });
    const user = userEvent.setup();
    const { unmount } = renderAt("/evidence");
    const form = await screen.findByRole("form", { name: "رفع دليل" });
    await pickFramework(user, 1);
    await user.selectOptions(await within(form).findByLabelText("البند"), NODE);
    await user.type(within(form).getByLabelText("عنوان الدليل"), "عنوان");
    await user.upload(within(form).getByLabelText("الملف"), new File(["x"], "a.pdf"));
    fireEvent.submit(form);
    expect(await within(form).findByRole("alert")).toHaveTextContent("الملف أكبر من الحد المسموح");
    expect(within(form).getByLabelText("عنوان الدليل")).toHaveValue("عنوان");
    unmount();
    mockApi({ ...sessionOf(as("evidence_contributor", "criterion", "DEMO:9")), ...LISTS, "GET /evidence": page([]) });
    renderAt(`/evidence?framework=${FW}`);
    expect(await screen.findByText("لا بند في نطاقك يقبل رفع دليل في هذا الإطار.")).toBeInTheDocument();
  });
});

describe("دليل واحد", () => {
  it("منحة الإدارة: قائمة الأطر متاحة، والوحدة الواحدة تُختار وتُرسل", async () => {
    const api = mockApi({
      ...LISTS, ...sessionOf(as("evidence_contributor", "department", UNIT)),
      "GET /evidence": page([]), "POST /evidence": ok({ id: EV, sub_evidence: [], rejected_attachments: [], attachments_not_extracted: 0 }),
    });
    const user = userEvent.setup();
    renderAt("/evidence");
    await pickFramework(user, 1);
    await user.selectOptions(await screen.findByLabelText("البند"), NODE);
    expect(screen.getByLabelText("الوحدة")).toHaveValue(UNIT);
    await user.type(screen.getByLabelText("عنوان الدليل"), "محضر");
    await user.upload(screen.getByLabelText("الملف"), new File(["x"], "a.pdf", { type: "application/pdf" }));
    fireEvent.submit(screen.getByRole("form", { name: "رفع دليل" }));
    await waitFor(() => expect(api.find("POST /evidence")).toHaveLength(1));
    expect(sentFields(api.find("POST /evidence")[0])).toMatchObject({ unit_id: UNIT });
  });

  it("المراجع يرى النص قبل التغيير وبعده، ولا يؤكد قبل أن يقر بقراءته", async () => {
    const api = mockApi({
      ...sessionOf(REVIEWER),
      ...LISTS,
      ...DIFF,
      [`GET /evidence/${EV}`]: [ok(suspended()), ok(evidence())],
      [`POST /evidence/${EV}/review`]: ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt(item);
    const table = await screen.findByRole("table", { name: /ما تغيّر في البند 1.2/ });
    expect(within(table).getByRole("row", { name: "العنوان العنوان القديم العنوان الجديد" })).toBeInTheDocument();
    expect(within(table).getByText("سياسة معتمدة")).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /الإلزام غير محدد mandatory/ })).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    const confirm = screen.getByRole("button", { name: "تأكيد المراجعة" });
    expect(confirm).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /قرأت ما تغيّر/ }));
    await user.click(confirm);
    expect(await screen.findByText("أُكدت المراجعة.")).toBeInTheDocument();
    expect(api.find(`POST /evidence/${EV}/review`)).toHaveLength(1);
    await waitFor(() => expect(screen.queryByRole("heading", { name: "ينتظر مراجعة إنسان" })).toBeNull());
  });

  it("من رفعه لا يؤكد ولا يبت، ومن لا يراجع يُقال له من يفعل", async () => {
    const mine = { submitted_by: REVIEWER.user_id };
    mockApi({ ...sessionOf(REVIEWER), ...LISTS, [`GET /evidence/${EV}`]: ok(evidence({ review: [CHANGED] }, mine)) });
    let view = renderAt(item);
    expect(await screen.findByText("رفعت هذا الدليل، فيؤكده مراجع غيرك.")).toBeInTheDocument();
    expect(await screen.findByText(/تعذر عرض النصين هنا/)).toHaveTextContent("العنوان، متطلبات الأدلة");
    view.unmount();
    mockApi({ ...sessionOf(REVIEWER), ...LISTS, [`GET /evidence/${EV}`]: ok(evidence({}, { ...mine, status: "submitted" })) });
    view = renderAt(item);
    expect(await screen.findByText("رفعت هذا الدليل، فيبت فيه مراجع غيرك.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "اعتماد" })).toBeNull();
    view.unmount();
    mockApi({
      ...sessionOf(as("evidence_contributor")), ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ review: [{ reason: "removed" }] }, { status: "approved" })),
    });
    view = renderAt(item);
    expect(await screen.findByText(/يؤكده مراجع في نطاق هذا المعيار/)).toBeInTheDocument();
    view.unmount();
    mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS, [`GET /evidence/${EV}`]: ok(evidence({}, { status: "submitted" })) });
    renderAt(item);
    expect(await screen.findByText("يبت فيه مراجع في نطاق هذا المعيار.")).toBeInTheDocument();
  });

  it("المراجع يعتمد بعد تأكيد، ويرفض بسبب", async () => {
    const api = mockApi({
      ...sessionOf(REVIEWER),
      ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ counted: false }, { status: "submitted" })),
      [`POST /evidence/${EV}/approve`]: { status: 409, json: { detail: "الدليل ليس بانتظار البت" } },
      [`POST /evidence/${EV}/reject`]: ok({}),
    });
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValue(true);
    const user = userEvent.setup();
    renderAt(item);
    const approve = await screen.findByRole("button", { name: "اعتماد" });
    await user.click(approve);
    expect(api.find(`POST /evidence/${EV}/approve`)).toHaveLength(0);
    await user.click(approve);
    expect(await screen.findByRole("alert")).toHaveTextContent("الدليل ليس بانتظار البت");
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("button", { name: "رفض" })).toBeDisabled();
    await user.type(screen.getByLabelText("سبب الرفض"), "الملف قديم");
    await user.click(screen.getByRole("button", { name: "رفض" }));
    expect(await screen.findByText("رُفض الدليل.")).toBeInTheDocument();
    expect(api.find(`POST /evidence/${EV}/reject`)[0]?.body).toEqual({ reason_ar: "الملف قديم" });
  });

  it("المسودة يرسلها صاحب الإجراء وحده بحسب نوعها", async () => {
    const draft = (over = {}, doc = {}) => ok(evidence({ counted: false, ...over }, { status: "draft", ...doc }));
    const api = mockApi({
      ...sessionOf(as("evidence_contributor")), ...LISTS,
      [`GET /evidence/${EV}`]: draft(), [`POST /evidence/${EV}/submit`]: ok({}),
    });
    const user = userEvent.setup();
    const { unmount } = renderAt(item);
    await user.click(await screen.findByRole("button", { name: "إرسال إلى المراجعة" }));
    expect(await screen.findByText("أُرسل الدليل إلى المراجعة.")).toBeInTheDocument();
    expect(api.find(`POST /evidence/${EV}/submit`)).toHaveLength(1);
    unmount();
    mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS, [`GET /evidence/${EV}`]: draft({}, { replaces_id: EV2 }) });
    const second = renderAt(item);
    expect(await screen.findByText("الدليل مسودة لم يرسلها صاحبها بعد.")).toBeInTheDocument();
    second.unmount();
    mockApi({ ...sessionOf(as("criterion_owner")), ...LISTS, [`GET /evidence/${EV}`]: draft({ linked_from_id: EV2 }) });
    renderAt(item);
    expect(await screen.findByRole("button", { name: "إرسال إلى المراجعة" })).toBeInTheDocument();
  });

  it("مالك المعيار يرفع بديلاً، والمؤشر يظهر بفتراته ومصادره وتعارضه", async () => {
    const api = mockApi({
      ...sessionOf(as("criterion_owner")), ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ sub_evidence: [evidence({}, { id: EV2, title_ar: "مرفق" })] })),
      [`POST /evidence/${EV}/replace`]: ok({ id: EV2, sub_evidence: [], rejected_attachments: [], attachments_not_extracted: 0 }),
    });
    const user = userEvent.setup();
    const { unmount } = renderAt(item);
    const form = await screen.findByRole("form", { name: "رفع بديل لهذا الدليل" });
    expect(screen.getByRole("link", { name: "مرفق" })).toBeInTheDocument();
    await user.upload(within(form).getByLabelText("الملف"), new File(["x"], "v2.pdf"));
    fireEvent.submit(form);
    expect(await within(form).findByText("حُفظ الدليل مسودة.")).toBeInTheDocument();
    expect(sentFields(api.find(`POST /evidence/${EV}/replace`)[0])).not.toHaveProperty("subcriterion_id");
    unmount();
    const series = {
      id: SERIES[0],
      name_ar: "رضا المتعاملين", unit: "percent", target: "90", baseline: { period: "2023", value: "70" },
      methodology: { formula_ar: "الراضون ÷ الكل", source_ar: "استبيان" },
      values: [{ period: "2025", value: "81", source_evidence_item_id: EV2 }],
    };
    const links = { rejection_reason_ar: "سبب سابق", replaces_id: EV2, superseded_by: EV2, parent_evidence_id: EV2 };
    mockApi({
      ...sessionOf(as("criterion_owner")), ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ disputed: true, locked: true, kpi_series: series }, { kind: "kpi_series", ...links })),
    });
    const second = renderAt(item);
    const values = await screen.findByRole("table", { name: "القيم بفتراتها" });
    expect(within(values).getByRole("row", { name: /2025 81/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "افتح التعارضات" })).toHaveAttribute("href", "/evidence?view=conflicts");
    expect(screen.queryByRole("form")).toBeNull();
    second.unmount();
    mockApi({
      ...sessionOf(as("criterion_owner")), ...LISTS,
      [`GET /evidence/${EV}`]: ok(evidence({ kpi_series: { ...series, target: null, baseline: null, methodology: null } }, { evidence_date: null, file: null, description_ar: null })),
    });
    renderAt(item);
    expect(await screen.findByText("طريقة الحساب ومصدر البيانات غير موثقين.")).toBeInTheDocument();
  });

  it("دليل لا وجود له في النطاق: رسالة لا شاشة فارغة", async () => {
    mockApi({ ...sessionOf(REVIEWER), ...LISTS });
    renderAt(`/evidence?item=${CONFLICT}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("غير موجود");
  });
});
