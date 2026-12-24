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
    expect(screen.getByText(/ليس في هذا الصندوق/)).toHaveTextContent("قرارات مسارات التصفير");
    expect(screen.queryByRole("button", { name: /الكل/ })).toBeNull();
    expect(await axeViolations(container)).toEqual([]);
  });

  const CASES: [string, object, string, string, string, object][] = [
    ["roi_entry", {}, "اعتماد", "", `/measurement/entries/${ENTRY}/approve`, {}],
    ["roi_entry", {}, "رفض", "الفترة خطأ", `/measurement/entries/${ENTRY}/reject`, { note_ar: "الفترة خطأ" }],
    ["roi_reference", { evidence_item_ids: [REQ] }, "اعتماد", "راجعته", `/measurement/references/${ENTRY}/approve`, { note_ar: "راجعته" }],
    ["proposal", { severity: "high" }, "تأجيل", "بعد الدمج", `/advisor/proposals/${ENTRY}/decision`, { decision: "deferred", reason: "بعد الدمج" }],
    ["agent_build", { role: "management", within_targets: false }, "اعتماد", "راجعت السجلات", `/studio/builds/${ENTRY}/management-decision`, { decision: "approved", reason: "راجعت السجلات" }],
    ["promotion_request", { role: "supervisor", agent_id: AGENT }, "اعتماد", "", `/promotion-requests/${ENTRY}/decision`, { decision: "approved" }],
    ["agent_notice", { agent_id: AGENT }, "رده والإبقاء على الحال", "سبب معروف", `/agent-notices/${ENTRY}/decision`, { decision: "declined", reason_ar: "سبب معروف" }],
  ];
  it.each(CASES)("%s يُبت فيه في مساره القائم وحده", async (kind, more, choice, reason, path, body) => {
    const api = mockApi({
      ...OWNER,
      "GET /cockpit/inbox": [inboxOf(group(kind, { total: 1, items: [waiting(ENTRY, more)] })), inboxOf(group(kind, {}))],
      [`GET /measurement/entries/${ENTRY}`]: ok(PROOF),
      [`GET /advisor/proposals/${ENTRY}`]: ok({ action_ar: "راجع البند", evidence_item_ids: [REQ], decision_record_id: RECORD, engine_id: "gap.detect" }),
      [`GET /studio/builds/${ENTRY}`]: ok({ charter: { goal_ar: "هدف" }, members: [{ key: "m", name_ar: "وكيل", goal_ar: "متابعة", skills: ["excellence.benchmarking"], invocation_reason: { text_ar: "طلب هدف" } }], stages: [{ id: "goal", name_ar: "الهدف", state: "done" }], dry_run: { total: 9, within_targets: false, shares_percent: { auto: "50.0", review: "30.0", escalate: "20.0" } } }),
      [`GET /agents/${AGENT}/performance`]: ok({ window_start: "2026-09-13", window_end: "2026-12-12", figures: {} }),
      [`POST ${path}`]: ok({}),
    });
    const user = userEvent.setup();
    const { container } = renderAt("/approvals");
    await user.click(await screen.findByRole("button", { name: "عرض التفاصيل والبت" }));
    const submit = screen.getByRole("button", { name: "تسجيل القرار" });
    expect(submit).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("القرار"), choice);
    if (reason) await user.type(screen.getByLabelText(/^السبب/), reason);
    expect(await axeViolations(container)).toEqual([]);
    await user.click(submit);
    expect(await screen.findByText("لا شيء ينتظر قرارك هنا.")).toBeInTheDocument();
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
});
