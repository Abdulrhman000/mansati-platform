/** غرفة القيادة وصندوق الاعتماد (C30، T-211). كل رقم كما أعاده الخادم: لا حساب ولا جمع في المتصفح. */
import { withQuery } from "../nav";
import { request } from "./client";

/** قسم لا يقرؤه المستخدم أو لا خدمة له يعود بسببه، لا فارغاً. */
export type Section<T> = ({ available: true; reason_ar: null } & T) | { available: false; reason_ar: string };

export interface Figure {
  key: string;
  label_ar: string;
  value: string | null;
  unit_ar: string;
  basis: "measured" | "estimated" | "count" | "ratio" | "none";
  basis_ar: string;
  reason_ar: string | null;
  entry_ids: string[];
  record: { decision_record_id: string; engine_id: string; computed_at: string } | null;
  evidence_item_ids: string[];
}

export interface FrameworkReadiness {
  framework_id: string;
  name_ar: string;
  computed_at: string | null;
  partial: boolean;
  notes_ar: string[];
  figures: Figure[];
}

export interface Cards {
  period: string;
  from: string;
  to: string;
  open: boolean;
  returns: Section<{
    figures: Figure[];
    not_counted: Record<"pending" | "lapsed" | "partial", string[]>;
    partial: boolean;
    hidden_ar: string | null;
  }>;
  readiness: Section<{ frameworks: FrameworkReadiness[] }>;
}

export interface UnitGap {
  id: string;
  framework_id: string;
  severity: string;
  type: string;
  node_code: string | null;
  decision_record_id: string;
}

export interface AgentSpot {
  id: string;
  code: string;
  name_ar: string;
  status: string;
  maturity_level: string;
  autonomy: { level: string; label_ar: string };
}

export interface MapUnit {
  id: string;
  code: string;
  name_ar: string;
  level: string;
  parent_id: string | null;
  state: string;
  state_ar: string;
  /** ``null``: غير معروفة للقارئ، بخلاف القائمة الفارغة. */
  gaps: UnitGap[] | null;
  agents: AgentSpot[] | null;
  links: { kind: string; unit_id: string }[];
}

export interface UnitMap {
  units: MapUnit[];
  partial: boolean;
  hidden_ar: string | null;
  states: { state: string; label_ar: string }[];
  gaps: Section<{
    runs: { framework_id: string; name_ar: string; computed_at: string; stale: boolean; partial: boolean }[];
    never_run_ar: string[];
    unplaced: number;
  }>;
  agents: Section<{ unplaced: AgentSpot[] }>;
}

export interface Simulation {
  label_ar: string;
  engine_id: string;
  engine_version: string;
  input_hash: string;
  output_hash: string;
}

export interface Reached {
  kind: string;
  code: string;
  name_ar: string;
  direction: "downstream" | "upstream";
  distance: number;
  path: string[];
}

export interface Ripple {
  unit_id: string;
  simulation: Simulation;
  hidden_ar: string | null;
  affected: Reached[];
  records: Reached[];
  amount: null;
  amount_reason_ar: string;
}

export interface ReadinessTrial {
  simulation: Simulation;
  base: { decision_record_id: string; computed_at: string };
  chosen: number;
  already_satisfied: number;
  unchanged_ar: string;
  covered_criteria: { before: number; after: number };
  measured_criteria: number;
  coverage: { before: string | null; after: string | null; reason_ar: string | null };
  nodes: { code: string; satisfied_before: number; satisfied_after: number; requirements: number }[];
}

export type WaitingKind =
  | "evidence"
  | "evidence_conflict"
  | "draft"
  | "proposal"
  | "agent_build"
  | "promotion_request"
  | "agent_notice"
  | "roi_entry"
  | "roi_reference"
  | "series_link"
  | "no_model_statement"
  | "zb_decision"
  | "zb_ruleset"
  | "maturity_policy"
  | "rnd_policy"
  | "register_matrix"
  | "lexicon"
  | "lesson"
  | "persona"
  | "position_link"
  | "position_ending"
  | "reference_review"
  | "framework_draft"
  | "siem_destination";

/** مسودة إعداد بفرقها عما يسري: ``null`` لا قيمة في تلك الجهة. */
export interface SettingDraft {
  version: number;
  content_sha256: string;
  against_ar: string;
  changes: { path: string; before: string | null; after: string | null }[];
}

export interface Certificate {
  sha256: string;
  subject: string;
  expires_at: string;
}

/** وجهة تصدير سجل التدقيق كما ستسري (``GET /audit/siem``). */
export interface LogDestination {
  version: number;
  host: string;
  port: number;
  trust_anchors: Certificate[];
  client_certificate: Certificate | null;
  confirm_close: boolean;
  replay: boolean;
  content_sha256: string;
  enabled?: boolean;
}

