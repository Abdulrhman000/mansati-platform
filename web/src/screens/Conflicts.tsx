/**
 * تعارض أرقام المؤشرات (T-116-cont؛ Q-298، Q-307): مؤشر واحد بقيمتين معتمدتين يتجمد حتى يقرر إنسان:
 * المؤشر نفسه فتُعتمد سلسلة واحدة بتعريفها ومالكها، أو مؤشران مختلفان فيُعاد التسمية. الشاشة لا ترجّح
 * رقماً ولا تقترحه، وتذكر قبل التأكيد ما سيخرج من الاحتساب.
 */
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { Conflict, ConflictDecision, ConflictKpi } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { EvidenceLink, Pager, Select, TextArea, useUnits } from "../components/pickers";
import { Field, Latin, Link, Status } from "../components/ui";
import { FREQUENCIES, KPI_UNITS, labelOf } from "../labels";
import { withQuery } from "../nav";
import { formatDateTime } from "../strings";

const OUTCOMES = { merge: "المؤشر نفسه: اعتُمد رقم واحد", rename: "مؤشران مختلفان: أُعيدت التسمية" };

function shown(value: unknown): string {
  if (value === null || value === undefined) return "غير مسجل";
  if (Array.isArray(value)) return value.join("، ") || "لا شيء";
  if (typeof value === "object") return Object.values(value).join(" · ");
  const text = String(value);
  return KPI_UNITS[text] ?? FREQUENCIES[text] ?? text;
}

/**
 * رقم المصدر في هذه الصفحة: المختلفان يحملان الاسم نفسه عادة، فالاسم وحده لا يدل على أي رقم يُعتمد.
 * الرقم نفسه في جدول القيم وجدول الفروق وقائمة الاختيار.
 */
const sourceLabel = (conflict: Conflict, series: string) =>
  `المصدر ${conflict.kpis.findIndex((k) => k.series_id === series) + 1}`;
const seriesName = (conflict: Conflict, k: ConflictKpi) => `${sourceLabel(conflict, k.series_id)}: ${k.name_ar}`;

/** قيمة السلسلة لكل فترة مختلف عليها كما وردت فيها؛ القيمة قبل خط الأساس. */
function valuesOf(conflict: Conflict, series: string) {
  return conflict.periods.flatMap(({ period, values }) => {
    const own = values
      .flatMap((v) => v.sources)
      .filter((s) => s.kpi_series_id === series && s.standing)
      .sort((a, b) => Number(b.origin === "kpi_value") - Number(a.origin === "kpi_value"))[0];
    return own ? [{ period, value: own.raw }] : [];
  });
}

