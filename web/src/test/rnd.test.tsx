import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { LISTS, as, ok, sessionOf } from "./samples";
import { BOSS, BUILD, PEOPLE, REFERENCE_DATA, build as plain, refusal } from "./studio-samples";

const STUDY = "d1111111-1111-4111-8111-111111111111";
const AGENT = "a3333333-3333-4333-8333-333333333333";
const OWNER = { ...sessionOf(as("criterion_owner")), ...LISTS, ...PEOPLE };
const PROOF = { decision_record_id: "e2222222-2222-4222-8222-222222222222", engine_id: "drift.detect" };

const study = (more: object = {}) => ({
  id: STUDY, signal: "drift", title_ar: "ارتفع معدل الرفض", status: "passed", agent_id: AGENT, unit_id: null,
  still_observed: true, figures: { value: "37.50", threshold: "25.00", reason: null }, peer_hidden: false,
  records: ["r1", "r2"], proof: PROOF, opened_at: "2026-12-01T00:00:00Z", closed: null, build: null,
  assessments: [{ number: 1, verdict: "passed", reason_ar: null, note_ar: "من سجل الوحدة", months: 12, proof: PROOF, mine: false, assessed_at: "2026-12-02T00:00:00Z", currency: "XXX", result: { net_hours: "120.00", net_amount: "4000.00", net_total: null, missing: [], estimated: ["friction"] } }],
  ...more,
});
const list = (...items: object[]) => ok({ items });
const build = (more: object = {}) =>
  plain({ source: "rnd_study", study: { change_ar: "يتوقف عند ما رُفض مثله", status: "current", from_agent_id: AGENT }, ...more });
const TRIED = {
  total: 9, within_targets: true, shares_percent: { auto: "80.0", review: "15.0", escalate: "5.0" }, unresolved: ["past.1"],
  cases: [
    { id: "past.1", title_ar: "مقترح رُفض", source: "historical", outcome: "review", rule_ar: "بلا قاعدة" },
    { id: "syn.1", title_ar: "حالة عادية", source: "synthetic", outcome: "auto", rule_ar: "قاعدة" },
  ],
};
const REFERENCE = ok(REFERENCE_DATA);

