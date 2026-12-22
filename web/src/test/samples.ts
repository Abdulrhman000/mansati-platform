/** بيانات مخترعة لاختبارات شاشات العمل على الإطار: لا اسم جهة ولا نص دليل حقيقي. */
import { screen } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import type { Conflict, DraftEntry, DraftTrace, EvidenceDetail, Gap, GapRun, ReadinessNode } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { SESSION } from "./helpers";

const uuid = (n: number) => `${String(n).padStart(8, "0")}-0000-4000-8000-000000000000`;
export const FW = uuid(1);
export const NODE = uuid(2);
export const REQ = uuid(3);
export const EV = uuid(4);
export const EV2 = uuid(5);
export const DRAFT = uuid(6);
export const CLAIM = uuid(7);
export const CONFLICT = uuid(8);
export const SERIES = [uuid(21), uuid(22)] as const;
export const UNIT = uuid(9);
export const OTHER = uuid(99);
export const KEY = "DEMO:1";

export const as = (role: string, scope_kind = "tenant", scope_id = ""): SessionInfo => ({
  ...SESSION,
  roles: [{ role, scope_kind, scope_id }],
});
export const ok = (json: unknown) => ({ status: 200, json });
export const sessionOf = (info: SessionInfo) => ({ "GET /auth/session": ok(info) });

export const FRAMEWORKS = [
  {
    id: FW,
    code: "DEMO",
    versions: [
      { version_no: 1, status: "published", name_ar: "إطار تجريبي" },
      { version_no: 2, status: "published", name_ar: "إطار تجريبي" },
    ],
  },
  { id: OTHER, code: "NEW", versions: [{ version_no: 1, status: "draft", name_ar: "إطار لم يُنشر" }] },
];
export const NODES: ReadinessNode[] = [
  {
    node_id: NODE,
    code: "1.2",
    title_ar: "إدارة الخدمات",
    criterion_key: KEY,
    scope: "criterion",
    locked_periods: [],
    requirements: [{ requirement_id: REQ, description_ar: "سياسة معتمدة", type: "document" }],
  },
];
export const UNITS = { units: [{ id: UNIT, name_ar: "إدارة الخدمات المشتركة" }] };
/** ما تطلبه كل شاشة من قوائم. */
export const LISTS = {
  "GET /frameworks": ok(FRAMEWORKS),
  "GET /evidence/readiness": ok({ nodes: NODES }),
  "GET /org/units": ok(UNITS),
  "GET /drafts": ok({ total: 0, limit: 20, offset: 0, items: [] }),
};

export function evidence(over: Partial<EvidenceDetail> = {}, doc: Partial<EvidenceDetail["evidence"]> = {}): EvidenceDetail {
  return {
    evidence: {
      id: EV,
      subcriterion_id: NODE,
      requirement_id: REQ,
      kind: "file",
      title_ar: "سياسة الخدمات",
      description_ar: "وصف الملف",
      file: { sha256: "ab".repeat(32), media_type: "application/pdf", size_bytes: 10, original_name: "policy.pdf" },
      evidence_date: "2026-03-01",
      status: "approved",
      submitted_by: "***",
      rejection_reason_ar: null,
      replaces_id: null,
      superseded_by: null,
      parent_evidence_id: null,
      ...doc,
    },
    criterion_key: KEY,
    counted: true,
    suspended: false,
    disputed: false,
    not_adopted: false,
    locked: false,
    linked_from_id: null,
    review: [],
    sub_evidence: [],
    kpi_series: null,
    ...over,
  };
}

const source = (n: 0 | 1, raw: string, origin: "kpi_value" | "kpi_baseline" = "kpi_value") => ({
  evidence_item_id: n ? EV2 : EV,
  kpi_series_id: SERIES[n],
  name_ar: "رضا المتعاملين",
  origin,
  raw,
  unit: "percent",
  criterion_key: `DEMO:${n + 1}`,
  standing: true,
});
const kpi = (n: 0 | 1, periods: string[]) => ({
  series_id: SERIES[n],
  name_ar: "رضا المتعاملين",
  unit: "percent",
  formula_ar: n ? null : "الراضون ÷ المستجيبون",
  source_ar: n ? null : "استبيان سنوي",
  frequency: n ? null : "annual",
  owner_unit_id: null,
  periods,
  missing_ar: [],
});
export const conflict = (over: Partial<Conflict> = {}): Conflict => ({
  id: CONFLICT,
  state: "open",
  fact_ar: "رضا المتعاملين",
  names_ar: ["رضا المتعاملين"],
  opened_at: "2026-12-01T08:00:00Z",
  revision: 2,
  message_ar: "رقم «رضا المتعاملين» محل تعارض",
  periods: [
    {
      period: "2025",
      values: [
        { value: "81", unit: "percent", sources: [source(0, "81", "kpi_baseline"), source(0, "81.0")] },
        { value: "88", unit: "percent", sources: [source(1, "88")] },
      ],
    },
  ],
  hidden_sources: 0,
  kpis: [kpi(0, ["2025"]), kpi(1, ["2024", "2025"])],
  differences_ar: [
    {
      field: "frequency",
      label_ar: "دورية القياس",
      values: [
        { series_id: SERIES[0], value: "annual" },
        { series_id: SERIES[1], value: null },
      ],
    },
  ],
  decider: { can_decide: true },
  decision: null,
  ...over,
});

