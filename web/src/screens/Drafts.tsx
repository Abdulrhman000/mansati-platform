/**
 * المسودات (``/reports``، T-111، T-117): قائمة ما في نطاق القارئ بمرشح الحالة، وطلب مسودة لبند،
 * ومسودة واحدة (``?draft=``). تشغيل فجوات قديم يُنبَّه إليه ولا يمنع الطلب (Q-312).
 */
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { FrameworkSelect, NodeSelect, Pager, Select, useFrameworks } from "../components/pickers";
import { Latin, Link } from "../components/ui";
import { AUDIENCES, DOCUMENT_TYPES, DRAFTED_TYPES, DRAFT_STATUS, SITUATIONS, labelOf } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { can } from "../permissions";
import { formatDateTime } from "../strings";
import { AuditReport } from "./AuditReport";
import { DraftItem } from "./DraftItem";
import { DraftsExport } from "./Exports";

function RequestForm({ info }: { info: SessionInfo }) {
  const query = useQuery();
  const frameworks = useFrameworks(info);
  const [framework, setFramework] = useState(query.get("framework") ?? "");
  const [node, setNode] = useState(query.get("node") ?? "");
  const [type, setType] = useState("award_submission");
  const [audience, setAudience] = useState("");
  const [situation, setSituation] = useState("");
  const [excluded, setExcluded] = useState<{ id: string; reasons: string[] } | null>(null);
  const chosen = framework !== "";
  const readiness = useLoad(useCallback(() => excellence.readiness(framework), [framework]), chosen);
  const gaps = useLoad(useCallback(() => excellence.gaps(framework), [framework]), chosen);
  const { busy, run, outcome } = useAction();
  const nodes = (readiness.data?.nodes ?? []).filter((n) => can(info, "draft.request", n.criterion_key));
  const document = DOCUMENT_TYPES[type];
  const ready =
    nodes.some((n) => n.node_id === node) && (document?.audience || audience) && (document?.situation || situation);

  const send = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const made = await excellence.requestDraft({
        subcriterion_id: node,
        document_type: type,
        ...(document?.audience ? {} : { audience_level: audience }),
        ...(document?.situation ? {} : { situation }),
      });
      const { id } = made.draft;
      if (made.excluded_evidence.length === 0) {
        navigate(withQuery("/reports", { draft: id }));
        return null;
      }
      setExcluded({ id, reasons: made.excluded_evidence.map((e) => e.message_ar) });
      return "طُلبت المسودة، واستُبعد بعض أدلة البند.";
    });
  };

  return (
    <form onSubmit={send} aria-labelledby="request-title" className="panel">
      <h2 id="request-title">طلب مسودة</h2>
      <p>تُكتب المسودة من أدلة البند المعتمدة المحتسبة وحدها، ولا تصير نهائية إلا باعتماد إنسان.</p>
      <FrameworkSelect of={frameworks} value={framework} onChange={(id) => { setFramework(id); setNode(""); }} />
      {gaps.data?.stale ? (
        <div role="note" className="alert info">
          <p>حساب الفجوات لهذا الإطار قديم، وقد لا تعكس المسودة الحال الآن:</p>
          <ul>
            {gaps.data.stale_reasons.map((r) => (
              <li key={r.code}>{r.message_ar}</li>
            ))}
          </ul>
          <Link to={withQuery("/gaps", { framework })}>افتح الفجوات لإعادة الحساب</Link>
        </div>
      ) : null}
      {chosen ? (
        <Loadable of={readiness}>
          {() =>
            nodes.length === 0 ? (
              <p>لا بند في نطاقك تُطلب له مسودة في هذا الإطار.</p>
            ) : (
              <NodeSelect nodes={nodes} value={node} onChange={setNode} />
            )
          }
        </Loadable>
      ) : null}
      <div className="filters">
        <Select label="نوع المستند" value={type} onChange={setType}
          options={DRAFTED_TYPES.map((key) => [key, DOCUMENT_TYPES[key]?.label ?? key])} />
        {document?.audience ? null : (
          <Select label="القارئ" value={audience} onChange={setAudience} empty="اختر القارئ" required
            options={Object.entries(AUDIENCES).filter(([key]) => key !== "customer")} />
        )}
        {document?.situation ? null : (
          <Select label="الموقف" value={situation} onChange={setSituation} empty="اختر الموقف" required
            options={Object.entries(SITUATIONS)} />
        )}
      </div>
      <button type="submit" disabled={busy || !ready}>
        طلب المسودة
      </button>
      {outcome}
      {excluded ? (
        <>
          <ul>
            {excluded.reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
          <Link to={withQuery("/reports", { draft: excluded.id })}>افتح المسودة</Link>
        </>
      ) : null}
    </form>
  );
}

function DraftList() {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const page = useLoad(useCallback(() => excellence.drafts(status, offset), [status, offset]));
  return (
    <section aria-labelledby="list-title">
      <h2 id="list-title">المسودات في نطاقك</h2>
      <Select label="الحالة" value={status} empty="كل الحالات" options={Object.entries(DRAFT_STATUS)}
        onChange={(value) => { setStatus(value); setOffset(0); }} />
      <Loadable of={page}>
        {({ items, total, limit }) =>
          total === 0 ? (
            <p>لا مسودات بهذا الوصف في نطاقك.</p>
          ) : (
            <>
              <div className="scroll">
                <table>
                  <caption>
                    عدد المسودات: <Latin>{total}</Latin>
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">البند</th>
                      <th scope="col">الإطار</th>
                      <th scope="col">نوع المستند</th>
                      <th scope="col">الحالة</th>
                      <th scope="col">طُلبت في</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((d) => (
                      <tr key={d.id}>
                        <th scope="row">
                          <Link to={withQuery("/reports", { draft: d.id })}>
                            <Latin>{d.node_code}</Latin> · <bdi>{d.node_title_ar}</bdi>
                          </Link>
                        </th>
                        <td>
                          <bdi>{d.framework_name_ar}</bdi>
                        </td>
                        <td>{DOCUMENT_TYPES[d.document_type]?.label ?? d.document_type}</td>
                        <td>
                          {labelOf(DRAFT_STATUS, d.status)}
                          {d.invalidated ? "، وأبطلها تغيير السوق" : ""}
                          {d.authored_by_me && d.status === "awaiting_review" ? "، ويراجعها غيرك" : ""}
                        </td>
                        <td>
                          <bdi>{formatDateTime(d.created_at)}</bdi>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager total={total} limit={limit} offset={offset} onMove={setOffset} />
            </>
          )
        }
      </Loadable>
    </section>
  );
}

export function Drafts({ info }: { info: SessionInfo }) {
  const draft = useQuery().get("draft");
  if (!can(info, "draft.read"))
    return (
      <>
        <h1>المسودات والتقارير</h1>
        <p>المسودات لمالك المعيار والمراجع، كل في نطاقه. دورك الحالي لا يشملها.</p>
      </>
    );
  if (draft) return <DraftItem key={draft} id={draft} info={info} />;
  return (
    <>
      <h1>المسودات والتقارير</h1>
      <DraftList />
      {can(info, "draft.request") ? <RequestForm info={info} /> : null}
      <DraftsExport info={info} />
      <AuditReport info={info} />
    </>
  );
}