describe("البحث والتطوير", () => {
  it("تعرض الدراسة بأرقامها وعتبتها وسجلها، وتطلب البناء، وتشرح الرفض وما بعده", async () => {
    const api = mockApi({
      ...OWNER,
      "GET /rnd/studies": [list(study()), list(study({ build: { status: "draft", id: BUILD } }))],
      [`POST /rnd/studies/${STUDY}/build`]: [refusal("gaps_stale", "تغيرت الأدلة بعد آخر حساب"), { status: 201, json: build() }],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/rnd");
    expect(await screen.findByText("ارتفع معدل الرفض")).toBeInTheDocument();
    expect(screen.getByText("37.50")).toBeInTheDocument();
    expect(screen.getByText("25.00")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "طلب بناء بديل" }));
    const send = screen.getByRole("button", { name: "اطلب مسودة البناء" });
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText("ما التغيير الذي يعالج الإشارة؟"), "يتوقف عند ما رُفض مثله");
    await user.click(send);
    expect(await screen.findByRole("alert")).toHaveTextContent("تغيرت الأدلة بعد آخر حساب");
    expect(screen.getByText(/الخطوة التالية: أعد تشغيل الفجوات/)).toBeInTheDocument();
    await user.selectOptions(await screen.findByLabelText("المشرف البشري"), "منى سالم");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(send);
    expect(await screen.findByRole("button", { name: "متابعة مسودة البناء" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "طلب بناء بديل" })).toBeNull();
    expect(api.find(`POST /rnd/studies/${STUDY}/build`).map((c) => c.body)).toEqual([
      { change_ar: "يتوقف عند ما رُفض مثله" },
      { change_ar: "يتوقف عند ما رُفض مثله", supervisor_user_id: BOSS },
    ]);
  });

  it("دراسة بلا وكيل يلزمها هدف ومجال ومشرف", async () => {
    const api = mockApi({
      ...OWNER,
      "GET /rnd/studies": list(study({ signal: "bottleneck", agent_id: null, unit_id: AGENT })),
      "GET /studio/reference": REFERENCE,
      [`POST /rnd/studies/${STUDY}/build`]: { status: 201, json: build() },
    });
    const user = userEvent.setup();
    renderAt("/rnd");
    await user.click(await screen.findByRole("button", { name: "طلب بناء بديل" }));
    await user.type(screen.getByLabelText("ما التغيير الذي يعالج الإشارة؟"), "متابعة البيان الناقص");
    await user.type(screen.getByLabelText("هدف الفريق"), "إكمال البيان");
    await user.selectOptions(await screen.findByLabelText("المجال"), "التميز المؤسسي");
    const send = screen.getByRole("button", { name: "اطلب مسودة البناء" });
    expect(send).toBeDisabled();
    await user.selectOptions(await screen.findByLabelText("المشرف البشري"), "منى سالم");
    expect(api.find("GET /studio/supervisors")[0]?.path).toBe(`/studio/supervisors?unit_id=${AGENT}`);
    await user.click(send);
    expect(api.find(`POST /rnd/studies/${STUDY}/build`)[0]?.body).toEqual({
      change_ar: "متابعة البيان الناقص", goal_ar: "إكمال البيان", domain: "excellence", supervisor_user_id: BOSS,
    });
  });

  it("تُغلق الدراسة بسبب مكتوب، وتُقرأ المغلقة بسببها", async () => {
    const closed = study({ status: "closed", closed: { reason_ar: "لا يمكن قياس أثرها", closed_at: "2026-12-03T00:00:00Z", mine: true } });
    const api = mockApi({
      ...OWNER,
      "GET /rnd/studies": [list(study()), list(), list(closed)],
      [`POST /rnd/studies/${STUDY}/closure`]: ok(closed),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/rnd");
    await user.click(await screen.findByRole("button", { name: "إغلاق بسبب مكتوب" }));
    const send = screen.getByRole("button", { name: "أغلق الدراسة" });
    expect(send).toBeDisabled();
    await user.type(screen.getByLabelText("سبب الإغلاق"), "لا يمكن قياس أثرها");
    await user.click(send);
    expect(await screen.findByText("لا دراسة بهذه الحالة.")).toBeInTheDocument();
    expect(api.find(`POST /rnd/studies/${STUDY}/closure`)[0]?.body).toEqual({ reason_ar: "لا يمكن قياس أثرها" });
    await user.selectOptions(screen.getByLabelText("الحالة"), "مغلقة بسبب");
    expect(await screen.findByText("لا يمكن قياس أثرها")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "إغلاق بسبب مكتوب" })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("المسودة: تشغيل جاف ثم حسم الحالات ثم تقديم، وكل رفض بخطوته التالية", async () => {
    const api = mockApi({
      ...OWNER,
      "GET /rnd/studies": list(study({ build: { status: "draft", id: BUILD } })),
      "GET /studio/reference": REFERENCE,
      [`GET /studio/builds/${BUILD}`]: [
        ok(build()), ok(build({ status: "tested", dry_run: TRIED })), ok(build({ dry_run: null })),
        ok(build({ status: "tested", dry_run: { ...TRIED, unresolved: [] } })), ok(build({ status: "submitted" })),
      ],
      [`POST /studio/builds/${BUILD}/dry-run`]: ok(build()),
      [`PATCH /studio/builds/${BUILD}`]: ok(build()),
      [`POST /studio/builds/${BUILD}/submit`]: [refusal("no_change", "المسودة مطابقة لقواعد الوكيل القائم"), ok(build({ status: "submitted" }))],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/rnd");
    await user.click(await screen.findByRole("button", { name: "متابعة مسودة البناء" }));
    const panel = await screen.findByRole("region", { name: "مسودة البناء" });
    expect(await within(panel).findByText(/لم يُشغَّل التشغيل الجاف/)).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "تقديم للمشرف والإدارة" })).toBeDisabled();
    await user.click(within(panel).getByRole("button", { name: "تشغيل جاف" }));
    await user.selectOptions(await within(panel).findByLabelText(/ما يفعله الوكيل في: مقترح رُفض/), "توقف عندها");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(within(panel).getByRole("button", { name: "احفظ القرارات" }));
    await screen.findByText(/أعد التشغيل الجاف ليُختبر أثرها/);
    await user.click(within(panel).getByRole("button", { name: "تشغيل جاف" }));
    await screen.findByText("اكتمل التشغيل الجاف.");
    const submit = await within(panel).findByRole("button", { name: "تقديم للمشرف والإدارة" });
    await user.click(submit);
    expect(await screen.findByRole("alert")).toHaveTextContent("المسودة مطابقة");
    expect(screen.getByText(/الخطوة التالية: احسم حالة/)).toBeInTheDocument();
    await user.click(submit);
    expect(await screen.findByText(/تنتظر المشرف والإدارة/)).toBeInTheDocument();
    expect(api.find(`PATCH /studio/builds/${BUILD}`)[0]?.body).toEqual({ decisions: { "past.1": "stop" } });
  });

  it("بعد اكتمال الموافقات لا يقال إنها تنتظر المشرف", async () => {
    const approved = build({ status: "submitted", stages: [{ id: "deployment", name_ar: "النشر", state: "current" }] });
    mockApi({
      ...OWNER,
      ...LISTS,
      "GET /rnd/studies": list(study({ build: { id: BUILD, status: "submitted", tested: true, agent_ids: [], deployed_at: null } })),
      [`GET /studio/builds/${BUILD}`]: ok(approved),
    });
    const user = userEvent.setup();
    renderAt("/rnd");
    await user.click(await screen.findByRole("button", { name: "متابعة مسودة البناء" }));
    expect(await screen.findByText(/اكتملت الموافقات، وبقي أن ينشرها مدير النظام من شاشة الاستوديو/)).toBeInTheDocument();
    expect(screen.queryByText(/تنتظر المشرف والإدارة/)).toBeNull();
  });

  it("أرقام الأثر: لكل مدخل قيمة بدليل أو سبب غيابها، والصافي من الخادم وحده", async () => {
    const open = study({ status: "open", assessments: [] });
    const failed = { ...study().assessments[0], verdict: "failed", reason_ar: "الصافي دون العتبة" };
    const api = mockApi({
      ...OWNER,
      "GET /rnd/studies": [list(open), list(study({ status: "open", assessments: [failed] }))],
      "GET /evidence": ok({ total: 1, limit: 100, offset: 0, items: [{ evidence: { id: PROOF.decision_record_id, title_ar: "سجل الوحدة" }, counted: true }] }),
      [`POST /rnd/studies/${STUDY}/assessments`]: [refusal("currency_mismatch", "العملة غير عملة تكلفة الساعة المعتمدة"), ok(open)],
    });
    const user = userEvent.setup();
    const { container } = renderAt("/rnd");
    await user.click(await screen.findByRole("button", { name: "إدخال أرقام الأثر" }));
    const form = within(await screen.findByRole("form", { name: "أرقام الأثر الصافي" }));
    await user.selectOptions(await form.findByLabelText("هل لـ«الوقت الموفر» قيمة؟"), "yes");
    await user.type(form.getByLabelText("قيمة «الوقت الموفر» لكامل المدة"), "120.5");
    await user.selectOptions(form.getByLabelText("أساس «الوقت الموفر»"), "estimated");
    await user.selectOptions(form.getByLabelText("أضف دليل «الوقت الموفر»"), "سجل الوحدة");
    for (const name of ["التكلفة الموفرة", "كسب مستوى الخدمة", "الاحتكاك عبر الوحدات", "مخاطر الامتثال", "كلفة التنفيذ"]) {
      await user.selectOptions(form.getByLabelText(`هل لـ«${name}» قيمة؟`), "no");
      await user.type(form.getByLabelText(`سبب غياب قيمة «${name}»`), "لم يُقس");
    }
    await user.type(form.getByLabelText("المدة التي تغطيها الأرقام (شهور)"), "12");
    await user.type(form.getByLabelText("العملة"), "xxx");
    const send = form.getByRole("button", { name: "احسب الأثر الصافي" });
    expect(send).toBeDisabled();
    await user.selectOptions(form.getByLabelText("هل يتعارض المقترح مع اختصاص قانوني؟"), "later");
    expect(await axeViolations(container)).toEqual([]);
    await user.click(send);
    expect(await form.findByRole("alert")).toHaveTextContent("العملة غير عملة");
    await user.click(send);
    expect(await screen.findByText("120.00")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "أرقام الأثر الصافي" })).toBeNull();
    const sent = api.find(`POST /rnd/studies/${STUDY}/assessments`)[1]?.body as { figures: Record<string, unknown> };
    expect(sent).toMatchObject({ months: 12, currency: "XXX" });
    expect(sent).not.toHaveProperty("mandate_conflicts"); // «لم تُراجع» ليست «لا تعارض»
    expect(sent.figures.time_saved).toEqual({ value: "120.5", unit: "hours", basis: "estimated", evidence_item_ids: [PROOF.decision_record_id] });
    expect(sent.figures.friction).toEqual({ value: null, reason_ar: "لم يُقس" });
  });

  it("المراجع يقرأ ولا يكتب، ومدير النظام لا يقرأ الدراسات", async () => {
    mockApi({ ...sessionOf(as("reviewer")), ...LISTS, "GET /rnd/studies": list(study({ figures: { value: null, threshold: "25.00", reason: "too_few_records" }, peer_hidden: true, still_observed: false, status: "open" })) });
    const first = renderAt("/rnd");
    expect(await screen.findByText(/السجلات دون الحد الأدنى/)).toBeInTheDocument();
    expect(screen.getByText(/في وحدة لا تقرؤها/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /بناء|إغلاق/ })).toBeNull();
    first.unmount();
    const api = mockApi({ ...sessionOf(as("system_admin")), ...LISTS });
    renderAt("/rnd");
    expect(await screen.findByText(/قراءة الدراسات لمالك معيار/)).toBeInTheDocument();
    expect(api.find("GET /rnd/studies")).toEqual([]);
  });
});
