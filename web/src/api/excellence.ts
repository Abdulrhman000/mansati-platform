/** واجهات العمل على الإطار: المكتبة، والأدلة وتعارضاتها، والفجوات، والمسودات (C3 إلى C6). */
import type { Change } from "./frameworks";
import { withQuery } from "../nav";
import { request, uploadWithFields } from "./client";

export interface Note {
  code: string;
  message_ar: string;
}

// --- المكتبة والمراجع ---

export interface LibraryResult {
  reference_id: string;
  title_ar: string;
  edition: string;
  edition_status: "current" | "old";
  page: number | string;
  language: string;
  passage: string;
  strength_ar: string;
  applicability: { status: string; message_ar: string | null };
  warnings: Note[];
  note_ar: string | null;
}

export interface LibraryAnswer {
  message_ar: string | null;
  guidance_ar: string;
  results: LibraryResult[];
}

export interface LibraryQuery {
  query: string;
  purpose: string;
  framework_id?: string;
  reference_id?: string;
}

export interface Reference {
  reference_id: string;
  title_ar: string;
  edition: string | null;
  purposes: string[];
}

// --- الأطر والهيكل ---

export interface FrameworkVersion {
  version_no: number;
  status: string;
  name_ar: string;
  /** لمن يقرأ الأطر على الجهة وحده. */
  origin?: string;
  published_at?: string | null;
}

export interface Framework {
  framework_type?: string;
  id: string;
  code: string;
  versions: FrameworkVersion[];
}

/** ما تغيّر في بند واحد بين نسختين منشورتين؛ ``change`` فارغ حين لم يتغير. */
export interface NodeChanges {
  code: string;
  change: Change | null;
}

export interface OrgUnit {
  id: string;
  name_ar: string;
}

export interface ReadinessNode {
  node_id: string;
  code: string;
  title_ar: string;
  criterion_key: string;
  /** ``units``: الأعداد من أدلة وحدات القارئ وحدها. */
  scope: "criterion" | "units";
  /** فترات المعيار المقفلة؛ ``null`` قفل كل الفترات. */
  locked_periods: (string | null)[];
  requirements: { requirement_id: string; description_ar: string; type: string }[];
}

// --- الأدلة ---

export interface ReviewFlag {
  reason: string;
  changed_fields?: string[];
  from_version_no?: number;
  to_version_no?: number;
}

export interface EvidenceDoc {
  id: string;
  subcriterion_id: string;
  requirement_id: string | null;
  kind: "file" | "kpi_series";
  title_ar: string;
  description_ar: string | null;
  file: { sha256: string; media_type: string; size_bytes: number; original_name: string } | null;
  evidence_date: string | null;
  status: string;
  submitted_by: string;
  rejection_reason_ar: string | null;
  replaces_id: string | null;
  superseded_by: string | null;
  parent_evidence_id: string | null;
}

export interface EvidenceEntry {
  evidence: EvidenceDoc;
  criterion_key: string;
  counted: boolean;
  suspended: boolean;
  disputed: boolean;
  not_adopted: boolean;
  locked: boolean;
  linked_from_id: string | null;
  review: ReviewFlag[];
}

export interface Methodology {
  formula_ar: string;
  source_ar: string;
  scope_ar?: string | null;
  sample_ar?: string | null;
  frequency?: string | null;
  owner_unit_id?: string | null;
}

export interface KpiSeries {
  id: string;
  name_ar: string;
  unit: string;
  target: string | null;
  baseline: { period: string; value: string } | null;
  methodology: Methodology | null;
  values: { period: string; value: string; source_evidence_item_id: string }[];
}

export interface EvidenceDetail extends EvidenceEntry {
  sub_evidence: EvidenceEntry[];
  kpi_series: KpiSeries | null;
}

export interface EvidencePage {
  total: number;
  limit: number;
  offset: number;
  items: EvidenceEntry[];
}

export interface UploadResult {
  id: string;
  sub_evidence: { id: string }[];
  rejected_attachments: { name: string; code: string }[];
  attachments_not_extracted: number;
}

// --- تعارض الأرقام ---

