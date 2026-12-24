/** البحث والتطوير (C24، DS-09.R007، DS-09.R010): الدراسات كما أعادها الخادم، ومسودة المصنع منها. */
import { withQuery } from "../nav";
import { request } from "./client";
import type { BuildDetail } from "./cockpit";

export type StudyStatus = "open" | "passed" | "dropped" | "closed";
export type Signal = "drift" | "framework_change" | "bottleneck" | "peer";

export interface Assessment {
  number: number;
  verdict: string;
  reason_ar: string | null;
  note_ar: string | null;
  months: number | string;
  proof: { decision_record_id: string; engine_id: string };
  mine: boolean;
  assessed_at: string;
}

export interface Study {
  id: string;
  signal: Signal;
  title_ar: string;
  status: StudyStatus;
  agent_id: string | null;
  unit_id: string | null;
  still_observed: boolean;
  figures: { value: string | null; threshold: string; reason: string | null };
  peer_hidden: boolean;
  records: string[];
  proof: { decision_record_id: string; engine_id: string };
  opened_at: string;
  assessments: Assessment[];
  closed: { reason_ar: string; closed_at: string; mine: boolean } | null;
  /** ``id`` بلا قيمة لمن لا يقرأ المصنع. */
  build: { status: string; id: string | null } | null;
}

export interface BuildRequest {
  change_ar: string;
  supervisor_user_id?: string;
  goal_ar?: string;
  domain?: string;
}

export interface StudyBuild extends BuildDetail {
  id: string;
  status: string;
  created_by: string;
  study?: { change_ar: string; status: string };
}

export interface StudioReference {
  domains: { id: string; name_ar: string }[];
  case_decisions: { id: string; rule_ar: string; recommended: boolean }[];
}

const build = (id: string) => `/studio/builds/${id}`;

export const rnd = {
  studies: (status: string) => request<{ items: Study[] }>("GET", withQuery("/rnd/studies", { status })),
  requestBuild: (study: string, body: BuildRequest) => request<StudyBuild>("POST", `/rnd/studies/${study}/build`, body),
  close: (study: string, reason_ar: string) => request<Study>("POST", `/rnd/studies/${study}/closure`, { reason_ar }),
  reference: () => request<StudioReference>("GET", "/studio/reference"),
  build: (id: string) => request<StudyBuild>("GET", build(id)),
  dryRun: (id: string) => request<StudyBuild>("POST", `${build(id)}/dry-run`),
  decideCases: (id: string, decisions: Record<string, string>) =>
    request<StudyBuild>("PATCH", build(id), { decisions }),
  submit: (id: string) => request<StudyBuild>("POST", `${build(id)}/submit`),
};
