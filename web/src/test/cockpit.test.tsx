import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Figure } from "../api/cockpit";
import { axeViolations, mockApi, renderAt } from "./helpers";
import { FW, LISTS, REQ, as, ok, sessionOf } from "./samples";

const ENTRY = "e1111111-1111-4111-8111-111111111111";
const RECORD = "d2222222-2222-4222-8222-222222222222";
const AGENT = "a3333333-3333-4333-8333-333333333333";
const SECTOR = "51111111-1111-4111-8111-111111111111";
const UNIT = "52222222-2222-4222-8222-222222222222";
const OWNER = { ...sessionOf(as("criterion_owner")), ...LISTS };

const figure = (key: string, more: Partial<Figure>): Figure => ({
  key, label_ar: key, value: null, unit_ar: "", basis: "none", basis_ar: "", reason_ar: "لا مصدر محتسباً",
  entry_ids: [], record: null, evidence_item_ids: [], ...more,
});
const CARDS = {
  period: "2026", from: "2026-01-01", to: "2026-12-31", open: true,
  returns: {
    available: true, reason_ar: null, partial: false, hidden_ar: null,
    figures: [
      figure("saving", { label_ar: "وفر مباشر (مقيس)", value: "100.50", unit_ar: "XTS", basis: "measured", basis_ar: "قبل خصم تكلفة تشغيل النماذج", reason_ar: null, entry_ids: [ENTRY] }),
      figure("avoid", { label_ar: "تجنب تكلفة", value: "900.00", unit_ar: "XTS", basis: "estimated", basis_ar: "تقدير بوسيط إقليمي موثّق", reason_ar: null, entry_ids: [ENTRY] }),
      figure("roi", { label_ar: "مضاعف العائد", reason_ar: "لا محرك مسجلاً يحسب مضاعف العائد، فلا يُحسب هنا" }),
    ],
    not_counted: { pending: [ENTRY], lapsed: [], partial: [] },
  },
  readiness: {
    available: true, reason_ar: null,
    frameworks: [{
      framework_id: FW, name_ar: "إطار التجربة", computed_at: "2026-12-12T09:00:00Z", partial: true, notes_ar: [],
      figures: [figure("covered", { label_ar: "البنود المستوفاة", value: "3", unit_ar: "بند", basis: "count", basis_ar: "عدد بنود لا درجة", reason_ar: null, record: { decision_record_id: RECORD, engine_id: "coverage.weighted", computed_at: "2026-12-12T09:00:00Z" } })],
    }],
  },
};
const unit = (id: string, more: object) => ({
  id, code: "S1", name_ar: "قطاع الخدمات", level: "sector", parent_id: null, state: "none",
  state_ar: "لا فجوة تقرؤها منسوبة إليها في آخر حساب", gaps: [], agents: [], links: [], ...more,
});
const SPOT = { id: AGENT, code: "AG-1", name_ar: "وكيل المتابعة", status: "deployed", maturity_level: "L1", autonomy: { level: "L1", label_ar: "ينفذ بعد موافقة" } };
const MAP = {
  partial: false, hidden_ar: null, states: [],
  units: [
    unit(SECTOR, {}),
    unit(UNIT, {
      code: "D1", name_ar: "إدارة العمليات", level: "department", parent_id: SECTOR, state: "high",
      state_ar: "فجوة شدتها عالية", agents: [SPOT],
      gaps: [{ id: "g1", framework_id: FW, severity: "high", type: "undocumented_practice", node_code: null, decision_record_id: RECORD }],
    }),
  ],
  gaps: { available: true, reason_ar: null, runs: [{ framework_id: FW, name_ar: "إطار التجربة", computed_at: "2026-12-12T09:00:00Z", stale: true, partial: false }], never_run_ar: [], unplaced: 2 },
  agents: { available: true, reason_ar: null, unplaced: [] },
};
const SIM = { label_ar: "محاكاة: لم يتغير سجل ولم يُحفظ شيء", engine_id: "graph.dependency", engine_version: "1.0.0", input_hash: "a", output_hash: "b" };
const PROOF = {
  id: ENTRY, kind_ar: "وفر مباشر", label_ar: "مقيس", amount: "100.50", currency: "XTS", hours_saved: "5.0000", from: "2026-02-01", to: "2026-02-28",
  counts: true, evidence_item_ids: [REQ], decision_record_id: RECORD,
  proof: { engine_id: "roi.direct_saving", engine_version: "1.0.0", input_hash: "a", output_hash: "f00d" },
};
const API = { ...OWNER, "GET /cockpit/cards": ok(CARDS), "GET /cockpit/map": ok(MAP), [`GET /measurement/entries/${ENTRY}`]: ok(PROOF) };