export interface Waiting {
  id: string;
  title_ar: string;
  since: string;
  text_ar?: string;
  severity?: string | null;
  role?: "supervisor" | "management";
  agent_id?: string;
  within_targets?: boolean;
  evidence_item_ids?: string[];
  /** مسار خطوة الإجراء، وما يمنع القارئ من اعتماده الآن. */
  path?: string;
  accountable_position_id?: string | null;
  /** أدنى طول لمرجع موافقة صاحب A المكتوبة، من قواعد الفرز المعتمدة. */
  reference_chars?: number | null;
  approval_blocked_ar?: string | null;
  draft?: SettingDraft;
  destination?: LogDestination;
  current?: LogDestination | null;
  position_id?: string;
  link_id?: string;
  reference_id?: string;
  source_url?: string | null;
  framework_id?: string;
  version_no?: number;
}

export interface WaitingGroup {
  kind: WaitingKind;
  title_ar: string;
  available: boolean;
  reason_ar: string | null;
  total: number | null;
  own: number;
  items: Waiting[];
}

export interface Inbox {
  groups: WaitingGroup[];
  shown_per_group: number;
  not_covered_ar: string[];
}

// --- أدلة الأرقام من خدماتها ---

export interface EntryProof {
  id: string;
  kind_ar: string;
  label_ar: string;
  amount: string | null;
  currency: string | null;
  hours_saved: string | null;
  from: string;
  to: string;
  counts: boolean;
  evidence_item_ids: string[];
  decision_record_id: string;
  proof?: { engine_id: string; engine_version: string; input_hash: string; output_hash: string };
}

export interface RecordFigure {
  value: number | string | null;
  reason: string | null;
  reason_ar?: string | null;
  record_ids?: string[];
  studies?: string[];
}

export interface AgentCard {
  window_start: string;
  window_end: string;
  figures: Record<string, RecordFigure>;
}

export interface ProposalDetail {
  action_ar: string;
  evidence_item_ids: string[];
  decision_record_id: string;
  engine_id: string;
  /** البند تغيّر أو حُذف في نسخة إطار نُشرت بعد المقترح. */
  framework_change?: { state: "changed" | "removed"; version_no: number; note_ar: string } | null;
}

export interface ClosedProposal extends ProposalDetail {
  id: string;
  node_code: string | null;
  created_at: string;
}

/** بطاقة إثبات مسار خطوة (C26): السبب والأرقام كما سُجلت، وما لم يُعرض. */
export interface Justification {
  proposal_ar: string;
  why_ar: string;
  reasons: { code: string; text_ar: string }[];
  numbers: { key: string; label_ar: string; value: string; unit_ar: string | null; period: string | null; evidence_item_ids: string[] }[];
  missing: { code: string; message_ar: string }[];
  sources: { decision_record_id: string; evidence_item_ids: string[] };
}

export interface PositionHolder {
  id: string;
  user_name_ar: string;
  starts_on: string;
  ends_on: string | null;
}

export interface Persona {
  id: string;
  /** الشخص في الرسم المؤسسي. */
  entry_id: string;
  preferences:
    | "***"
    | {
        depth: string | null;
        max_lines: number | null;
        red_green_figures: boolean | null;
        comparisons: boolean | null;
        legal_risks: boolean | null;
        delivery_ar: string | null;
        preferred_phrases_ar: string[];
        avoided_phrases_ar: string[];
      };
}

export interface BuildDetail {
  charter: { goal_ar: string; llm_assisted?: boolean };
  members: { key: string; name_ar: string; goal_ar: string; skills: string[]; invocation_reason: { text_ar: string } }[];
  stages: { id: string; name_ar: string; state: string }[];
  dry_run: {
    total: number;
    within_targets: boolean;
    shares_percent: Record<string, string>;
    unresolved?: string[];
    cases?: { id: string; title_ar: string; source: "synthetic" | "historical"; outcome: string; rule_ar: string }[];
  } | null;
}

/** ما يعتمده القارئ هو ما عُرض عليه: رقمه وبصمته، ومسودة تغيرت بعدهما يرفضها الخادم. */
const sealOf = (draft?: { version: number; content_sha256: string }) => ({
  version: draft?.version, content_sha256: draft?.content_sha256,
});