export interface ConflictSource {
  evidence_item_id: string;
  kpi_series_id: string;
  name_ar: string;
  origin: "kpi_value" | "kpi_baseline";
  raw: string;
  unit: string;
  criterion_key: string;
  standing: boolean;
}

export interface ConflictKpi {
  series_id: string;
  name_ar: string;
  unit: string;
  formula_ar: string | null;
  source_ar: string | null;
  frequency: string | null;
  owner_unit_id: string | null;
  periods: string[];
  missing_ar: string[];
}

export interface Conflict {
  id: string;
  state: "open" | "resolved";
  fact_ar: string;
  names_ar: string[];
  opened_at: string;
  revision: number;
  message_ar: string;
  periods: { period: string; values: { value: string; unit: string; sources: ConflictSource[] }[] }[];
  hidden_sources: number;
  kpis: ConflictKpi[];
  differences_ar: { field: string; label_ar: string; values: { series_id: string; value: unknown }[] }[];
  decider: { can_decide: boolean };
  decision: {
    outcome: "merge" | "rename";
    decided_at: string;
    complete: boolean;
    reason_ar?: string;
    adopted_evidence_id?: string | null;
    renames?: { series_id: string; old_name_ar: string; new_name_ar: string }[];
  } | null;
}

export type ConflictDecision =
  | {
      outcome: "merge";
      revision: number;
      reason_ar: string;
      adopted_series_id: string;
      values: { period: string; value: string }[];
      definition: Record<string, string>;
    }
  | {
      outcome: "rename";
      revision: number;
      reason_ar: string;
      names: { series_id: string; name_ar: string }[];
    };

// --- الفجوات ---

export interface Gap {
  id: string;
  type: string;
  severity: "high" | "medium" | "low";
  violation: boolean;
  obligation: "mandatory" | "advisory" | null;
  node_id: string | null;
  node_code: string | null;
  criterion_key: string | null;
  requirement_id: string | null;
  period: string | null;
  subject: string | null;
  reason: string | null;
  sources: { kind: string; ref: string }[];
  evidence_item_ids: string[];
  suspended_evidence_ids?: string[];
  /** بند اقترحه النظام لممارسة غير مربوطة؛ يبقى في الحساب حتى يُعاد. */
  suggestion?: { node_code: string } | null;
}

export interface PracticeSuggestion {
  gap_id: string;
  practice: string;
  node_code: string;
  matched_terms: string[];
  matched_links: string[];
  label_ar: string;
}

export interface GapRun {
  computed_at: string;
  stale: boolean;
  stale_reasons: Note[];
  /** جملة ثابتة لمن نطاقه دون الجهة: فحص القِدَم يخص نطاقه. */
  stale_scope_ar: string | null;
  partial: boolean;
  coverage: { coverage: string | null };
  coverage_summary: { message_ar: string; uncovered_codes: string[] };
  gaps: Gap[];
  gap_order: { message_ar: string };
  practice_links: { practice: string; node_code: string }[];
  practice_suggestions: PracticeSuggestion[];
  suspension: {
    message_ar: string;
    hidden: number;
    items: { evidence_id: string; node_code: string; reason: string; conflict_ids: string[] }[];
  } | null;
}

// --- المسودات ---

export interface DraftSentence {
  offset: number;
  end_offset: number;
  kind: "judgement" | "fact" | "heading";
  claim_ids: string[];
  evidence_item_ids: string[];
}

export interface Draft {
  id: string;
  status: string;
  text_ar?: string | null;
  summary_ar?: string | null;
  sentences?: DraftSentence[];
  reasoning_steps?: { text_ar: string; refs: { kind: string; id: string }[] }[];
  gate_findings?: { rule_id: string; severity: "block" | "warn"; message_ar: string; alternative_ar?: string | null }[];
  requested_by: string;
  created_at: string;
  revision: number;
  flags: string[];
  invalidated: { at: string } | null;
  review: { decision: string; notes_ar?: string | null; decided_at: string } | null;
}

export interface Claim {
  id: string;
  node_code: string;
  criterion_key: string;
  requirement_ar: string;
  statement_ar: string;
  evidence_item_ids: string[];
  sufficiency_ar: string;
  limits_ar: string;
  assessment_ar: string;
  recommendation_ar: string;
  proof_degree: string | null;
}

