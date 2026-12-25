/** البحث والتطوير (C24، DS-09.R007، DS-09.R010): الدراسات كما أعادها الخادم، ومسودة المصنع منها. */
import { withQuery } from "../nav";
import { request } from "./client";
import type { Build } from "./studio";

export type StudyStatus = "open" | "passed" | "dropped" | "closed";
export type Signal = "drift" | "framework_change" | "bottleneck" | "peer";

export interface Assessment {
  number: number;
  verdict: string;
  reason_ar: string | null;
  note_ar: string | null;
  months: number | string;
  currency: string;
  /** حساب المحرك كما سُجل. */
  result: { net_hours: string | null; net_amount: string | null; net_total: string | null; missing: Component[]; estimated: Component[] };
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

export type Component = "time_saved" | "cost_saved" | "sla_gain" | "friction" | "compliance_risk" | "execution_cost";

/** مدخل بقيمته ووحدته وأساسه وأدلته، أو بلا قيمة وبسبب. */
export type Figure =
  | { value: string; unit: string; basis: string; evidence_item_ids: string[] }
  | { value: null; reason_ar: string };

export interface AssessmentBody {
  months: number;
  currency: string;
  figures: Record<Component, Figure>;
  /** ``[]``: رُوجعت الاختصاصات ولا تعارض. وغيابه: لم تُراجع. */
  mandate_conflicts?: string[];
  note_ar?: string;
}

export const rnd = {
  studies: (status: string) => request<{ items: Study[] }>("GET", withQuery("/rnd/studies", { status })),
  requestBuild: (study: string, body: BuildRequest) => request<Build>("POST", `/rnd/studies/${study}/build`, body),
  close: (study: string, reason_ar: string) => request<Study>("POST", `/rnd/studies/${study}/closure`, { reason_ar }),
  assess: (study: string, body: AssessmentBody) => request<Study>("POST", `/rnd/studies/${study}/assessments`, body),
};