/** مسار البت القائم لكل نوع: قرار واحد لعنصر واحد، بصلاحيته وفصل مهامه في الخادم. */
export function decisionOf(kind: WaitingKind, item: Waiting, decision: string, reason: string): [string, unknown] {
  const note = reason ? { note_ar: reason } : {};
  const because = reason ? { reason_ar: reason } : {};
  const verb = decision === "rejected" ? "reject" : "approve";
  switch (kind) {
    case "proposal":
      return [`/advisor/proposals/${item.id}/decision`, { decision, reason }];
    case "agent_build":
      return [`/studio/builds/${item.id}/${item.role ?? "supervisor"}-decision`, reason ? { decision, reason } : { decision }];
    case "promotion_request":
      return [`/promotion-requests/${item.id}/decision`, reason ? { decision, reason_ar: reason } : { decision }];
    case "agent_notice":
      return [`/agent-notices/${item.id}/decision`, { decision, reason_ar: reason }];
    case "roi_entry":
      return [`/measurement/entries/${item.id}/${verb}`, note];
    case "roi_reference":
      return [`/measurement/references/${item.id}/${verb}`, note];
    case "series_link":
      return [`/measurement/series-links/${item.id}/${verb}`, note];
    case "no_model_statement":
      return [`/measurement/no-model-statements/${item.id}/${verb}`, note];
    case "zb_decision": {
      const position = verb === "approve" && item.accountable_position_id
        ? { accountable_position_id: item.accountable_position_id } : {};
      return [`/zb/decisions/${item.id}/${verb}`, { path: item.path, ...note, ...position }];
    }
    case "maturity_policy":
      return ["/maturity/policy/approve", sealOf(item.draft)];
    case "rnd_policy":
      return ["/rnd/policy/approve", sealOf(item.draft)];
    case "register_matrix":
      return ["/register/matrix/approve", sealOf(item.draft)];
    case "siem_destination":
      return ["/audit/siem/approve", sealOf(item.destination)];
    case "lexicon":
      return [`/org/lexicon/${item.id}/decision`, { decision: verb, ...because }];
    case "lesson":
      return [`/org/lessons/${item.id}/decision`, { decision: verb, ...because }];
    case "persona":
      return [`/org/personas/${item.id}/decision`,
        verb === "approve" ? { decision: verb, approval_source: decision } : { decision: verb, ...because }];
    case "position_link":
      return [`/org/position-links/${item.id}/decision`, { decision: verb, ...note }];
    case "position_ending":
      return [`/org/position-endings/${item.id}/decision`, { decision: verb, ...note }];
    case "reference_review":
      return [`/references/${item.reference_id}/reviews/${item.id}/decision`, reason ? { decision, reason } : { decision }];
    default:
      throw new Error(`يُبت في ${kind} من شاشته`);
  }
}

export const cockpit = {
  cards: (period: string) => request<Cards>("GET", withQuery("/cockpit/cards", { period })),
  map: () => request<UnitMap>("GET", "/cockpit/map"),
  ripple: (unit: string) => request<Ripple>("GET", `/cockpit/what-if/units/${unit}`),
  tryReadiness: (framework_id: string, requirement_ids: string[]) =>
    request<ReadinessTrial>("POST", "/cockpit/what-if/readiness", { framework_id, requirement_ids }),
  inbox: () => request<Inbox>("GET", "/cockpit/inbox"),
  decide: (path: string, body: unknown) => request<unknown>("POST", path, body),
  entry: (id: string) => request<EntryProof>("GET", `/measurement/entries/${id}`),
  agentCard: (id: string) => request<AgentCard>("GET", `/agents/${id}/performance`),
  agentStudies: (id: string) => request<Record<string, unknown>>("GET", `/rnd/agents/${id}/figures`),
  proposal: (id: string) => request<ProposalDetail>("GET", `/advisor/proposals/${id}`),
  closedProposals: (offset: number) =>
    request<{ items: ClosedProposal[]; total: number; limit: number; offset: number }>(
      "GET", withQuery("/advisor/proposals", { status: "closed", limit: "20", offset: String(offset) })),
  /** المراجع يطابق التفاصيل، فالسجل سجل الموظف التنفيذي؛ الأرقام والأسباب واحدة لكل متلق. */
  why: (id: string) =>
    request<Justification>("GET", `/justification-cards/zb-decision/${id}?audience_level=executive_staff`),
  /** قراءة مدقَّقة: اسم المستخدم من قائمة الربط، لا من الصندوق. */
  holders: (position: string, status: "pending" | "approved") =>
    request<{ items: PositionHolder[] }>("GET", withQuery("/org/position-links", { position_id: position, status })),
  personas: () => request<{ items: Persona[] }>("GET", "/org/personas?status=pending"),
  build: (id: string) => request<BuildDetail>("GET", `/studio/builds/${id}`),
};
