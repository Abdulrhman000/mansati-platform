/**
 * التقارير المميزة (``/premium-reports``، C27، T-207-cont): القوالب، ثم جاهزية التقرير بدرج إثباته وما
 * ينقصه بسببه، ثم ملفه. كل رقم كما أرسله الخادم ويفتح دليله؛ لا حساب في المتصفح.
 */
import { useCallback, useState } from "react";
import type { SubmitEvent } from "react";
import type { SessionInfo } from "../api/identity";
import { reports } from "../api/reports";
import type { Body, CardLink, Figure, Proof, Template } from "../api/reports";
import { Loadable, useAction, useLoad } from "../components/async";
import { saveFile } from "../components/download";
import { EvidenceLink, FrameworkSelect, Select, useFrameworks } from "../components/pickers";
import { Field, Latin, Link, Status } from "../components/ui";
import { AUDIENCES, DOCUMENT_TYPES, SITUATIONS } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { canForTenant } from "../permissions";

const HERE = "/premium-reports";
type Input = "entry_id" | "quarter" | "month" | "from_month" | "to_month" | "framework_id";
/** ما يطلبه كل قالب غير المتلقي؛ قالب ليس هنا يُطلب بلا مدخل، والخادم يرفض ما ينقص. */
const INPUTS: Record<string, readonly Input[]> = {
  "return-certificate": ["entry_id"],
  "quarterly-saving-summary": ["quarter"],
  "monthly-leadership": ["month"],
  "submission-file": ["framework_id"],
  "excellence-evidence-pack": ["framework_id", "from_month", "to_month"],
};
const MONTHS: Partial<Record<Input, string>> = { month: "الشهر", from_month: "من شهر", to_month: "إلى شهر" };
const READERS = Object.entries(AUDIENCES).filter(([key]) => key !== "customer");
/** وسم الدليل داخل نص البطاقة؛ أدلتها تُعرض روابط تحته. */
const MARK = /\s*\[\[EV:[^\]]+\]\]/g;

/** بلا مبلغ في القائمة: الرقم يُعرض مع دليله في الدرج وحده. */
function EntrySelect({ value, onChange }: { value: string; onChange: (id: string) => void }) {
  const counted = useLoad(reports.counted);
  return (
    <Loadable of={counted}>
      {(items) =>
        items.length === 0 ? (
          <p>لا قيد معتمداً يُحتسب الآن في دفتر القياس، فلا شهادة تُصدر.</p>
        ) : (
          <Select label="القيد" value={value} onChange={onChange} empty="اختر القيد" required
            options={items.map((e) => [
              e.id,
              `${e.kind_ar}، ${e.from} إلى ${e.to}، ${e.label_ar} · ${e.id.slice(0, 8)}`,
            ])} />
        )
      }
    </Loadable>
  );
}

function Request({ template, info, onAsk }: { template: Template; info: SessionInfo; onAsk: (body: Body | null) => void }) {
  const frameworks = useFrameworks(info);
  const [values, setValues] = useState<Body>({});
  const inputs = INPUTS[template.id] ?? [];
  const fixed = DOCUMENT_TYPES[template.document_type];
  // مدخل تغيّر يطوي الدرج المعروض: الملف يصدر بما عُرض درجه وحده.
  const set = (name: string) => (value: string) => {
    setValues((old) => ({ ...old, [name]: value }));
    onAsk(null);
  };
  const needed = [...inputs, ...(fixed?.audience ? [] : ["audience_level"]), ...(fixed?.situation ? [] : ["situation"])];
  const submit = (event: SubmitEvent) => {
    event.preventDefault();
    const body: Body = {};
    for (const name of needed) body[name === "quarter" || name === "month" ? "period" : name] = values[name] ?? "";
    onAsk(body);
  };
  return (
    <form onSubmit={submit}>
      {inputs.map((name) => {
        const value = values[name] ?? "";
        if (name === "entry_id") return <EntrySelect key={name} value={value} onChange={set(name)} />;
        if (name === "framework_id") return <FrameworkSelect key={name} of={frameworks} value={value} onChange={set(name)} />;
        const quarter = name === "quarter";
        return (
          <Field key={name} latin required label={quarter ? "الربع" : (MONTHS[name] ?? name)} value={value}
            hint={quarter ? "بصيغة 2026-Q1" : "بصيغة 2026-03"} pattern={quarter ? "[0-9]{4}-Q[1-4]" : "[0-9]{4}-[0-9]{2}"}
            onChange={(e) => set(name)(e.target.value)} />
        );
      })}
      {fixed?.audience ? null : (
        <Select label="المتلقي" value={values.audience_level ?? ""} onChange={set("audience_level")} empty="اختر المتلقي" required options={READERS} />
      )}
      {fixed?.situation ? null : (
        <Select label="الموقف" value={values.situation ?? ""} onChange={set("situation")} empty="اختر الموقف" required options={Object.entries(SITUATIONS)} />
      )}
      <button type="submit" disabled={needed.some((name) => !values[name])}>عرض الجاهزية ودرج الإثبات</button>
    </form>
  );
}