describe("غرفة القيادة", () => {
  it("كل رقم يفتح قيده ودليله، وغير المقيس بسببه لا بصفر", async () => {
    mockApi(API);
    const user = userEvent.setup();
    const { container } = renderAt("/cockpit");
    const card = (await screen.findByRole("heading", { name: "وفر مباشر (مقيس)" })).closest("li") as HTMLElement;
    expect(card).toHaveTextContent("100.50 XTS");
    expect(card).toHaveTextContent("قبل خصم تكلفة تشغيل النماذج");
    await user.click(within(card).getByRole("button", { name: "مصدر الرقم" }));
    expect(await within(card).findByText("roi.direct_saving 1.0.0")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: /^دليل/ })).toHaveAttribute("href", `/evidence?item=${REQ}`);

    const guess = screen.getByRole("heading", { name: "تجنب تكلفة" }).closest("li") as HTMLElement;
    expect(guess).toHaveTextContent("تقدير");
    expect(guess).not.toHaveTextContent("مقيس");
    const roi = screen.getByRole("heading", { name: "مضاعف العائد" }).closest("li") as HTMLElement;
    expect(roi).toHaveTextContent("غير مقيس: لا محرك مسجلاً");
    expect(roi).not.toHaveTextContent("0");
    expect(within(roi).queryByRole("button")).toBeNull();
    expect(screen.getByText(/قيود تنتظر الاعتماد، لا تُحتسب/)).toHaveTextContent("(1)");

    const ready = screen.getByRole("region", { name: "إطار التجربة" });
    expect(ready).toHaveTextContent("والأعداد لما في نطاقك وحده");
    await user.click(within(ready).getByRole("button", { name: "مصدر الرقم" }));
    expect(ready).toHaveTextContent("coverage.weighted");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("المدة تُرسل كما كُتبت، وقسم غير متاح يظهر بسببه", async () => {
    const hidden = { available: false, reason_ar: "ليس في صلاحيتك أو نطاقك، فلا يُعرض هنا" };
    const api = mockApi({
      ...API,
      "GET /cockpit/cards": ok({ ...CARDS, returns: hidden, readiness: hidden }),
      "GET /cockpit/map": ok({ ...MAP, partial: true, hidden_ar: "الخريطة لإدارتك وما تحتها وحدها", gaps: hidden, agents: hidden, units: [unit(UNIT, { state: "unknown", state_ar: "الفجوات غير معروفة هنا", gaps: null, agents: null })] }),
    });
    const user = userEvent.setup();
    renderAt("/cockpit");
    expect(await screen.findAllByText(/^ليس في صلاحيتك/)).toHaveLength(2);
    expect(await screen.findByText("الفجوات غير معروفة هنا")).toBeInTheDocument();
    expect(screen.getByText("الخريطة لإدارتك وما تحتها وحدها")).toBeInTheDocument();
    await user.type(screen.getByLabelText("المدة"), "2026-Q1");
    await user.click(screen.getByRole("button", { name: "عرض" }));
    expect(api.find("GET /cockpit/cards").at(-1)?.path).toBe("/cockpit/cards?period=2026-Q1");
  });

  it("الخريطة: الحالة بنصها، والوحدة تفتح فجواتها ووكيلها ومحاكاة بلا مقدار", async () => {
    mockApi({
      ...API,
      [`GET /cockpit/what-if/units/${UNIT}`]: ok({
        unit_id: UNIT, simulation: SIM, hidden_ar: null, records: [], amount: null, amount_reason_ar: "لا معامل أثر موثقاً بدليل",
        affected: [{ kind: "unit", code: "S1", name_ar: "قطاع الخدمات", direction: "upstream", distance: 1, path: ["unit:D1", "unit:S1"] }],
      }),
      [`GET /agents/${AGENT}/performance`]: ok({ window_start: "2026-09-13", window_end: "2026-12-12", figures: { runs: { value: 4, reason: null, record_ids: [RECORD] }, tokens: { value: null, reason: "not_linked", record_ids: [] } } }),
      [`GET /rnd/agents/${AGENT}/figures`]: ok({
        found: { value: 1, reason: null, reason_ar: null, studies: [RECORD] }, proposed: { value: 0, reason: null, reason_ar: null },
        implemented: { value: 0, reason: null, reason_ar: null }, proven: { value: null, reason: "nothing_implemented", reason_ar: "لا مقترح نُفّذ بعد" },
      }),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/cockpit");
    const map = await screen.findByRole("list", { name: "خريطة الوحدات" });
    expect(within(map).getByText("فجوة شدتها عالية")).toHaveClass("tag", "high");
    expect(screen.getByText(/وتغيّر ما حُسبت به فأعد الحساب/)).toBeInTheDocument();
    await user.click(within(map).getByRole("button", { name: "إدارة: إدارة العمليات" }));
    const drawer = screen.getByRole("region", { name: "إدارة العمليات D1" });
    expect(within(drawer).getByRole("link", { name: "ممارسة غير موثقة" })).toHaveAttribute("href", `/gaps?framework=${FW}`);
    await user.click(within(drawer).getByRole("button", { name: "ماذا لو تغيّرت هذه الوحدة؟" }));
    const trial = await screen.findByRole("region", { name: "محاكاة أثر التغيير" });
    expect(trial).toHaveTextContent("محاكاة: لم يتغير سجل");
    expect(trial).toHaveTextContent("مقدار الأثر: غير مقيس");
    expect(within(trial).getByRole("cell", { name: "قد يأتي أثرها إلى هذه الوحدة" })).toBeInTheDocument();
    expect(within(drawer).getByText(/منشور، نضج/)).toHaveTextContent("AG-1، منشور، نضج L1");
    await user.click(within(drawer).getByRole("button", { name: "وكيل المتابعة" }));
    const agent = await screen.findByRole("region", { name: "وكيل المتابعة AG-1" });
    expect(await within(agent).findByText("غير مقيس: لا سجل مربوطاً بالوكيل")).toBeInTheDocument();
    expect(await within(agent).findByText("غير مقيس: لا مقترح نُفّذ بعد")).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
  });

  it("ماذا لو على الجاهزية: يرسل المتطلبات وحدها ويسم الناتج محاكاة", async () => {
    const api = mockApi({
      ...API,
      "POST /cockpit/what-if/readiness": ok({
        simulation: { ...SIM, engine_id: "coverage.weighted" }, base: { decision_record_id: RECORD, computed_at: "2026-12-12T09:00:00Z" },
        chosen: 1, already_satisfied: 0, unchanged_ar: "لا يتغير بهذه المحاكاة: فترات النتائج الناقصة",
        covered_criteria: { before: 0, after: 1 }, measured_criteria: 5,
        coverage: { before: null, after: null, reason_ar: "معايير أيزو بلا أوزان، فلا نسبة لها" },
        nodes: [{ code: "1.2", satisfied_before: 0, satisfied_after: 1, requirements: 1 }],
      }),
    });
    const user = userEvent.setup();
    renderAt("/cockpit");
    const panel = await screen.findByRole("region", { name: "ماذا لو: الجاهزية" });
    await within(panel).findAllByRole("option");
    await user.selectOptions(await within(panel).findByLabelText("الإطار"), FW);
    const [box] = await within(panel).findAllByRole("checkbox");
    expect(within(panel).getByRole("button", { name: "تشغيل المحاكاة" })).toBeDisabled();
    await user.click(box as HTMLElement);
    await user.click(within(panel).getByRole("button", { name: "تشغيل المحاكاة" }));
    const result = await screen.findByRole("region", { name: "نتيجة المحاكاة" });
    expect(result).toHaveTextContent("محاكاة: لم يتغير سجل");
    expect(result).toHaveTextContent("معايير أيزو بلا أوزان");
    const [sent] = api.find("POST /cockpit/what-if/readiness");
    expect(Object.keys(sent?.body as object)).toEqual(["framework_id", "requirement_ids"]);
    await user.click(box as HTMLElement); // تغيير الاختيار يمحو نتيجة لا تصفه
    expect(screen.queryByRole("region", { name: "نتيجة المحاكاة" })).toBeNull();
  });
});

const group = (kind: string, more: object) => ({ kind, title_ar: kind, available: true, reason_ar: null, total: 0, own: 0, items: [], ...more });
const waiting = (id: string, more: object = {}) => ({ id, title_ar: `عنصر ${id}`, since: "2026-12-12T09:00:00Z", ...more });
const WHY = {
  proposal_ar: "المسار المقترح للخطوة", why_ar: "لا سند نظامياً لها", reasons: [], missing: [{ code: "x", message_ar: "لا حجم مسجلاً" }],
  numbers: [{ key: "volume", label_ar: "حجم المعاملات", value: "10", unit_ar: "معاملة", period: "2026-03", evidence_item_ids: [REQ] }],
  sources: { decision_record_id: RECORD, evidence_item_ids: [REQ] },
};
const inboxOf = (...groups: object[]) => ok({ groups, shown_per_group: 50, not_covered_ar: ["قرارات مسارات التصفير"] });

describe("صندوق الاعتماد", () => {
  it("ما له شاشة يُفتح فيها، وعمل القارئ نفسه يُذكر أن غيره يقرره", async () => {
    mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(
        group("evidence", { total: 1, own: 2, items: [waiting("x1")] }),
        group("evidence_conflict", { total: 1, items: [waiting("x2")] }),
        group("draft", { total: 60, items: [waiting("x3")] }),
        group("roi_entry", { available: false, reason_ar: "الخدمة غير مهيأة في هذا التثبيت", total: null }),
      ),
    });
    const { container } = renderAt("/approvals");
    const links = await screen.findAllByRole("link", { name: "افتحه للبت فيه" });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/evidence?item=x1", "/evidence?conflict=x2", "/reports?draft=x3"]);
    expect(screen.getByText(/من عملك أنت، فيقرره غيرك/)).toHaveTextContent("2");
    expect(screen.getByText("الخدمة غير مهيأة في هذا التثبيت")).toBeInTheDocument();
    expect(screen.getByText(/المعروض أقدم/)).toHaveTextContent("1");
    expect(screen.getByRole("region", { name: "ما ليس في هذا الصندوق" })).toHaveTextContent("قرارات مسارات التصفير");
    expect(screen.queryByRole("button", { name: /الكل/ })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  const CASES: [string, object, string, string, string, object][] = [
    ["roi_entry", {}, "اعتماد", "", `/measurement/entries/${ENTRY}/approve`, {}],
    ["roi_entry", {}, "رفض", "الفترة خطأ", `/measurement/entries/${ENTRY}/reject`, { note_ar: "الفترة خطأ" }],
    ["roi_reference", { evidence_item_ids: [REQ] }, "اعتماد", "راجعته", `/measurement/references/${ENTRY}/approve`, { note_ar: "راجعته" }],
    ["proposal", { severity: "high" }, "تأجيل", "بعد الدمج", `/advisor/proposals/${ENTRY}/decision`, { decision: "deferred", reason: "بعد الدمج" }],
    ["agent_build", { role: "management", within_targets: false }, "اعتماد", "راجعت السجلات", `/studio/builds/${ENTRY}/management-decision`, { decision: "approved", reason: "راجعت السجلات" }],
    ["agent_build", { role: "supervisor", within_targets: false }, "اعتماد", "", `/studio/builds/${ENTRY}/supervisor-decision`, { decision: "approved" }],
    ["promotion_request", { role: "supervisor", agent_id: AGENT }, "اعتماد", "", `/promotion-requests/${ENTRY}/decision`, { decision: "approved" }],
    ["agent_notice", { agent_id: AGENT }, "رده والإبقاء على الحال", "سبب معروف", `/agent-notices/${ENTRY}/decision`, { decision: "declined", reason_ar: "سبب معروف" }],
    ["series_link", {}, "رفض", "سلسلة أخرى", `/measurement/series-links/${ENTRY}/reject`, { note_ar: "سلسلة أخرى" }],
    ["no_model_statement", {}, "اعتماد", "", `/measurement/no-model-statements/${ENTRY}/approve`, {}],
    ["zb_decision", { path: "digitize", reference_chars: null, approval_blocked_ar: null }, "اعتماد", "", `/zb/decisions/${ENTRY}/approve`, { path: "digitize" }],
    ["zb_decision", { path: "eliminate", reference_chars: 12, approval_blocked_ar: null, accountable_position_id: UNIT }, "اعتماد", "خطاب رقم 7 لسنة 2025", `/zb/decisions/${ENTRY}/approve`, { path: "eliminate", note_ar: "خطاب رقم 7 لسنة 2025", accountable_position_id: UNIT }],
    ["zb_decision", { path: "merge", reference_chars: 12, approval_blocked_ar: "وظيفة صاحب A شاغرة", accountable_position_id: UNIT }, "رفض", "مطلوبة نظاماً", `/zb/decisions/${ENTRY}/reject`, { path: "merge", note_ar: "مطلوبة نظاماً" }],
    ["lexicon", {}, "اعتماد", "", `/org/lexicon/${ENTRY}/decision`, { decision: "approve" }],
    ["lesson", {}, "رفض", "بلا مصدر", `/org/lessons/${ENTRY}/decision`, { decision: "reject", reason_ar: "بلا مصدر" }],
    ["persona", {}, "اعتماد بموافقة مكتبه", "", `/org/personas/${ENTRY}/decision`, { decision: "approve", approval_source: "office" }],
    ["position_link", { position_id: UNIT, link_id: ENTRY }, "اعتماد", "", `/org/position-links/${ENTRY}/decision`, { decision: "approve" }],
    ["position_ending", { position_id: UNIT, link_id: REQ }, "رفض", "لم ينتقل", `/org/position-endings/${ENTRY}/decision`, { decision: "reject", note_ar: "لم ينتقل" }],
    ["reference_review", { reference_id: "kpi-racer", source_url: "https://example.org/r.pdf" }, "رفض", "طبعة مسودة", `/references/kpi-racer/reviews/${ENTRY}/decision`, { decision: "rejected", reason: "طبعة مسودة" }],
  ];
  it.each(CASES)("%s يُبت فيه في مساره القائم وحده", async (kind, more, choice, reason, path, body) => {
    const api = mockApi({
      ...OWNER,
      "GET /cockpit/inbox": [inboxOf(group(kind, { total: 1, items: [waiting(ENTRY, more)] })), inboxOf(group(kind, {}))],
      [`GET /measurement/entries/${ENTRY}`]: ok(PROOF),
      [`GET /advisor/proposals/${ENTRY}`]: ok({ action_ar: "راجع البند", evidence_item_ids: [REQ], decision_record_id: RECORD, engine_id: "gap.detect" }),
      [`GET /studio/builds/${ENTRY}`]: ok({ charter: { goal_ar: "هدف" }, members: [{ key: "m", name_ar: "وكيل", goal_ar: "متابعة", skills: ["excellence.benchmarking"], invocation_reason: { text_ar: "طلب هدف" } }], stages: [{ id: "goal", name_ar: "الهدف", state: "done" }], dry_run: { total: 9, within_targets: false, shares_percent: { auto: "50.0", review: "30.0", escalate: "20.0" } } }),
      [`GET /agents/${AGENT}/performance`]: ok({ window_start: "2026-09-13", window_end: "2026-12-12", figures: {} }),
      [`GET /justification-cards/zb-decision/${ENTRY}`]: ok(WHY),
      "GET /org/personas": ok({ items: [] }),
      "GET /org/graph": ok({ people: [] }),
      "GET /org/position-links": ok({ items: [] }),
      [`POST ${path}`]: ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/approvals");
    await user.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    const submit = screen.getByRole("button", { name: "تسجيل القرار" });
    expect(submit).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("القرار"), choice);
    if (reason) await user.type(screen.getByLabelText(/^(السبب|مرجع)/), reason);
    if (screen.queryByText("اعرض البيان أعلاه قبل أن تعتمده.")) {
      expect(submit).toBeDisabled();
      await user.click(screen.getByRole("button", { name: /^اعرض(ها| الاسم)$/ }));
    } else expect(["persona", "position_link"]).not.toContain(kind);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(submit);
    expect(await screen.findByRole("region", { name: "لا شيء ينتظر قرارك في" })).toBeInTheDocument();
    expect(api.calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([[path, body]]);
  });

  it("رفض بلا سبب لا يُرسل، ورد الخادم يظهر ولا يضيع المكتوب", async () => {
    mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(group("roi_entry", { total: 1, items: [waiting(ENTRY)] })),
      [`GET /measurement/entries/${ENTRY}`]: ok(PROOF),
      [`POST /measurement/entries/${ENTRY}/reject`]: { status: 409, json: { detail: { code: "already_decided", message: "حُسم هذا القيد من قبل" } } },
    });
    const user = userEvent.setup();
    renderAt("/approvals");
    await user.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    await user.selectOptions(screen.getByLabelText("القرار"), "رفض");
    expect(screen.getByRole("button", { name: "تسجيل القرار" })).toBeDisabled();
    await user.type(screen.getByLabelText("السبب"), "مكرر");
    await user.click(screen.getByRole("button", { name: "تسجيل القرار" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("حُسم هذا القيد من قبل");
    expect(screen.getByLabelText("السبب")).toHaveValue("مكرر");
  });

  const DRAFT = { version: 3, content_sha256: "ab".repeat(32), against_ar: "النسخة المعتمدة 2", changes: [{ path: "weights.impact", before: "20", after: "30" }, { path: "cells.x", before: null, after: "نص" }] };
  const SETTINGS: [string, string][] = [["maturity_policy", "/maturity/policy/approve"], ["rnd_policy", "/rnd/policy/approve"], ["register_matrix", "/register/matrix/approve"]];
  it.each(SETTINGS)("%s تُعتمد بعد عرض فرقها وتأكيد قراءته", async (kind, path) => {
    const api = mockApi({
      ...OWNER,
      "GET /cockpit/inbox": [inboxOf(group(kind, { total: 1, items: [waiting("3", { draft: DRAFT })] })), inboxOf(group(kind, {}))],
      [`POST ${path}`]: ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/approvals");
    await user.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    expect(screen.getByRole("row", { name: "weights.impact 20 30" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "cells.x غير موجودة نص" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("القرار"), "اعتماد");
    expect(screen.queryByLabelText(/^السبب/)).toBeNull();
    const submit = screen.getByRole("button", { name: "تسجيل القرار" });
    expect(submit).toBeDisabled();
    await user.click(screen.getByLabelText("قرأت ما سبق كله"));
    expect(await axeViolations(container)).toEqual([]);
    await user.click(submit);
    expect(await screen.findByRole("region", { name: "لا شيء ينتظر قرارك في" })).toBeInTheDocument();
    expect(api.find(`POST ${path}`).map((c) => c.body)).toEqual([{ version: 3, content_sha256: DRAFT.content_sha256 }]);
  });

  it("وجهة سجل التدقيق تظهر بمضيفها ومنفذها وبصماتها وإعادة إرسالها بجانب السارية", async () => {
    const cert = (sha256: string) => ({ sha256, subject: "CN=receiver", expires_at: "2027-01-01T00:00:00Z" });
    const place = { version: 2, host: "siem.new.test", port: 6515, trust_anchors: [cert("cd".repeat(32))], client_certificate: null, confirm_close: true, replay: true, content_sha256: "ef".repeat(32) };
    const api = mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(group("siem_destination", { total: 1, items: [waiting("d", {
        destination: place,
        current: { ...place, version: 1, host: "siem.old.test", port: 6514, replay: false, client_certificate: cert("aa".repeat(32)), enabled: false },
      })] })),
      "POST /audit/siem/approve": ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/approvals");
    await user.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    expect(screen.getByRole("row", { name: "المضيف siem.new.test siem.old.test" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "المنفذ 6515 6514" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /^ما يُرسل من السجل السابق السجل كله من أوله/ })).toBeInTheDocument();
    expect(screen.getAllByText("cd".repeat(32))).toHaveLength(2);
    expect(screen.getByText(/موقوف الآن، والاعتماد يشغّله/)).toBeInTheDocument();
    expect(await axeViolations(container)).toEqual([]);
    await user.selectOptions(screen.getByLabelText("القرار"), "اعتماد");
    await user.click(screen.getByLabelText("قرأت ما سبق كله"));
    await user.click(screen.getByRole("button", { name: "تسجيل القرار" }));
    expect(api.find("POST /audit/siem/approve")[0]?.body).toEqual({ version: 2, content_sha256: place.content_sha256 });
  });

  it("ما يمنع اعتماد الحذف يظهر، ولا يُعرض إلا الرفض", async () => {
    mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(group("zb_decision", { total: 1, items: [waiting(ENTRY, { path: "eliminate", reference_chars: 12, approval_blocked_ar: "وظيفة صاحب A شاغرة" })] })),
      [`GET /justification-cards/zb-decision/${ENTRY}`]: ok(WHY),
    });
    renderAt("/approvals");
    await userEvent.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    expect(await screen.findByText(/وظيفة صاحب A شاغرة/)).toBeInTheDocument();
    expect(within(screen.getByLabelText("القرار")).getAllByRole("option").map((o) => o.textContent)).toEqual(["اختر القرار", "رفض"]);
    expect(screen.getByText(/لا حجم مسجلاً/)).toBeInTheDocument();
  });

  it("البيان الشخصي يُطلب صراحة من مساره المدقَّق", async () => {
    const PERSON = "51111111-aaaa-4111-8111-111111111111";
    const api = mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(
        group("position_link", { total: 1, items: [waiting(ENTRY, { position_id: UNIT, link_id: ENTRY })] }),
        group("persona", { total: 1, items: [waiting(REQ)] }),
      ),
      "GET /org/position-links": ok({ items: [{ id: ENTRY, user_name_ar: "نورة سالم", starts_on: "2026-01-01", ends_on: null }] }),
      "GET /org/personas": ok({ items: [{ id: REQ, entry_id: PERSON, preferences: { depth: "brief", max_lines: 3, red_green_figures: true, comparisons: null, legal_risks: false, delivery_ar: null, preferred_phrases_ar: [], avoided_phrases_ar: ["نحو الأفضل"] } }] }),
      "GET /org/graph": ok({ units: [], positions: [], people: [{ id: PERSON, name_ar: "هدى علي", position_id: null }], sops: [], mandates: [], links: [] }),
    });
    const user = userEvent.setup();
    renderAt("/approvals");
    for (const button of await screen.findAllByRole("button", { name: "عرض التفاصيل والبت" })) await user.click(button);
    expect(api.find("GET /org/position-links").concat(api.find("GET /org/personas"))).toEqual([]);
    await user.click(screen.getByRole("button", { name: "اعرض الاسم" }));
    expect(await screen.findByText("المستخدم: نورة سالم")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "اعرضها" }));
    expect(await screen.findByText(/هدى علي/)).toBeInTheDocument();
    expect(screen.getByText("نحو الأفضل")).toBeInTheDocument();
    expect(api.find("GET /org/position-links")[0]?.path).toBe(`/org/position-links?position_id=${UNIT}&status=pending`);
  });

  it("المقترحات المغلقة لزوال بندها تُقرأ بسببها، والبند المتغير يُذكر عند القرار", async () => {
    const proposal = { action_ar: "راجع البند", evidence_item_ids: [], decision_record_id: RECORD, engine_id: "gap.detect" };
    mockApi({
      ...OWNER,
      "GET /cockpit/inbox": inboxOf(
        group("proposal", { total: 1, items: [waiting(ENTRY)] }),
        group("zb_ruleset", { total: 1, items: [waiting("r1")] }),
        group("framework_draft", { total: 1, items: [waiting("v2", { framework_id: FW, version_no: 2 })] }),
      ),
      [`GET /advisor/proposals/${ENTRY}`]: ok({ ...proposal, framework_change: { state: "changed", version_no: 3, note_ar: "تغيّر نص هذا البند بعد المقترح" } }),
      "GET /advisor/proposals": ok({ total: 1, limit: 20, offset: 0, items: [{ ...proposal, id: "p9", node_code: "2.1.4", created_at: "2026-12-01", framework_change: { state: "removed", version_no: 4, note_ar: "حُذف هذا البند من الإطار" } }] }),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/approvals");
    const links = await screen.findAllByRole("link", { name: "افتحه للبت فيه" });
    expect(links.map((l) => l.getAttribute("href"))).toEqual(["/zero-bureaucracy", `/frameworks?framework=${FW}&version=2`]);
    await user.click(screen.getByRole("button", { name: "عرض التفاصيل والبت" }));
    expect(await screen.findByText(/تغيّر نص هذا البند/)).toHaveTextContent("3");
    await user.click(screen.getByRole("button", { name: "عرضها" }));
    expect(await screen.findByText(/حُذف هذا البند من الإطار/)).toHaveTextContent("4");
    expect(await axeViolations(container)).toEqual([]);
  });
});
