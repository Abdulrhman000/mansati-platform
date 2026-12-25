import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { CharterText } from "../api/studio";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { LISTS, as, ok, sessionOf } from "./samples";
import { BOSS, BUILD, PEOPLE, PLACE, REFERENCE_DATA, SUPERVISORS, build, refusal } from "./studio-samples";

const BASE = { ...LISTS, ...PEOPLE, "GET /studio/reference": ok(REFERENCE_DATA) };
const OWNER = { ...sessionOf(as("criterion_owner")), ...BASE };
const ADMIN = { ...sessionOf(as("system_admin")), ...BASE };
const ONE = `GET /studio/builds/${BUILD}`;
const PATCH = `PATCH /studio/builds/${BUILD}`;
const DEPLOY = `POST /studio/builds/${BUILD}/deploy`;
const DECIDE = `POST /studio/builds/${BUILD}/proposal/decision`;
const TEXT: CharterText = { persona_ar: "دور", steps_ar: ["أولى", "ثانية"], constraints_ar: ["قيد"], failure_criteria_ar: ["معيار"], subtasks: ["gaps"] };
const written = (more: object = {}) => ({ id: "f1", status: "pending_review" as const, text: TEXT, code: null, ...more });
const approved = build({
  status: "submitted", seal: "abcdef0123456789",
  stages: [{ id: "deployment", name_ar: "النشر", state: "current" }],
  approvals: [
    { kind: "supervisor", decision: "approved", reason: null, decided_at: "2026-12-21T08:00:00+00:00" },
    { kind: "management", decision: "approved", reason: "خارج الحد بسبب مقبول", decided_at: "2026-12-21T09:00:00+00:00" },
  ],
});

