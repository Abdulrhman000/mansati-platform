/** الهيكل المؤسسي (C2). */
import { withQuery } from "../nav";
import { request } from "./client";

export interface Unit {
  id: string;
  code: string;
  name_ar: string;
  level: string;
  parent_id: string | null;
  status?: string;
}

export interface Position {
  id: string;
  code: string;
  title_ar: string;
  unit_id: string;
}

export interface Graph {
  units: Unit[];
  positions: Position[];
  people: { id: string; name_ar: string; position_id: string | null }[];
  masked: boolean;
}

export interface Sop {
  id: string;
  code: string;
  title_ar: string;
  unit_id: string;
  /** عدد تعيينات RACI التي تنتظر المراجعة بعد تغيّر في البناء. */
  needs_review: number;
}

export interface Step {
  id: string;
  step_no: number;
  title_ar: string;
  mandate_code: string;
  task_class: string;
  raci: { role: string; position_id: string; position_code: string; needs_review: boolean; review_reason: string | null }[];
}

type Entity = "units" | "positions" | "people" | "links" | "mandates" | "sops" | "steps" | "raci";
export type ImportResult = { raci_marked: number; ignored_sheets: string[] } & Partial<
  Record<Entity, { created: number; updated: number }>
>;

export const organization = {
  graph: (root: string, inactive: boolean) =>
    request<Graph>("GET", withQuery("/org/graph", { root: root || null, include_inactive: inactive ? "true" : null })),
  unit: (id: string) => request<{ mandates: { code: string; text_ar: string }[] }>("GET", `/org/units/${id}`),
  sops: (unit: string, inactive: boolean) =>
    request<Sop[]>("GET", withQuery("/org/sops", { unit: unit || null, include_inactive: inactive ? "true" : null })),
  sop: (id: string) => request<{ code: string; steps: Step[] }>("GET", `/org/sops/${id}`),
  importFile: (file: File, entity: string | null) =>
    request<ImportResult>("POST", withQuery("/org/import", { entity }), file),
};
