/** الأطر ونسخها وتحريرها ونشرها (C3). */
import { request } from "./client";

export interface VersionSummary {
  id: string;
  version_no: number;
  status: string;
  name_ar: string;
  origin: string;
  published_at: string | null;
}

export interface WeightSource {
  reference_id: string;
  edition: string;
  page: number;
}

export interface FrameworkNode {
  id: string;
  code: string;
  title_ar: string;
  title_en: string | null;
  kind: string;
  parent_id: string | null;
  parent_code: string | null;
  ordinal: number;
  weight: string | null;
  weight_source: WeightSource | null;
  results_periods_required: string[];
  evidence_requirements: { id: string; description_ar: string; type: string }[];
  clause_ref: string | null;
  intent_ar: string | null;
  obligation: string | null;
  llm_assisted: boolean;
  review_status: string;
}

export interface VersionView {
  framework: { id: string; code: string; framework_type: string };
  version: VersionSummary;
  nodes: FrameworkNode[];
  references: { reference_id: string; edition: string | null; title_ar?: string; applicability_ar?: string | null; warnings: { message_ar: string }[] }[];
  review_pending: number;
  publish_issues: { code: string; message: string }[];
  /** هل للقارئ نشر هذه النسخة، ولماذا لا: ``published`` أو ``no_grant`` أو ``editor``. */
  publishing: { allowed: boolean; reason: string | null };
}

export interface Change {
  fields: string[];
  from: Record<string, unknown>;
  to: Record<string, unknown>;
}

type Outline = Pick<FrameworkNode, "code" | "title_ar">;

export interface VersionDiff {
  added: Outline[];
  removed: Outline[];
  changed: ({ code: string } & Change)[];
  rubric_changed: boolean;
  renamed: Record<string, { from: string | null; to: string | null }>;
}

export type NodeBody = Record<string, string | string[]>;

const at = (id: string, no: number) => `/frameworks/${id}/versions/${no}`;

export const frameworks = {
  version: (id: string, no: number) => request<VersionView>("GET", at(id, no)),
  criterion: (id: string, no: number, code: string) =>
    request<{ nodes: FrameworkNode[] }>("GET", `${at(id, no)}/criteria/${encodeURIComponent(code)}`),
  diff: (id: string, from: number, to: number) =>
    request<VersionDiff>("GET", `/frameworks/${id}/diff?from=${from}&to=${to}`),
  /** بنود معيار أيزو المنشور في نطاق القارئ: الرقم والعنوان. */
  clauses: async (id: string) =>
    (await request<{ clauses: { code: string; title_ar: string }[] }>("GET", `/frameworks/${id}/clause-statuses`)).clauses,
  newVersion: (id: string) => request<VersionSummary>("POST", `/frameworks/${id}/versions`),
  importFile: (file: File) =>
    request<{ framework_id: string; version: VersionSummary; nodes: number; ignored_sheets: string[] }>("POST", "/frameworks/import", file),
  addNode: (id: string, body: NodeBody) => request<FrameworkNode>("POST", `/frameworks/${id}/criteria`, body),
  updateNode: (node: string, body: NodeBody) => request<FrameworkNode>("PATCH", `/criteria/${node}`, body),
  deleteNode: (node: string) => request<unknown>("DELETE", `/criteria/${node}`),
  reviewNode: (node: string) => request<FrameworkNode>("POST", `/criteria/${node}/review`),
  publish: (id: string, no: number) => request<VersionSummary>("POST", `/frameworks/${id}/publish`, { version_no: no }),
};