describe("الاستوديو", () => {
  it("مسودة من هدف مكتوب بمشرف يُختار بالاسم، ثم تُفتح", async () => {
    const made = build();
    const api = mockApi({
      ...OWNER, "GET /studio/builds": [ok([]), ok([made])], [ONE]: ok(made),
      "POST /studio/builds": [refusal("domain_unclear", "لم يتحدد مجال من الهدف", 422), { status: 201, json: made }],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/studio");
    expect(await screen.findByText("لا مسودة بعد.")).toBeInTheDocument();
    expect(api.find(SUPERVISORS)).toEqual([]); // كشف الأسماء مدقق فلا يُطلب قبل فتح النموذج
    await user.click(screen.getByRole("button", { name: "مسودة جديدة" }));
    const form = within(await screen.findByRole("form", { name: "مسودة جديدة" }));
    await user.type(form.getByLabelText("هدف الفريق"), "متابعة أدلة التميز");
    const send = form.getByRole("button", { name: "أنشئ المسودة" });
    expect(send).toBeDisabled();
    await user.selectOptions(await form.findByLabelText("المشرف البشري"), "منى سالم");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(send);
    expect(await form.findByText(/الخطوة التالية: اختر المجال/)).toBeInTheDocument();
    await user.selectOptions(form.getByLabelText("المجال"), "excellence");
    await user.click(send);
    expect(await screen.findByRole("region", { name: "مسودة البناء" })).toBeInTheDocument();
    expect(window.location.search).toBe(`?build=${BUILD}`);
    expect(api.find("POST /studio/builds").at(-1)?.body).toEqual({
      source: "goal", goal_ar: "متابعة أدلة التميز", supervisor_user_id: BOSS, domain: "excellence",
    });
  });

  it("استشاري مؤسسي من إطار، ولا مشرف مؤهلاً: يقال ولا يُنشأ", async () => {
    mockApi({ ...OWNER, [SUPERVISORS]: ok({ items: [] }), "GET /studio/builds": ok([]) });
    const user = userEvent.setup();
    renderAt("/studio");
    await user.click(await screen.findByRole("button", { name: "مسودة جديدة" }));
    await user.selectOptions(await screen.findByLabelText("مصدر المسودة"), "institutional_advisor");
    expect(await screen.findByText(/لا مستخدم آخر تشمل صلاحيته الإشراف هنا/)).toBeInTheDocument();
    expect(screen.queryByLabelText("هدف الفريق")).toBeNull();
    expect(screen.getByRole("button", { name: "أنشئ المسودة" })).toBeDisabled();
  });

  it("الأسئلة والمشرف يُحفظان، ومشرف العضو من مؤهلي وحدته", async () => {
    const charter = {
      ...build().charter,
      questions: [{ id: "q1", text_ar: "من يراجع؟", options: [{ id: "a", label_ar: "المالك", recommended: true }, { id: "b", label_ar: "المراجع", recommended: false }], answer: null }],
    };
    const b = build({ charter });
    const api = mockApi({ ...OWNER, "GET /studio/builds": ok([b]), [ONE]: ok(b), [PATCH]: ok(b) });
    const user = userEvent.setup();
    const { container } = renderAt(`/studio?build=${BUILD}`);
    await user.selectOptions(await screen.findByLabelText("من يراجع؟"), "b");
    await user.click(screen.getByRole("button", { name: "احفظ الإجابات" }));
    expect(await screen.findByText(/حُفظت الإجابات/)).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "اعتمد الموصى به لما لم يُجب عنه" }));
    await screen.findByText(/اعتُمد الموصى به/);
    await user.click(await screen.findByRole("button", { name: "تغيير مشرف محلل الفجوات" }));
    await user.selectOptions(await screen.findByLabelText("المشرف البشري"), "منى سالم");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(screen.getByRole("button", { name: "احفظ المشرف" }));
    await screen.findByText(/تغيّر المشرف/);
    expect(api.find(SUPERVISORS)[0]?.path).toBe(`/studio/supervisors?unit_id=${PLACE.id}`);
    expect(api.find(PATCH).map((c) => c.body)).toEqual([
      { answers: { q1: "b" } }, { adopt_recommended: true }, { members: [{ key: "m1", supervisor_user_id: BOSS }] },
    ]);
  });

  it("نص النموذج موسوم حتى يُقبل، ويُقبل بعد تعديل أو يُرفض", async () => {
    const waiting = build({ proposal: written() });
    const taken = build({ proposal: written({ status: "accepted", text: null }), charter: { ...build().charter, llm_assisted: true } });
    const api = mockApi({
      ...OWNER, "GET /studio/builds": ok([waiting]), [ONE]: [ok(waiting), ok(taken)],
      [DECIDE]: [refusal("number_in_text", "النص يحمل رقماً", 422), ok(taken)],
    });
    const user = userEvent.setup();
    const { container } = renderAt(`/studio?build=${BUILD}`);
    const form = within(await screen.findByRole("form", { name: "مراجعة نص النموذج" }));
    expect(form.getByText("كتبه نموذج، ولم يقبله أحد بعد")).toBeInTheDocument();
    expect(form.getByRole("button", { name: "اقبله كما هو" })).toBeEnabled();
    const steps = form.getByLabelText("الخطوات (نص النموذج)");
    await user.type(steps, "{enter}ثالثة");
    await user.click(await form.findByLabelText("خطة الأدلة"));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(form.getByRole("button", { name: "اقبله بعد تعديلك" }));
    expect(await form.findByRole("alert")).toHaveTextContent("النص يحمل رقماً");
    expect(steps).toHaveValue("أولى\nثانية\nثالثة"); // الرفض لا يضيع التعديل
    await user.click(form.getByRole("button", { name: "اقبله بعد تعديلك" }));
    expect(await screen.findByText("نص كتبه نموذج وقبله إنسان")).toBeInTheDocument();
    expect(api.find(DECIDE)[1]?.body).toEqual({
      accept: true, proposal_id: "f1", text: { ...TEXT, steps_ar: ["أولى", "ثانية", "ثالثة"], subtasks: ["gaps", "plan"] },
    });
  });

  it("رفض نص النموذج لا يرسل نصاً، وفشله يُقال بسببه", async () => {
    const waiting = build({ proposal: written() });
    const failed = build({ proposal: written({ status: "failed", text: null, code: "number_in_text" }) });
    const api = mockApi({ ...OWNER, "GET /studio/builds": ok([waiting]), [ONE]: [ok(waiting), ok(failed)], [DECIDE]: ok(failed) });
    const user = userEvent.setup();
    renderAt(`/studio?build=${BUILD}`);
    await user.click(await screen.findByRole("button", { name: "ارفض نص النموذج" }));
    expect(await screen.findByText(/لم يصل نص صالح/)).toBeInTheDocument();
    expect(api.find(DECIDE)[0]?.body).toEqual({ accept: false, proposal_id: "f1" });
    expect(screen.getByRole("button", { name: "اطلب نصاً من النموذج" })).toBeEnabled();
  });

  it("نموذج متوقف: الرسالة وموعد المحاولة التالية بدل طابور بلا تفسير", async () => {
    const waiting = build({
      proposal: written({
        status: "queued", text: null, code: "drafting_pending",
        message_ar: "المقترح ينتظر النموذج اللغوي لأنه متوقف الآن.", retry_at: "2026-12-20T08:05:00+00:00",
      }),
    });
    mockApi({ ...OWNER, "GET /studio/builds": ok([waiting]), [ONE]: ok(waiting) });
    renderAt(`/studio?build=${BUILD}`);
    expect(await screen.findByText(/ينتظر النموذج اللغوي لأنه متوقف/)).toBeInTheDocument();
    expect(screen.getByText(/المحاولة التالية/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "اطلب نصاً من النموذج" })).toBeNull();
  });

  it("مدير النظام يقرأ ما سيُنشر ثم يؤكده، ومن ليس مديراً لا يرى الزر", async () => {
    const api = mockApi({
      ...ADMIN, "GET /studio/builds": ok([approved]), [ONE]: [ok(approved), ok(build({ status: "deployed" }))], [DEPLOY]: ok(build({ status: "deployed" })),
    });
    const user = userEvent.setup();
    const { container, unmount } = renderAt(`/studio?build=${BUILD}`);
    await user.click(await screen.findByRole("button", { name: "راجع ما سيُنشر" }));
    const form = within(await screen.findByRole("form", { name: "تأكيد النشر" }));
    const row = within(await form.findByRole("row", { name: /محلل الفجوات/ }));
    for (const text of ["منى سالم", "وحدة الخدمات", "gap-analyst"]) expect(row.getByText(text)).toBeInTheDocument();
    expect(form.getByText("abcdef012345")).toBeInTheDocument();
    expect(form.getByText("خارج الحد بسبب مقبول")).toBeInTheDocument();
    const go = form.getByRole("button", { name: "انشر الوكيل" });
    expect(go).toBeDisabled();
    await user.click(form.getByLabelText("راجعت ما سيُنشر أعلاه"));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(go);
    expect(await screen.findByText("نُشر الفريق.")).toBeInTheDocument();
    expect(api.find(DEPLOY)).toHaveLength(1);
    unmount();
    mockApi({ ...OWNER, "GET /studio/builds": ok([approved]), [ONE]: ok(approved) });
    renderAt(`/studio?build=${BUILD}`);
    expect(await screen.findByText(/وبقي أن ينشرها مدير النظام/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "راجع ما سيُنشر" })).toBeNull();
  });

  it("المواصفة: الناقص يُكتب والمسجل يُقرأ", async () => {
    const field = (title_ar: string, state: "recorded" | "missing", items: string[] = []) => ({ title_ar, state, items: items.map((text_ar) => ({ text_ar, basis: "recorded" as const })) });
    const b = build({
      source: "agent_spec",
      spec: { step_no: 3, baseline_version: 2, stale_reasons: [], missing: ["outputs", "skills"], fields: { inputs: field("المدخلات", "recorded", ["طلب"]), outputs: field("المخرجات", "missing"), skills: field("المهارات", "missing") } },
    });
    const api = mockApi({ ...OWNER, "GET /studio/builds": ok([b]), [ONE]: ok(b), [PATCH]: ok(b) });
    const user = userEvent.setup();
    const { container } = renderAt(`/studio?build=${BUILD}`);
    const form = within(await screen.findByRole("form", { name: "حقول المواصفة" }));
    expect(form.queryByLabelText("المدخلات")).toBeNull();
    await user.type(form.getByLabelText("المخرجات"), "رد مقترح");
    await user.click(await form.findByLabelText("gap-analyst"));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(form.getByRole("button", { name: "احفظ المواصفة" }));
    await screen.findByText(/حُفظت المواصفة/);
    expect(api.find(PATCH)[0]?.body).toEqual({ spec: { outputs: ["رد مقترح"], skills: ["gap-analyst"] } });
    expect(screen.queryByRole("button", { name: /تغيير مشرف/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "مقترح النموذج" })).toBeNull();
  });

  it("من لا يقرأ المسودات يعرف لماذا", async () => {
    const api = mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS });
    renderAt("/studio");
    expect(await screen.findByText(/قراءة مسودات الفرق لمدير النظام/)).toBeInTheDocument();
    expect(api.find("GET /studio/builds")).toEqual([]);
    expect(screen.queryByRole("region", { name: "مسودة البناء" })).toBeNull();
  });

  it("مشرف العضو بلا قراءة عامة يقرأ مسودته ولا يعدّلها", async () => {
    mockApi({ ...sessionOf(as("evidence_contributor")), ...LISTS, [ONE]: ok(approved) });
    renderAt(`/studio?build=${BUILD}`);
    const panel = within(await screen.findByRole("region", { name: "مسودة البناء" }));
    expect(await panel.findByText("متابعة أدلة التميز")).toBeInTheDocument();
    expect(panel.queryByRole("button")).toBeNull();
  });
});