const EvidenceList = ({ ids }: { ids: string[] }) => (
  <ul>{ids.map((id) => <li key={id}><EvidenceLink id={id} /></li>)}</ul>
);

/** الرقم نفسه يفتح مصدره: المحرك، وسجل القرار، والأدلة. */
function Proven({ figure }: { figure: Figure }) {
  return (
    <li>
      <details>
        <summary>
          <bdi>{figure.claim_ar}</bdi>: <strong><Latin>{figure.value}</Latin> <bdi>{figure.unit_ar}</bdi></strong> (<bdi>{figure.basis_ar}</bdi>)
        </summary>
        <p>المحرك: <Latin>{figure.engines.join(", ")}</Latin></p>
        <p>سجل القرار:</p>
        <ul>
          {figure.decision_records.map((r) => (
            <li key={`${r.id} ${r.path}`}><Latin>{r.id}</Latin> <Latin>{r.path}</Latin></li>
          ))}
        </ul>
        <p>الأدلة المعتمدة:</p>
        <EvidenceList ids={figure.evidence_item_ids} />
      </details>
    </li>
  );
}

function Numbers({ title, items }: { title: string; items: Figure[] }) {
  if (items.length === 0) return null;
  return (
    <>
      <h4>{title}</h4>
      <ul>{items.map((f) => <Proven key={f.ref} figure={f} />)}</ul>
    </>
  );
}

function Card({ link }: { link: CardLink }) {
  const { card } = link;
  if (card === null)
    return <li><bdi>{link.title_ar}</bdi>: لم تُضم البطاقة. {link.reason_ar}</li>;
  return (
    <li>
      <details>
        <summary><bdi>{link.title_ar}</bdi></summary>
        <p>الاقتراح: {card.proposal_ar}</p>
        <p>لماذا: {card.why_ar.replace(MARK, "")}</p>
        <p>كيف يخدمك: {card.serves_you_ar}</p>
        {card.missing.map((m) => <p key={`${m.code} ${m.message_ar}`} className="hint">لم يُعرض: {m.message_ar}</p>)}
        <p>سجل القرار: <Latin>{card.sources.decision_record_id}</Latin></p>
        <p>بصمة البطاقة: <Latin>{link.sha256}</Latin></p>
        <EvidenceList ids={card.sources.evidence_item_ids} />
      </details>
    </li>
  );
}

