/** نسخة قواعد تصفير البيروقراطية (C25): ملف الأداة، وحساب ما فيه، والاعتماد، ونسخة المنصة الأحدث. */
import { withQuery } from "../nav";
import { request } from "./client";

/** قيمة اختلفت، باسمها ونصيها كما يكتبها الخادم. ``null``: لا قيمة. */
export interface Change {
  field: string;
  label_ar: string;
  before_ar: string | null;
  after_ar: string | null;
}

export interface ToolItem {
  area: string;
  sheet: string;
  cell: string;
  label: string;
  value: string | null;
  status: "imported" | "matched" | "not_imported";
  target: string | null;
  target_ar: string | null;
  reason: string | null;
  /** نص يخص نسخة السعودية من الأداة. */
  ksa: boolean;
}

export interface ToolAccount {
  import_no: number;
  imported_at: string;
  /** تغيّرت المسودة بعد هذا الاستيراد. */
  edited_after: boolean;
  tool_version: string | null;
  notice_ar: string;
  items: ToolItem[];
  sheets: { sheet: string; reason: string; ksa: boolean }[];
  reasons: Record<string, string>;
  areas: Record<string, string>;
  counts: Record<ToolItem["status"] | "sheets", number>;
}

export interface InForce {
  version: number;
  approved_at: string | null;
  platform_version: number;
  /** رقم نسخة المنصة استُنتج بأقرب نسخة، لأن القواعد حُفظت قبل تسجيله. */
  inferred: boolean;
}

export interface Review {
  latest: { version: number; status: "draft" | "approved"; content_sha256: string; edited_by_reader: boolean } | null;
  in_force: InForce | null;
  platform_version: number;
  /** عن السارية، أو عن نسخة المنصة إن لم تسرِ نسخة بعد. */
  changes: Change[];
  from_platform: Change[];
  import: ToolAccount | null;
}

export interface Difference {
  field: string;
  label_ar: string;
  state: "update" | "conflict" | "own";
  source_only: boolean;
  changes: Change[];
}

export interface PlatformNotice {
  platform_version: number;
  in_force: InForce | null;
  newer: boolean;
  draft_version: number | null;
  base_sha256: string | null;
  differences: Difference[];
}

export interface Adopted extends Review {
  /** أسماء ما بقي فيه قول الجهة مع أن المنصة غيّرته. */
  kept_ar: string[];
  moved: { phrase: string; before: number; after: number }[];
}

/** رقم بوسمه: مقيس، أو تقدير بثقته، أو ناقص بلا قيمة. */
export interface TaggedFigure {
  value: number | null;
  unit_ar: string;
  basis: "measured" | "estimated" | "missing";
  label_ar: string;
  source_ar?: string;
  method_ar?: string;
  inputs?: Record<string, unknown>;
}

export interface ProcedureStep {
  step_no: number;
  title_ar: string | null;
  step_type_ar: string | null;
  performer_ar?: string;
  /** ``null``: لم تُحصر. */
  documents: { name_ar: string; holder_ar: string | null }[] | null;
  approvals: { approver_ar: string; decides: boolean | null }[] | null;
  data_fields: { name_ar: string; source_ar: string | null }[] | null;
  processing_minutes: TaggedFigure;
  waiting_minutes: TaggedFigure;
  repetitions: TaggedFigure;
}

interface VersionMark {
  version: number;
  status: "draft" | "frozen";
  frozen_at: string | null;
}

export interface ProcedureDoc {
  id: string;
  version: number;
  status: "draft" | "frozen";
  annual_volume: TaggedFigure;
  steps: ProcedureStep[];
  /** تغيّر دليل الإجراء بعد حفظ المسودة. */
  sop_changed: boolean;
  content_sha256: string;
  frozen_at: string | null;
  versions: VersionMark[];
}

export interface ProcedurePage {
  total: number;
  limit: number;
  offset: number;
  items: { id: string; code: string; title_ar: string | null; versions: VersionMark[] }[];
}

export interface Triage {
  baseline_version: number;
  steps: { step_no: number; decision: { id: string; path: string; status: string } | null }[];
}

const procedureAt = (id: string) => `/zb/procedures/${id}`;

export const zb = {
  procedures: (offset: number) =>
    request<ProcedurePage>("GET", withQuery("/zb/procedures", { offset: String(offset) })),
  procedure: (id: string) => request<ProcedureDoc>("GET", procedureAt(id)),
  freeze: (id: string, seen: { version: number; content_sha256: string }) =>
    request<ProcedureDoc>("POST", `${procedureAt(id)}/freeze`, seen),
  triage: (id: string) => request<Triage>("GET", `${procedureAt(id)}/triage`),
  review: () => request<Review>("GET", "/zb/rulesets/review"),
  importTool: (file: File, base: string | null) =>
    request<{ version: number }>("POST", withQuery("/zb/import-tool", { base_sha256: base }), file),
  approve: (body: { version: number; content_sha256: string; import_no: number | null }) =>
    request<{ version: number }>("POST", "/zb/rulesets/approve", body),
  platform: () => request<PlatformNotice>("GET", "/zb/rulesets/platform"),
  adopt: (body: { platform_version: number; base_sha256: string | null; take: string[]; replace_draft: boolean }) =>
    request<Adopted>("POST", "/zb/rulesets/platform", body),
};
