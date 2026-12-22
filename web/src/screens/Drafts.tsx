/**
 * المسودات (``/reports``، T-111): طلب مسودة لبند، أو فتح مسودة (``?draft=``). لا قائمة مسودات في الـ API،
 * فالرابط هو طريق المراجع إلى المسودة. تشغيل فجوات قديم يُنبَّه إليه ولا يمنع الطلب (Q-312).
 */
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { FrameworkSelect, NodeSelect, Select, useFrameworks } from "../components/pickers";
import { Field, Link } from "../components/ui";
import { AUDIENCES, DOCUMENT_TYPES, SITUATIONS } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { can } from "../permissions";
import { DraftItem } from "./DraftItem";

const UUID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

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
          options={Object.entries(DOCUMENT_TYPES).map(([key, d]) => [key, d.label])} />
        {document?.audience ? null : (
          <Select label="القارئ" value={audience} onChange={setAudience} empty="اختر القارئ" required
            options={Object.entries(AUDIENCES)} />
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

function OpenForm() {
  const [id, setId] = useState("");
  const clean = id.trim();
  return (
    <form aria-labelledby="open-title" className="panel"
      onSubmit={(e) => {
        e.preventDefault();
        navigate(withQuery("/reports", { draft: clean }));
      }}>
      <h2 id="open-title">فتح مسودة</h2>
      <Field label="معرّف المسودة" value={id} onChange={(e) => setId(e.target.value)} maxLength={60} latin
        hint="يظهر في صفحة المسودة. يرسله من طلبها إلى المراجع، أو يرسل رابط الصفحة." />
      <button type="submit" disabled={!UUID.test(clean)}>
        فتح
      </button>
    </form>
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
      {can(info, "draft.request") ? <RequestForm info={info} /> : null}
      <OpenForm />
    </>
  );
}