function Merge({ conflict, info, decide, busy }: FormProps) {
  const [adopted, setAdopted] = useState("");
  const [given, setGiven] = useState<Record<string, string>>({});
  const units = useUnits(info);
  const kpi = conflict.kpis.find((k) => k.series_id === adopted);
  const values = valuesOf(conflict, adopted);
  const field = (name: "formula_ar" | "source_ar" | "frequency" | "owner_unit_id") => given[name] ?? kpi?.[name] ?? "";
  const set = (name: string) => (value: string) => setGiven((old) => ({ ...old, [name]: value }));
  const definition = {
    formula_ar: field("formula_ar").trim(),
    source_ar: field("source_ar").trim(),
    frequency: field("frequency"),
    owner_unit_id: field("owner_unit_id"),
  };
  const owner = definition.owner_unit_id;
  const owners = owner && !units.some(([id]) => id === owner) ? [[owner, `المالك المسجل (${owner.slice(0, 8)})`] as [string, string], ...units] : units;
  const dropped = conflict.kpis.filter((k) => k.series_id !== adopted);
  const complete = kpi !== undefined && values.length > 0 && Object.values(definition).every(Boolean);
  return (
    <>
      <Select label="السلسلة المعتمدة" value={adopted} empty="اختر السلسلة" required
        onChange={(id) => { setAdopted(id); setGiven({}); }}
        options={conflict.kpis.map((k) => [
          k.series_id,
          [seriesName(conflict, k), ...valuesOf(conflict, k.series_id).map((v) => `${v.value} في ${v.period}`)].join("، "),
        ])}
        hint="إن كان الرقم الصحيح ليس في أي سلسلة، فارفع سلسلة بديلة بدليلها واعتمدها أولاً." />
      {kpi ? (
        <>
          <p>
            القيم التي ستُعتمد:{" "}
            {values.map((v) => (
              <span key={v.period}>
                <Latin>{v.period}</Latin>: <Latin>{v.value}</Latin>{" "}
              </span>
            ))}
          </p>
          <div role="note" className="alert info">
            <p>بعد التأكيد تبقى السلاسل الأخرى في التاريخ ولا تُحتسب، ومنها هذه الفترات:</p>
            <ul>
              {dropped.map((k) => (
                <li key={k.series_id}>
                  <bdi>{seriesName(conflict, k)}</bdi>: <Latin>{k.periods.join("، ") || "—"}</Latin>
                </li>
              ))}
            </ul>
          </div>
          <TextArea label="معادلة القياس" value={field("formula_ar")} onChange={set("formula_ar")} maxLength={1000}
            required />
          <Field label="مصدر البيانات" value={field("source_ar")} maxLength={300} required
            onChange={(e) => set("source_ar")(e.target.value)} />
          <div className="filters">
            <Select label="دورية القياس" value={field("frequency")} onChange={set("frequency")} empty="اختر الدورية"
              required options={Object.entries(FREQUENCIES)} />
            <Select label="الوحدة المالكة للمؤشر" value={owner} onChange={set("owner_unit_id")} empty="اختر الوحدة"
              required options={owners} />
          </div>
        </>
      ) : null}
      <Reason busy={busy} ready={complete} label="اعتماد هذه السلسلة"
        onDecide={(reason_ar) =>
          decide({ outcome: "merge", revision: conflict.revision, reason_ar, adopted_series_id: adopted, values, definition })
        } />
    </>
  );
}

function Rename({ conflict, decide, busy }: FormProps) {
  const [names, setNames] = useState<Record<string, string>>({});
  const changed = conflict.kpis.flatMap((k) => {
    const name = (names[k.series_id] ?? "").trim();
    return name && name !== k.name_ar ? [{ series_id: k.series_id, name_ar: name }] : [];
  });
  return (
    <>
      <p>اكتب لكل مؤشر اسماً يطابق ما يقيسه. ما تتركه فارغاً يبقى باسمه.</p>
      {conflict.kpis.map((k) => (
        <Field key={k.series_id} label={`الاسم الجديد لـ ${seriesName(conflict, k)}`} value={names[k.series_id] ?? ""}
          maxLength={300} onChange={(e) => setNames((old) => ({ ...old, [k.series_id]: e.target.value }))} />
      ))}
      <Reason busy={busy} ready={changed.length > 0} label="اعتماد التسمية"
        onDecide={(reason_ar) => decide({ outcome: "rename", revision: conflict.revision, reason_ar, names: changed })} />
    </>
  );
}

function Reason({ busy, ready, label, onDecide }: { busy: boolean; ready: boolean; label: string; onDecide: (reason: string) => void }) {
  const [reason, setReason] = useState("");
  return (
    <>
      <TextArea label="سبب القرار" value={reason} onChange={setReason} maxLength={1000} required
        hint="يُحفظ مع القرار ويظهر لمن يرى المصادر كلها." />
      <button type="submit" disabled={busy || !ready || reason.trim().length < 3}
        onClick={(e: FormEvent) => {
          e.preventDefault();
          if (window.confirm("القرار نهائي ولا يُعدَّل بعد حفظه. متابعة؟")) onDecide(reason.trim());
        }}>
        {label}
      </button>
    </>
  );
}