/** إطار المسودة وبندها. */
export interface DraftPlace {
  framework_id: string;
  framework_code: string;
  framework_name_ar: string;
  node_id: string;
  node_code: string;
  node_title_ar: string;
  criterion_key: string;
}

export interface DraftEntry extends DraftPlace {
  id: string;
  status: string;
  document_type: string;
  revision: number;
  invalidated: boolean;
  authored_by_me: boolean;
  created_at: string;
  reviewed_at: string | null;
}

/** ملاحظة على جملة؛ المواضع بمحارف Unicode كمواضع الجمل. */
export interface CritiqueNote {
  field: "text_ar" | "summary_ar";
  offset: number;
  end_offset: number;
  quote_ar: string;
  quote_offset: number;
  kind: string;
  pack_rule_id: string | null;
  comment_ar: string;
  suggestion_ar: string | null;
  suggestion_refused_ar: string | null;
}

/** ملاحظات الناقد التحريري على النسخة الحالية (عقد ``editorial-critique``). */
export interface Critique {
  status: "requested" | "completed" | "failed";
  message_ar: string;
  notes: CritiqueNote[];
  dropped_notes: number;
  retry_at: string | null;
}

export interface DraftView {
  draft: Draft;
  place: DraftPlace;
  authors: { user_id: string; name: string | null; requested: boolean; edited: boolean }[];
  decision: { can_decide: boolean; reason: "author" | "no_grant" | null };
  claims: Claim[];
  pending: { message: string; retry_at: string } | null;
  critique: Critique | null;
  flag_reasons: { evidence_item_id: string; reason: string; message_ar: string }[];
}

export interface DraftTrace extends DraftView {
  evidence: { id: string; title_ar: string; evidence_date: string | null }[];
  decision_records: { id: string; engine_id: string; engine_version: string; computed_at: string }[];
}

export interface DraftRequest {
  subcriterion_id: string;
  document_type: string;
  audience_level?: string;
  situation?: string;
}

/** أقصى صفحة يقبلها الخادم (``evidence.list.max_limit``). */
const SOURCES = 200;
const framework = (id: string) => `/frameworks/${id}`;
const practice = (id: string, kind: string, code: string, node: string) =>
  withQuery(`${framework(id)}/${kind}`, { practice: code, node_code: node });

