/** التقارير المميزة (C27): القوالب، ودرج إثبات كل تقرير وما ينقصه. الأرقام نصوص كما أرسلها الخادم. */
import { withQuery } from "../nav";
import { request } from "./client";

export interface Template {
  id: string;
  version: number;
  title_ar: string;
  document_type: string;
  sha256: string;
}

export interface Figure {
  ref: string;
  key: string;
  claim_ar: string;
  basis_ar: string;
  value: string;
  unit_ar: string;
  engines: string[];
  decision_records: { id: string; path: string }[];
  evidence_item_ids: string[];
}

/** بطاقة ضُمّت بمرجعها وبصمتها، أو سبب غيابها. */
export interface CardLink {
  kind: string;
  id: string;
  title_ar: string;
  embedded: boolean;
  sha256: string | null;
  card: {
    proposal_ar: string;
    why_ar: string;
    serves_you_ar: string;
    missing: { code: string; message_ar: string }[];
    sources: { decision_record_id: string; evidence_item_ids: string[] };
  } | null;
  reason_ar: string | null;
}

export interface Proof {
  template: Template;
  summary_ar: string;
  summary_figures: string[];
  figures: Figure[];
  missing: { code: string; about_ar: string; reason_ar: string }[];
  recommendations_ar: string[];
  drafts: { draft_id: string; node_code: string; approved_on: string }[];
  cards: CardLink[];
  llm_assisted: boolean;
}

export interface Entry {
  id: string;
  kind_ar: string;
  label_ar: string;
  from: string;
  to: string;
  counts: boolean;
}

export type Body = Record<string, string>;

export const reports = {
  templates: async () => (await request<{ items: Template[] }>("GET", "/reports/templates")).items,
  proof: (id: string, body: Body) => request<Proof>("POST", `/reports/${id}/proof`, body),
  /** القيود المعتمدة التي تُحتسب الآن: لها وحدها شهادة. */
  counted: async () => {
    const items: Entry[] = [];
    for (let total = 1; items.length < total; ) {
      const page = await request<{ total: number; items: Entry[] }>(
        "GET", withQuery("/measurement/entries", { status: "approved", offset: String(items.length) }),
      );
      if (page.items.length === 0) break;
      items.push(...page.items);
      total = page.total;
    }
    return items.filter((e) => e.counts);
  },
};