interface FormProps {
  conflict: Conflict;
  info: SessionInfo;
  busy: boolean;
  decide: (body: ConflictDecision) => void;
}

function Decide({ conflict, info, onDecided }: { conflict: Conflict; info: SessionInfo; onDecided: (done: string) => void }) {
  const [outcome, setOutcome] = useState<"merge" | "rename" | null>(null);
  const action = useAction();
  const decide = (body: ConflictDecision) =>
    void action.run(async () => {
      const { opened } = await excellence.decideConflict(conflict.id, body);
      onDecided(opened.length ? "حُفظ القرار، وظهر تعارض جديد بعده في القائمة." : "حُفظ القرار.");
      return null;
    });
  const form = { conflict, info, decide, busy: action.busy };
  return (
    <form aria-labelledby="decide-title" className="panel" onSubmit={(e) => e.preventDefault()}>
      <h2 id="decide-title">القرار</h2>
      <fieldset>
        <legend>هل يقيس المصدران الشيء نفسه؟</legend>
        <label>
          <input type="radio" name="outcome" checked={outcome === "merge"} onChange={() => setOutcome("merge")} /> نعم،
          المؤشر نفسه: يُعتمد رقم واحد
        </label>
        <br />
        <label>
          <input type="radio" name="outcome" checked={outcome === "rename"} onChange={() => setOutcome("rename")} /> لا،
          مؤشران مختلفان: يُعاد التسمية
        </label>
      </fieldset>
      {outcome === "merge" ? <Merge {...form} /> : null}
      {outcome === "rename" ? <Rename {...form} /> : null}
      {action.outcome}
    </form>
  );
}

function Values({ conflict }: { conflict: Conflict }) {
  return (
    <div className="scroll">
      <table>
        <caption>القيم المختلف عليها</caption>
        <thead>
          <tr>
            <th scope="col">الفترة</th>
            <th scope="col">القيمة</th>
            <th scope="col">المؤشر</th>
            <th scope="col">المعيار</th>
            <th scope="col">الدليل</th>
          </tr>
        </thead>
        <tbody>
          {conflict.periods.flatMap(({ period, values }) =>
            values.flatMap((v) =>
              v.sources.map((s) => (
                <tr key={`${period}:${s.kpi_series_id}:${s.origin}`}>
                  <td>
                    <Latin>{period}</Latin>
                  </td>
                  <td>
                    <Latin>{s.raw}</Latin> {labelOf(KPI_UNITS, s.unit)}
                    {s.origin === "kpi_baseline" ? " (خط أساس)" : ""}
                  </td>
                  <td>
                    {conflict.kpis.some((k) => k.series_id === s.kpi_series_id) ? `${sourceLabel(conflict, s.kpi_series_id)}: ` : ""}
                    <bdi>{s.name_ar}</bdi>
                  </td>
                  <td>
                    <Latin>{s.criterion_key}</Latin>
                  </td>
                  <td>
                    <EvidenceLink id={s.evidence_item_id} />
                  </td>
                </tr>
              )),
            ),
          )}
        </tbody>
      </table>
    </div>
  );
}