export const excellence = {
  search: (body: LibraryQuery) => request<LibraryAnswer>("POST", "/library/search", body),
  references: () => request<{ references: Reference[] }>("GET", "/references"),

  frameworks: () => request<Framework[]>("GET", "/frameworks"),
  nodeChanges: (id: string, from: number, to: number) =>
    request<NodeChanges>("GET", `/criteria/${id}/changes?from=${from}&to=${to}`),
  units: () => request<{ units: OrgUnit[] }>("GET", "/org/units"),
  readiness: (id: string) =>
    request<{ nodes: ReadinessNode[] }>("GET", withQuery("/evidence/readiness", { framework_id: id })),

  evidenceList: (query: Record<string, string>) =>
    request<EvidencePage>("GET", withQuery("/evidence", query)),
  /** أحدث المعتمد: صفحة واحدة، والخادم يرتب من الأحدث. */
  approvedEvidence: () =>
    request<EvidencePage>("GET", withQuery("/evidence", { status: "approved", limit: String(SOURCES) })),
  /** المحتسب على إطار كله: ما يصح الإسناد إليه. */
  countedEvidence: async (framework: string) => {
    const items: EvidenceEntry[] = [];
    for (let total = 1; items.length < total; ) {
      const page = await excellence.evidenceList({ framework_id: framework, counted: "1", limit: String(SOURCES), offset: String(items.length) });
      if (page.items.length === 0) break;
      items.push(...page.items);
      total = page.total;
    }
    return items;
  },
  evidence: (id: string) => request<EvidenceDetail>("GET", `/evidence/${id}`),
  upload: (file: File, fields: Record<string, string>) =>
    uploadWithFields<UploadResult>("/evidence", file, fields),
  replace: (id: string, file: File, fields: Record<string, string>) =>
    uploadWithFields<UploadResult>(`/evidence/${id}/replace`, file, fields),
  submit: (id: string) => request<unknown>("POST", `/evidence/${id}/submit`),
  approve: (id: string) => request<unknown>("POST", `/evidence/${id}/approve`),
  reject: (id: string, reason: string) =>
    request<unknown>("POST", `/evidence/${id}/reject`, { reason_ar: reason }),
  link: (id: string, place: Record<string, string>) =>
    request<{ id: string }>("POST", `/evidence/${id}/link`, place),
  lock: (framework_id: string, criterion: string, period: string | null) =>
    request<{ created: boolean }>("POST", "/evidence/locks", { framework_id, criterion, period }),
  releaseLock: (framework_id: string, criterion: string, period: string | null, reason_ar: string) =>
    request<unknown>("POST", "/evidence/locks/release", { framework_id, criterion, period, reason_ar }),
  confirmReview: (id: string) => request<unknown>("POST", `/evidence/${id}/review`),

  createSeries: (body: Record<string, unknown>) =>
    request<{ id: string; evidence_id: string }>("POST", "/kpi-series", body),
  addValues: (id: string, values: { period: string; value: string; source_evidence_item_id: string }[]) =>
    request<{ added: number }>("POST", `/kpi-series/${id}/values`, { values }),
  importValues: (id: string, file: File) => request<{ added: number }>("POST", `/kpi-series/${id}/import`, file),
  setMethodology: (id: string, methodology: Record<string, string>) =>
    request<unknown>("PUT", `/kpi-series/${id}/methodology`, { methodology }),

  conflicts: (state: string, offset: number) =>
    request<{ total: number; limit: number; offset: number; items: Conflict[] }>(
      "GET", withQuery("/evidence/conflicts", { state, offset: String(offset) }),
    ),
  conflict: (id: string) => request<Conflict>("GET", `/evidence/conflicts/${id}`),
  decideConflict: (id: string, body: ConflictDecision) =>
    request<{ conflict: Conflict; opened: string[] }>("POST", `/evidence/conflicts/${id}/decision`, body),

  gaps: (id: string) => request<GapRun>("GET", `${framework(id)}/gaps`),
  runGaps: (id: string) => request<GapRun>("POST", `${framework(id)}/gaps`),
  linkPractice: (id: string, code: string, node: string) =>
    request<unknown>("PUT", practice(id, "practice-links", code, node)),
  unlinkPractice: (id: string, code: string, node: string) =>
    request<undefined>("DELETE", practice(id, "practice-links", code, node)),
  rejectPractice: (id: string, code: string, node: string) =>
    request<unknown>("PUT", practice(id, "practice-rejections", code, node)),

  drafts: (status: string, offset: number, more: Record<string, string> = {}) =>
    request<{ total: number; limit: number; offset: number; items: DraftEntry[] }>(
      "GET", withQuery("/drafts", { status, offset: String(offset), ...more }),
    ),
  /** المعتمد على إطار كله، من الأحدث. */
  approvedDrafts: async (framework: string) => {
    const items: DraftEntry[] = [];
    for (let total = 1; items.length < total; ) {
      const page = await excellence.drafts("approved", items.length, { framework_id: framework, limit: "100" });
      if (page.items.length === 0) break;
      items.push(...page.items);
      total = page.total;
    }
    return items;
  },
  requestDraft: (body: DraftRequest) =>
    request<DraftView & { excluded_evidence: { reason: string; message_ar: string }[] }>("POST", "/drafts", body),
  /** المسار الكامل: المسودة نفسها ومعها عناوين الأدلة وسجلات القرار. */
  draft: (id: string) => request<DraftTrace>("GET", `/drafts/${id}/trace`),
  editDraft: (id: string, body: { text_ar: string; summary_ar?: string; revision: number }) =>
    request<DraftView>("PATCH", `/drafts/${id}/text`, body),
  reviewDraft: (id: string, body: { decision: string; notes_ar?: string; revision: number; without_critique?: true }) =>
    request<DraftView>("POST", `/drafts/${id}/review`, body),
};
