/** الاستوديو (C22، DS-03.R008، DS-09.R001): المسودة كما يعيدها الخادم، وكل خطوة عليها بمسارها. */
import { withQuery } from "../nav";
import { request } from "./client";
import type { BuildDetail } from "./cockpit";

export interface CharterText {
  persona_ar: string;
  steps_ar: string[];
  constraints_ar: string[];
  failure_criteria_ar: string[];
  subtasks: string[];
}

export interface Charter {
  goal_ar: string;
  domain: string;
  domain_name_ar: string;
  persona_ar: string;
  steps_ar: string[];
  constraints_ar: string[];
  failure_criteria_ar: string[];
  subtasks: { id: string; title_ar: string }[];
  dimensions: { id: string; title_ar: string; rule_ar: string }[];
  questions: { id: string; text_ar: string; options: { id: string; label_ar: string; recommended: boolean }[]; answer: string | null }[];
  /** نص كتبه نموذج وقبله إنسان. */
  llm_assisted: boolean;
}

export interface Member {
  key: string;
  name_ar: string;
  goal_ar: string;
  skills: string[];
  unit: { id: string; code: string; name_ar: string } | null;
  invocation_reason: { text_ar: string };
  autonomy: { level: string; label_ar: string };
  supervisor_user_id: string;
}

export interface SpecField {
  title_ar: string;
  state: "recorded" | "entered" | "vacant" | "missing";
  items: { text_ar: string; basis: "recorded" | "entered" }[];
}

export interface Spec {
  step_no: number;
  baseline_version: number;
  fields: Record<string, SpecField>;
  stale_reasons: { code: string; message_ar: string }[];
  missing: string[];
}

export interface Proposal {
  id: string;
  status: "queued" | "pending_review" | "failed" | "accepted" | "rejected";
  text: CharterText | null;
  code: string | null;
  /** حال انتظار النموذج المتوقف؛ يغيبان حين لا انتظار. */
  message_ar?: string | null;
  retry_at?: string | null;
}

export interface Build extends Omit<BuildDetail, "charter" | "members"> {
  id: string;
  source: string;
  status: string;
  revision: number;
  seal: string | null;
  updated_at: string;
  charter: Charter;
  members: Member[];
  deferred: { unit_code: string | null; criterion_codes: string[] }[];
  proposal: Proposal | null;
  approvals: { kind: string; decision: string; reason: string | null; decided_at: string }[];
  spec?: Spec;
  study?: { change_ar: string; status: string; from_agent_id: string | null };
}

export interface Domain {
  id: string;
  name_ar: string;
  has_team: boolean;
  skills: string[];
  subtasks: { id: string; title_ar: string }[];
  specialists: { key: string; name_ar: string; goal_ar: string }[];
}

export interface StudioReference {
  domains: Domain[];
  case_decisions: { id: string; rule_ar: string; recommended: boolean }[];
}

/** معرّف واسم عرض وحدهما، لمن تُقبل موافقته على عضو في هذه الوحدة. */
export interface Person {
  id: string;
  name_ar: string;
}

export type NewBuild =
  | { source: "goal"; goal_ar: string; supervisor_user_id: string; domain?: string }
  | { source: "institutional_advisor"; framework_id: string; supervisor_user_id: string; specialists: string[] }
  | { source: "agent_spec"; decision_id: string; domain: string };

export interface BuildChange {
  answers?: Record<string, string>;
  adopt_recommended?: boolean;
  decisions?: Record<string, string>;
  members?: { key: string; supervisor_user_id: string }[];
  spec?: Record<string, string | string[]>;
}

const at = (id: string, step = "") => `/studio/builds/${id}${step}`;

export const studio = {
  reference: () => request<StudioReference>("GET", "/studio/reference"),
  supervisors: (unit: string | null) =>
    request<{ items: Person[] }>("GET", withQuery("/studio/supervisors", { unit_id: unit })),
  builds: () => request<Build[]>("GET", "/studio/builds"),
  build: (id: string) => request<Build>("GET", at(id)),
  create: (body: NewBuild) => request<Build>("POST", "/studio/builds", body),
  change: (id: string, body: BuildChange) => request<Build>("PATCH", at(id), body),
  dryRun: (id: string) => request<Build>("POST", at(id, "/dry-run")),
  submit: (id: string) => request<Build>("POST", at(id, "/submit")),
  deploy: (id: string) => request<Build>("POST", at(id, "/deploy")),
  propose: (id: string) => request<Build>("POST", at(id, "/proposal")),
  decideProposal: (id: string, body: { accept: boolean; proposal_id: string; text?: CharterText }) =>
    request<Build>("POST", at(id, "/proposal/decision"), body),
};
