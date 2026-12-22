/** بنود إطار شجرةً بنصها: العنوان والنية والوزن بمصدره والمتطلبات. */
import type { ReactNode } from "react";
import type { FrameworkNode } from "../api/frameworks";
import { EVIDENCE_KIND, NODE_KINDS, OBLIGATIONS, labelOf } from "../labels";
import { Latin } from "./ui";

function Facts({ node, iso }: { node: FrameworkNode; iso: boolean }) {
  const { weight_source: source } = node;
  const rows: [string, ReactNode][] = [];
  if (node.title_en) rows.push(["العنوان بالإنجليزية", <Latin key="en">{node.title_en}</Latin>]);
  if (node.clause_ref) rows.push(["رقم البند في المصدر", <Latin key="clause">{node.clause_ref}</Latin>]);
  // حقل النية في معايير أيزو إرشاد من المنصة بصياغتها؛ نص المواصفة لا يُسجل ولا يُعرض.
  if (node.intent_ar) rows.push([iso ? "إرشاد المنصة" : "نية المعيار", <bdi key="intent">{node.intent_ar}</bdi>]);
  if (node.obligation) rows.push(["الإلزام", labelOf(OBLIGATIONS, node.obligation)]);
  if (node.weight !== null)
    rows.push(["الوزن", <>
      <Latin>{node.weight}</Latin>
      {source ? <>، من المرجع <Latin>{source.reference_id}</Latin> طبعة <bdi>{source.edition}</bdi> صفحة <Latin>{source.page}</Latin></> : "، بلا مصدر مسجل"}
    </>]);
  if (node.results_periods_required.length)
    rows.push(["فترات النتائج", <Latin key="periods">{node.results_periods_required.join(", ")}</Latin>]);
  return rows.length ? (
    <dl className="facts">
      {rows.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
    </dl>
  ) : null;
}

export function NodeTree({ nodes, iso, extra }: {
  nodes: FrameworkNode[];
  iso: boolean;
  /** إجراءات البند لمن يحرر المسودة. */
  extra?: ((node: FrameworkNode) => ReactNode) | undefined;
}) {
  const known = new Set(nodes.map((n) => n.id));
  const under = (parent: string | null) =>
    nodes.filter((n) => (n.parent_id && known.has(n.parent_id) ? n.parent_id : null) === parent);
  const branch = (node: FrameworkNode) => (
    <li key={node.id}>
      <details>
        <summary>
          <Latin>{node.code}</Latin> <bdi>{node.title_ar}</bdi> ({labelOf(NODE_KINDS, node.kind)})
          {node.review_status === "pending" ? <> <span className="tag medium">اقترحه نموذج، ينتظر المراجعة</span></> : null}
        </summary>
        <Facts node={node} iso={iso} />
        {node.evidence_requirements.length ? (
          <ul aria-label={`متطلبات أدلة ${node.code}`}>
            {node.evidence_requirements.map((e) => <li key={e.id}><bdi>{e.description_ar}</bdi> ({labelOf(EVIDENCE_KINDS, e.type)})</li>)}
          </ul>
        ) : null}
        {extra?.(node)}
        {list(node.id)}
      </details>
    </li>
  );
  const list = (parent: string | null): ReactNode => {
    const rows = under(parent);
    return rows.length ? <ul>{rows.map(branch)}</ul> : null;
  };
  return list(null) ?? <p>لا بنود في هذه النسخة بعد.</p>;
}

const EVIDENCE_KINDS = { ...EVIDENCE_KIND, document: "وثيقة" };