function Drawer({ proof }: { proof: Proof }) {
  const shown = proof.figures.filter((f) => proof.summary_figures.includes(f.ref));
  const rest = proof.figures.filter((f) => !proof.summary_figures.includes(f.ref));
  return (
    <>
      <p>{proof.summary_ar}</p>
      {proof.figures.length === 0 ? <p>لا رقم محسوباً بدليل معتمد في هذا التقرير.</p> : null}
      <Numbers title="أبرز الأرقام" items={shown} />
      <Numbers title="بقية الأرقام" items={rest} />
      <h4>ما ينقص</h4>
      {proof.missing.length === 0 ? <p>لا نقص مسجلاً.</p> : (
        <ul>
          {proof.missing.map((m, i) => (
            <li key={`${i} ${m.code}`}><bdi>{m.about_ar}</bdi>: {m.reason_ar}</li>
          ))}
        </ul>
      )}
      <h4>التوصية</h4>
      <ul>{proof.recommendations_ar.map((text) => <li key={text}>{text}</li>)}</ul>
      {proof.cards.length > 0 ? (
        <>
          <h4>بطاقات التبرير</h4>
          <ul>{proof.cards.map((c) => <Card key={`${c.kind} ${c.id}`} link={c} />)}</ul>
        </>
      ) : null}
      {proof.llm_assisted ? (
        <>
          <h4>نصوص البنود</h4>
          <p>صيغت بمساعدة نموذج لغوي، وراجعها واعتمدها إنسان.</p>
          <ul>
            {proof.drafts.map((d) => (
              <li key={d.draft_id}>
                <Link to={withQuery("/reports", { draft: d.draft_id })}>البند <Latin>{d.node_code}</Latin></Link>، اعتُمد في <Latin>{d.approved_on}</Latin>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

function Ready({ template, body }: { template: Template; body: Body }) {
  const proof = useLoad(useCallback(() => reports.proof(template.id, body), [template.id, body]));
  const { busy, run, outcome } = useAction();
  return (
    <section aria-labelledby="proof-title" className="panel">
      <h3 id="proof-title">الجاهزية ودرج الإثبات</h3>
      <Loadable of={proof}>
        {(found) => (
          <>
            <button type="button" disabled={busy}
              onClick={() =>
                void run(async () => `نُزّل الملف ${await saveFile(`/reports/${template.id}`, body, `${template.id}.docx`)}. قُيّد إصداره ببصمته في سجل التدقيق.`)
              }>
              {busy ? "جارٍ تجهيز الملف…" : "إصدار التقرير (Word)"}
            </button>
            {outcome}
            <Drawer proof={found} />
          </>
        )}
      </Loadable>
    </section>
  );
}

function Chosen({ template, info }: { template: Template; info: SessionInfo }) {
  const [body, setBody] = useState<Body | null>(null);
  return (
    <section aria-labelledby="report-title" className="panel">
      <h2 id="report-title">{template.title_ar}</h2>
      <Request template={template} info={info} onAsk={setBody} />
      {body ? <Ready template={template} body={body} /> : null}
    </section>
  );
}

export function Reports({ info }: { info: SessionInfo }) {
  const allowed = canForTenant(info, "export.create");
  const listed = useLoad(reports.templates, allowed);
  const id = useQuery().get("template") ?? "";
  if (!allowed)
    return (
      <>
        <h1>التقارير المميزة</h1>
        <Status>إصدار هذه التقارير لمالك معيار أو مراجع بنطاق الجهة كلها: تقرير يغطي بعضها بلا أن يذكر ذلك يضلل.</Status>
      </>
    );
  return (
    <>
      <h1>التقارير المميزة</h1>
      <p className="hint">يُبنى التقرير من سجلات اعتمدها إنسان في شاشاتها، فلا اعتماد ثانياً له هنا. ويعيد الخادم فحص كل رقم وقت الإصدار.</p>
      <Loadable of={listed}>
        {(items) => {
          const chosen = items.find((t) => t.id === id);
          return (
            <>
              <Select label="القالب" value={chosen?.id ?? ""} empty="اختر القالب" options={items.map((t) => [t.id, t.title_ar])}
                onChange={(value) => navigate(withQuery(HERE, { template: value }))} />
              {chosen ? (
                <>
                  <p className="hint">إصدار القالب <Latin>{chosen.version}</Latin>، وبصمته <Latin>{chosen.sha256}</Latin></p>
                  <Chosen key={chosen.id} template={chosen} info={info} />
                </>
              ) : null}
            </>
          );
        }}
      </Loadable>
    </>
  );
}
