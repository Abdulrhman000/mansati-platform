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
  | "roi_reference";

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
}

export interface BuildDetail {
  charter: { goal_ar: string };
  members: { key: string; name_ar: string; goal_ar: string; skills: string[]; invocation_reason: { text_ar: string } }[];
  stages: { id: string; name_ar: string; state: string }[];
  dry_run: { total: number; within_targets: boolean; shares_percent: Record<string, string> } | null;
}

/** مسار البت القائم لكل نوع: قرار واحد لعنصر واحد، بصلاحيته وفصل مهامه في الخادم. */
export function decisionOf(kind: WaitingKind, item: Waiting, decision: string, reason: string): [string, unknown] {
  const note = reason ? { note_ar: reason } : {};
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
      return [`/measurement/entries/${item.id}/${decision === "approved" ? "approve" : "reject"}`, note];
    case "roi_reference":
      return [`/measurement/references/${item.id}/${decision === "approved" ? "approve" : "reject"}`, note];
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
  build: (id: string) => request<BuildDetail>("GET", `/studio/builds/${id}`),
};
