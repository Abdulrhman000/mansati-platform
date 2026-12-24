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

export const zb = {
  review: () => request<Review>("GET", "/zb/rulesets/review"),
  importTool: (file: File, base: string | null) =>
    request<{ version: number }>("POST", withQuery("/zb/import-tool", { base_sha256: base }), file),
  approve: (body: { version: number; content_sha256: string; import_no: number | null }) =>
    request<{ version: number }>("POST", "/zb/rulesets/approve", body),
  platform: () => request<PlatformNotice>("GET", "/zb/rulesets/platform"),
  adopt: (body: { platform_version: number; base_sha256: string | null; take: string[]; replace_draft: boolean }) =>
    request<Adopted>("POST", "/zb/rulesets/platform", body),
};