function Differences({ conflict }: { conflict: Conflict }) {
  if (conflict.differences_ar.length === 0) return <p>لا فرق مسجلاً في تعريف القياس بين المصادر.</p>;
  return (
    <div className="scroll">
      <table>
        <caption>ما يختلف في تعريف القياس</caption>
        <thead>
          <tr>
            <th scope="col">الوجه</th>
            {conflict.kpis.map((k) => (
              <th key={k.series_id} scope="col">
                <bdi>{seriesName(conflict, k)}</bdi>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {conflict.differences_ar.map((d) => (
            <tr key={d.field}>
              <th scope="row">{d.label_ar}</th>
              {conflict.kpis.map((k) => (
                <td key={k.series_id}>
                  <bdi>{shown(d.values.find((v) => v.series_id === k.series_id)?.value)}</bdi>
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Decided({ decision }: { decision: NonNullable<Conflict["decision"]> }) {
  return (
    <section aria-labelledby="decided-title" className="panel">
      <h2 id="decided-title">القرار</h2>
      <p>
        {OUTCOMES[decision.outcome]} · <bdi>{formatDateTime(decision.decided_at)}</bdi>
      </p>
      {decision.complete ? (
        <>
          <p>
            السبب: <bdi>{decision.reason_ar}</bdi>
          </p>
          {decision.adopted_evidence_id ? (
            <p>
              المعتمد: <EvidenceLink id={decision.adopted_evidence_id} />
            </p>
          ) : null}
          {decision.renames?.length ? (
            <ul>
              {decision.renames.map((r) => (
                <li key={r.series_id}>
                  <bdi>{r.old_name_ar}</bdi> صار <bdi>{r.new_name_ar}</bdi>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : (
        <p>نص القرار يظهر لمن يرى المصادر كلها.</p>
      )}
    </section>
  );
}

function ConflictItem({ id, info }: { id: string; info: SessionInfo }) {
  const loaded = useLoad(useCallback(() => excellence.conflict(id), [id]));
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <Loadable of={loaded}>
      {(conflict) => (
        <>
          <h1>
            تعارض في «<bdi>{conflict.fact_ar}</bdi>»
          </h1>
          {notice ? <Status>{notice}</Status> : null}
          <p>{conflict.message_ar}</p>
          <Values conflict={conflict} />
          {conflict.hidden_sources ? (
            <p>
              مصادر خارج نطاقك لا تظهر أرقامها: <Latin>{conflict.hidden_sources}</Latin>
            </p>
          ) : null}
          <Differences conflict={conflict} />
          {conflict.decision ? (
            <Decided decision={conflict.decision} />
          ) : conflict.decider.can_decide ? (
            <Decide conflict={conflict} info={info}
              onDecided={(done) => {
                setNotice(done);
                loaded.reload();
              }} />
          ) : (
            <p>
              لا تملك حسم هذا التعارض: يحسمه مراجع يغطي نطاق المصادر كلها ولم يقدّم أياً من الأرقام. إن كان
              المراجع الوحيد هو من قدّم رقماً، فيلزم تعيين مراجع ثانٍ.
            </p>
          )}
        </>
      )}
    </Loadable>
  );
}

function ConflictList() {
  const [state, setState] = useState("open");
  const [offset, setOffset] = useState(0);
  const page = useLoad(useCallback(() => excellence.conflicts(state, offset), [state, offset]));
  return (
    <>
      <h1>تعارض أرقام المؤشرات</h1>
      <p>مؤشر واحد له قيمتان معتمدتان لا يُستخدم رقمه في التغطية ولا في مسودة حتى يحسمه إنسان.</p>
      <Select label="المعروض" value={state} onChange={(value) => { setState(value); setOffset(0); }}
        options={[["open", "ينتظر القرار"], ["resolved", "المحسوم"], ["all", "الكل"]]} />
      <Loadable of={page}>
        {({ items, total, limit }) =>
          total === 0 ? (
            <p>لا تعارض بهذا الوصف في نطاقك.</p>
          ) : (
            <>
              <ul className="cards">
                {items.map((c) => (
                  <li key={c.id} className="panel">
                    <Link to={withQuery("/evidence", { conflict: c.id })}>
                      <bdi>{c.fact_ar}</bdi>
                    </Link>
                    <p>
                      {c.message_ar} · ظهر في <bdi>{formatDateTime(c.opened_at)}</bdi>
                    </p>
                  </li>
                ))}
              </ul>
              <Pager total={total} limit={limit} offset={offset} onMove={setOffset} />
            </>
          )
        }
      </Loadable>
    </>
  );
}

export function Conflicts({ id, info }: { id: string | null; info: SessionInfo }) {
  return id ? <ConflictItem key={id} id={id} info={info} /> : <ConflictList />;
}
