import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { FrameworkNode, VersionView } from "../api/frameworks";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { DRAFT, FW, NODE, OTHER, as, ok, sessionOf } from "./samples";

const PUB = { id: DRAFT, version_no: 1, status: "published", name_ar: "إطار", origin: "xlsx", published_at: "2026-10-01T08:00:00+00:00" };
const WORK = { ...PUB, version_no: 2, status: "draft", origin: "copy", published_at: null };
const list = (...versions: object[]) => ok([{ id: FW, code: "DEMO", framework_type: "award", versions }]);
const NODE1: FrameworkNode = {
  id: NODE, code: "1", title_ar: "القيادة", title_en: null, kind: "criterion", parent_id: null, parent_code: null, ordinal: 1, weight: "40",
  weight_source: { reference_id: "demo-guide", edition: "2026", page: 12 }, results_periods_required: [], evidence_requirements: [], clause_ref: null,
  intent_ar: null, obligation: null, llm_assisted: false, review_status: "not_required",
};
const GUESS: FrameworkNode = { ...NODE1, id: OTHER, code: "2", title_ar: "الشراكات", weight: null, weight_source: null, llm_assisted: true, review_status: "pending" };
const view = (over: Partial<VersionView> = {}): VersionView => ({
  framework: { id: FW, code: "DEMO", framework_type: "award" }, version: WORK, nodes: [NODE1, GUESS], references: [], review_pending: 0,
  publish_issues: [], preparation_estimate: null, publishing: { allowed: false, reason: "editor" }, ...over,
});
const V2 = `GET /frameworks/${FW}/versions/2`;
const V1 = `GET /frameworks/${FW}/versions/1`;
const PATCH = `PATCH /criteria/${NODE}`;
const at = `/frameworks?framework=${FW}`;
const admin = sessionOf(as("system_admin"));