export const gap = (n: number, over: Partial<Gap> = {}): Gap => ({
  id: uuid(100 + n),
  type: "missing_evidence",
  severity: "high",
  violation: true,
  obligation: "mandatory",
  node_id: NODE,
  node_code: "1.2",
  criterion_key: KEY,
  requirement_id: REQ,
  period: null,
  subject: null,
  reason: null,
  sources: [],
  evidence_item_ids: [],
  ...over,
});
export const gapRun = (over: Partial<GapRun> = {}): GapRun => ({
  computed_at: "2026-12-01T08:00:00Z",
  stale: false,
  stale_reasons: [],
  stale_scope_ar: null,
  partial: false,
  coverage: { coverage: "0.625" },
  coverage_summary: { message_ar: "البنود المستوفاة كل متطلبات أدلتها: 5 من 8.", uncovered_codes: [] },
  gaps: [gap(1)],
  gap_order: { message_ar: "رُتبت الفجوات بالشدة ثم برمز البند" },
  practice_links: [],
  practice_suggestions: [],
  suspension: null,
  ...over,
});

const TEXT = `العنوان 😀\nبلغ الرضا 81% [[EV:${EV}]]. جملة بلا سند.`;
const at = (part: string) => Array.from(TEXT.slice(0, TEXT.indexOf(part))).length;
const PLACE = {
  framework_id: FW,
  framework_code: "DEMO",
  framework_name_ar: "إطار تجريبي",
  node_id: NODE,
  node_code: "1.2",
  node_title_ar: "إدارة الخدمات",
  criterion_key: KEY,
};
export const draftEntry = (over: Partial<DraftEntry> = {}): DraftEntry => ({
  ...PLACE,
  id: DRAFT,
  status: "awaiting_review",
  document_type: "award_submission",
  revision: 1,
  invalidated: false,
  authored_by_me: false,
  created_at: "2026-12-01T08:00:00Z",
  reviewed_at: null,
  ...over,
});
export const draft = (over: Partial<DraftTrace["draft"]> = {}, view: Partial<DraftTrace> = {}): DraftTrace => ({
  draft: {
    id: DRAFT,
    status: "awaiting_review",
    text_ar: TEXT,
    summary_ar: "ملخص المسودة",
    sentences: [
      { offset: 0, end_offset: at("\nبلغ"), kind: "heading", claim_ids: [], evidence_item_ids: [] },
      { offset: at("بلغ"), end_offset: at(" جملة"), kind: "judgement", claim_ids: [CLAIM], evidence_item_ids: [EV] },
      { offset: at("جملة"), end_offset: Array.from(TEXT).length, kind: "fact", claim_ids: [], evidence_item_ids: [] },
    ],
    reasoning_steps: [{ text_ar: "قيس الرضا باستبيان", refs: [{ kind: "evidence_item", id: EV }] }],
    gate_findings: [],
    requested_by: OTHER,
    created_at: "2026-12-01T08:00:00Z",
    revision: 3,
    flags: [],
    invalidated: null,
    review: null,
    ...over,
  },
  place: PLACE,
  authors: [{ user_id: OTHER, name: "سالم", requested: true, edited: false }],
  decision: { can_decide: true, reason: null },
  claims: [
    {
      id: CLAIM,
      node_code: "1.2",
      criterion_key: KEY,
      requirement_ar: "تقيس الجهة رضا المتعاملين",
      statement_ar: "بلغ الرضا مستواه المستهدف",
      evidence_item_ids: [EV],
      sufficiency_ar: "مؤشر معتمد له قيمة",
      limits_ar: "لا يثبت الأثر",
      assessment_ar: "كاف",
      recommendation_ar: "استمرار القياس",
      proof_degree: "applied",
    },
  ],
  pending: null,
  critique: null,
  flag_reasons: [],
  evidence: [{ id: EV, title_ar: "استبيان الرضا", evidence_date: null }],
  decision_records: [{ id: uuid(70), engine_id: "claim.proof", engine_version: "1.1.0", computed_at: "2026-12-01T08:00:00Z" }],
  ...view,
});

/** يختار الإطار التجريبي بعد وصول القائمة؛ في شاشة الأدلة قائمتان: المرشح ثم نموذج الرفع. */
export async function pickFramework(user: UserEvent, index = 0) {
  await screen.findAllByRole("option", { name: "إطار تجريبي" });
  await user.selectOptions(screen.getAllByLabelText("الإطار")[index] as HTMLElement, FW);
}