describe("تحرير الإطار", () => {
  it("يرسل ما تغيّر وحده، وتغيير الوزن يمحو مصدره في النموذج ويرسل المكتوب", async () => {
    const api = mockApi({
      ...admin, "GET /frameworks": list(PUB, WORK), [V2]: ok(view()), [`GET /frameworks/${FW}/diff`]: ok({ added: [], removed: [], changed: [], rubric_changed: false, renamed: {} }),
      [PATCH]: [ok(NODE1), { status: 422, json: { detail: { code: "invalid", message: "بيانات غير صالحة", errors: [{ line: 0, message: "الطلب: مصدر الوزن ناقص" }] } } }, ok(NODE1)],
    });
    const user = userEvent.setup();
    const { container } = renderAt(at);
    await user.click(await screen.findByRole("button", { name: "تعديل 1" }));
    const form = () => screen.getByRole("form", { name: "تعديل البند 1" });
    const save = () => within(form()).getByRole("button", { name: "حفظ البند" });
    expect(save()).toBeDisabled();
    expect(await axeViolations(container)).toEqual([]);
    await user.type(within(form()).getByLabelText("العنوان"), " والحوكمة");
    await user.type(within(form()).getByLabelText("فترات النتائج"), "2024، 2025");
    await user.click(save());
    await waitFor(() => expect(screen.queryByRole("form", { name: "تعديل البند 1" })).toBeNull());
    expect(api.find(PATCH)[0]?.body).toEqual({ title_ar: "القيادة والحوكمة", results_periods: ["2024", "2025"] });
    expect(api.find(V2)).toHaveLength(2);
    expect(api.find(`GET /frameworks/${FW}/diff`)).toHaveLength(2); // الفرق يُقرأ بعد كل تحرير

    await user.click(screen.getByRole("button", { name: "تعديل 1" }));
    const weight = within(form()).getByLabelText("الوزن");
    await user.clear(weight);
    await user.type(weight, "50");
    expect(within(form()).getByLabelText("صفحة الوزن")).toHaveValue("");
    await user.type(within(form()).getByLabelText("مرجع الوزن"), "demo-guide");
    await user.click(save());
    expect(await within(form()).findByRole("alert")).toHaveTextContent("مصدر الوزن ناقص");
    await user.type(within(form()).getByLabelText("طبعة مرجع الوزن"), "2026");
    await user.type(within(form()).getByLabelText("صفحة الوزن"), "14");
    await user.click(save());
    await waitFor(() => expect(api.find(PATCH)).toHaveLength(3));
    // المرجع والطبعة كما كانا، ويُرسلان لأن الوزن تغيّر
    expect(api.find(PATCH)[2]?.body).toEqual({ weight: "50", weight_reference: "demo-guide", weight_edition: "2026", weight_page: "14" });
  });

  it("الإضافة تحت بند وفي الأعلى، والقبول، والحذف بتأكيد", async () => {
    const add = `POST /frameworks/${FW}/criteria`;
    const api = mockApi({
      ...admin, "GET /frameworks": list(WORK), [V2]: ok(view()), [add]: ok(NODE1), [`POST /criteria/${OTHER}/review`]: ok(GUESS),
      [`DELETE /criteria/${NODE}`]: [{ status: 409, json: { detail: { code: "has_children", message: "للبند فروع؛ احذفها أو انقلها أولاً" } } }, { status: 204 }],
    });
    const user = userEvent.setup();
    renderAt(at);
    await user.click(await screen.findByRole("button", { name: "إضافة تحت 1" }));
    let form = screen.getByRole("form", { name: "بند جديد تحت 1" });
    await user.type(within(form).getByLabelText("الرمز"), "1.1");
    await user.type(within(form).getByLabelText("العنوان"), "التوجه");
    await user.click(within(form).getByRole("button", { name: "حفظ البند" }));
    await waitFor(() => expect(api.find(add)[0]?.body).toEqual({ code: "1.1", title_ar: "التوجه", kind: "subcriterion", parent_code: "1" }));

    await user.click(screen.getByRole("button", { name: "إضافة بند في الأعلى" }));
    form = screen.getByRole("form", { name: "بند جديد" });
    await user.type(within(form).getByLabelText("الرمز"), "3");
    await user.type(within(form).getByLabelText("العنوان"), "النتائج");
    await user.selectOptions(within(form).getByLabelText("نوع البند"), "محور");
    await user.click(within(form).getByRole("button", { name: "حفظ البند" }));
    await waitFor(() => expect(api.find(add)[1]?.body).toEqual({ code: "3", title_ar: "النتائج", kind: "dimension", parent_code: "" }));

    expect(screen.queryByRole("button", { name: "قبول البند 1" })).toBeNull();
    await user.click(await screen.findByRole("button", { name: "قبول البند 2" }));
    await waitFor(() => expect(api.find(`POST /criteria/${OTHER}/review`)).toHaveLength(1));

    await user.click(screen.getByRole("button", { name: "حذف 1" }));
    const box = screen.getByRole("group", { name: "حذف البند 1" });
    expect(api.find(`DELETE /criteria/${NODE}`)).toHaveLength(0);
    await user.click(within(box).getByRole("button", { name: "تأكيد الحذف" }));
    expect(await screen.findByText("للبند فروع؛ احذفها أو انقلها أولاً")).toBeInTheDocument();
    await user.click(within(box).getByRole("button", { name: "تأكيد الحذف" }));
    await waitFor(() => expect(screen.queryByRole("group", { name: "حذف البند 1" })).toBeNull());
    await user.click(screen.getByRole("button", { name: "حذف 1" }));
    await user.click(screen.getByRole("button", { name: "تراجع" }));
    expect(api.find(`DELETE /criteria/${NODE}`)).toHaveLength(2);
  });

  it("المحرر لا يرى زر النشر ويُشرح له، وغيره ينشر بعد إقراره بالمراجعة، ثم تُقفل", async () => {
    const send = `POST /frameworks/${FW}/publish`;
    mockApi({ ...admin, "GET /frameworks": list(WORK), [V2]: ok(view({ publish_issues: [{ code: "review_pending", message: "البند 2 ينتظر مراجعة إنسان" }] })) });
    const first = renderAt(at);
    const panel = await screen.findByRole("region", { name: "نشر النسخة 2" });
    expect(panel).toHaveTextContent(/البند 2 ينتظر.*عملت على هذه النسخة/);
    expect(within(panel).queryByRole("button")).toBeNull();
    first.unmount();

    const user = userEvent.setup();
    const api = mockApi({
      ...admin, "GET /frameworks": [list(WORK), list({ ...PUB, version_no: 2 })],
      [V2]: [ok(view({ publishing: { allowed: true, reason: null } })), ok(view({ version: { ...PUB, version_no: 2 }, publishing: { allowed: false, reason: "published" } }))],
      [send]: [{ status: 409, json: { detail: { code: "separation_of_duties", message: "لا ينشر النسخة من حرّرها" } } }, ok(PUB)],
    });
    const { container } = renderAt(at);
    const button = await screen.findByRole("button", { name: "نشر النسخة" });
    expect(button).toBeDisabled();
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("checkbox"));
    await user.click(button);
    expect(await screen.findByRole("alert")).toHaveTextContent("لا ينشر النسخة من حرّرها");
    await user.click(button);
    await waitFor(() => expect(screen.queryByRole("region", { name: "نشر النسخة 2" })).toBeNull());
    expect(api.find(send).map((c) => c.body)).toEqual([{ version_no: 2 }, { version_no: 2 }]);
    expect(screen.queryByRole("button", { name: "تعديل 1" })).toBeNull();
    expect(await screen.findByRole("button", { name: "فتح نسخة جديدة" })).toBeInTheDocument();
  });

  it("القارئ على الجهة يرى المسودة وما يمنع نشرها بلا أزرار", async () => {
    mockApi({ ...sessionOf(as("reviewer")), "GET /frameworks": list(WORK), [V2]: ok(view({ publishing: { allowed: false, reason: "no_grant" } })) });
    renderAt(at);
    expect(await screen.findByText(/لمن له صلاحية النشر/)).toBeInTheDocument();
    expect(within(screen.getByRole("main")).queryAllByRole("button")).toEqual([]);
  });

  it("نسخة جديدة من المنشور، واستيراد ملف يفتح إطاره، ونموذج أيزو بلا وزن", async () => {
    const api = mockApi({
      ...admin, "GET /frameworks": [list(PUB), list(PUB, WORK)], [V1]: ok(view({ version: PUB, publishing: { allowed: false, reason: "published" } })),
      [V2]: ok(view({ framework: { id: FW, code: "ISO-X", framework_type: "iso_standard" } })), [`POST /frameworks/${FW}/versions`]: ok(WORK),
      "POST /frameworks/import": ok({ framework_id: FW, version: WORK, nodes: 7, ignored_sheets: ["ملاحظات"] }),
      [`GET /frameworks/${FW}/diff`]: ok({ added: [], removed: [], changed: [], rubric_changed: false, renamed: {} }),
    });
    const user = userEvent.setup();
    renderAt(at);
    await user.click(await screen.findByRole("button", { name: "فتح نسخة جديدة" }));
    await user.click(await screen.findByRole("button", { name: "تعديل 1" }));
    const form = screen.getByRole("form", { name: "تعديل البند 1" });
    expect(within(form).queryByLabelText("الوزن")).toBeNull();
    expect(within(form).getByLabelText("إرشاد المنصة")).toBeInTheDocument();
    await user.click(within(form).getByRole("button", { name: "إغلاق" }));
    expect(api.find(`POST /frameworks/${FW}/versions`)).toHaveLength(1);
    const upload = screen.getByRole("form", { name: "استيراد إطار" });
    fireEvent.submit(upload);
    expect(api.find("POST /frameworks/import")).toHaveLength(0);
    await user.upload(within(upload).getByLabelText("ملف الإطار"), new File(["x"], "إطار.xlsx"));
    fireEvent.submit(upload);
    expect(await within(upload).findByRole("status")).toHaveTextContent("اكتمل الاستيراد في مسودة النسخة 2. عدد البنود: 7. أوراق لم تُقرأ: ملاحظات.");
    expect(window.location.search).toBe(`?framework=${FW}`);
  });
});
