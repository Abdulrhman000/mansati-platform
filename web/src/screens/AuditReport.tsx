/**
 * تقرير تدقيق أيزو (T-113، Q-308): ملاحظات المدقق بفئاتها A و B و C بلا درجة، والبند برقمه وعنوانه.
 * المنصة لا تحفظ الملاحظات بعد، فالشاشة تقول ذلك قبل الكتابة. الخادم يفحص كل دليل ورقم ويرفض الملف كله.
 */
import { useCallback, useState } from "react";
import { excellence } from "../api/excellence";
import type { EvidenceEntry } from "../api/excellence";
import { frameworks } from "../api/frameworks";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { saveFile } from "../components/download";
import { FrameworkSelect, Select, TextArea, useFrameworks } from "../components/pickers";
import { Field } from "../components/ui";
import { FINDING_CATEGORIES, FINDING_FIELDS } from "../labels";
import { can } from "../permissions";

type TextField = keyof typeof FINDING_FIELDS;
interface Finding extends Record<TextField, string> {
  key: number;
  clause_code: string;
  category: string;
  evidence: string[];
  due_on: string;
  closed_on: string;
}
const TEXTS = Object.keys(FINDING_FIELDS) as TextField[];

const blank = (key: number): Finding => ({
  key, clause_code: "", category: "", evidence: [], due_on: "", closed_on: "",
  statement_ar: "", cause_ar: "", correction_ar: "", corrective_action_ar: "",
});

function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

function FindingFields({ no, value, clauses, evidence, reportDate, onChange, onRemove }: {
  no: number;
  value: Finding;
  clauses: { code: string; title_ar: string }[];
  evidence: EvidenceEntry[];
  reportDate: string;
  onChange: (next: Partial<Finding>) => void;
  onRemove: () => void;
}) {
  const title = (id: string) => evidence.find((e) => e.evidence.id === id)?.evidence.title_ar ?? id;
  return (
    <fieldset className="panel">
      <legend>الملاحظة {no}</legend>
      <div className="filters">
        <Select label="البند" required value={value.clause_code} onChange={(clause_code) => onChange({ clause_code })} empty="اختر البند"
          options={clauses.map((c) => [c.code, `${c.code} · ${c.title_ar}`])} />
        <Select label="الفئة" required value={value.category} onChange={(category) => onChange({ category })} empty="اختر الفئة"
          options={Object.entries(FINDING_CATEGORIES).map(([k, name]) => [k, `${k}: ${name}`])} />
      </div>
      <TextArea label={FINDING_FIELDS.statement_ar} required maxLength={4000} value={value.statement_ar} onChange={(statement_ar) => onChange({ statement_ar })}
        hint="لا نسبة مئوية. وكل عدد يحتاج إشارة دليله بعده: اختر الدليل ثم «أسند به»." />
      <Select label="أضف دليلاً" value="" empty={evidence.length ? "اختر من المعتمد المحتسب" : "لا دليل محتسباً على هذا المعيار"}
        required={value.evidence.length === 0} onChange={(id) => onChange({ evidence: [...value.evidence, id] })}
        options={evidence.filter((e) => !value.evidence.includes(e.evidence.id)).map((e) => [e.evidence.id, e.evidence.title_ar])} />
      {value.evidence.length ? (
        <ul aria-label={`أدلة الملاحظة ${no}`}>
          {value.evidence.map((id) => (
            <li key={id}>
              <bdi>{title(id)}</bdi>{" "}
              <button type="button" className="link-button" aria-label={`أسند به: ${title(id)}`}
                onClick={() => onChange({ statement_ar: `${value.statement_ar.trimEnd()} [[EV:${id}]] ` })}>أسند به</button>
              <button type="button" className="link-button" aria-label={`أزل: ${title(id)}`}
                onClick={() => onChange({ evidence: value.evidence.filter((e) => e !== id) })}>أزل</button>
            </li>
          ))}
        </ul>
      ) : null}
      {TEXTS.slice(1).map((name) => (
        <TextArea key={name} label={FINDING_FIELDS[name]} required maxLength={4000} rows={2} value={value[name]} onChange={(text) => onChange({ [name]: text })} />
      ))}
      <div className="filters">
        <Field label="موعد الإجراء" type="date" required value={value.due_on} onChange={(e) => onChange({ due_on: e.target.value })} />
        <Field label="تاريخ الإغلاق" type="date" max={reportDate} value={value.closed_on} onChange={(e) => onChange({ closed_on: e.target.value })}
          hint="اتركه فارغاً ما دامت مفتوحة." />
      </div>
      <button type="button" className="link-button" onClick={onRemove}>احذف الملاحظة {no}</button>
    </fieldset>
  );
}

function ReportForm({ framework, clauses, evidence }: {
  framework: string; clauses: { code: string; title_ar: string }[]; evidence: EvidenceEntry[];
}) {
  const [date, setDate] = useState(today);
  const [next, setNext] = useState(2);
  const [findings, setFindings] = useState([blank(1)]);
  const { busy, run, outcome } = useAction();
  const change = (key: number, part: Partial<Finding>) =>
    setFindings((all) => all.map((f) => (f.key === key ? { ...f, ...part } : f)));
  return (
    <form aria-label="ملاحظات التدقيق"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const body = {
            report_date: date,
            findings: findings.map((f) => ({
              clause_code: f.clause_code, category: f.category, evidence_item_ids: f.evidence, due_on: f.due_on, closed_on: f.closed_on || null,
              ...Object.fromEntries(TEXTS.map((name) => [name, f[name]])),
            })),
          };
          return `نُزّل الملف ${await saveFile(`/frameworks/${framework}/exports/audit-report`, body, "audit-report.docx")}.`;
        });
      }}>
      <Field label="تاريخ التقرير" type="date" required value={date} onChange={(e) => setDate(e.target.value)} />
      {findings.length === 0 ? <p>لا ملاحظات. يصدر التقرير ويذكر ذلك.</p> : null}
      {findings.map((f, n) => (
        <FindingFields key={f.key} no={n + 1} value={f} clauses={clauses} evidence={evidence} reportDate={date}
          onChange={(part) => change(f.key, part)} onRemove={() => setFindings((all) => all.filter((x) => x.key !== f.key))} />
      ))}
      <p>
        <button type="button" onClick={() => { setFindings((all) => [...all, blank(next)]); setNext(next + 1); }}>إضافة ملاحظة</button>{" "}
        <button type="submit" disabled={busy}>{busy ? "جارٍ تجهيز الملف…" : "تنزيل التقرير (Word)"}</button>
      </p>
      {outcome}
    </form>
  );
}

export function AuditReport({ info }: { info: SessionInfo }) {
  const all = useFrameworks(info);
  const list = all.list.filter((f) => f.framework_type === "iso_standard");
  const [framework, setFramework] = useState("");
  const loaded = useLoad(
    useCallback(async () => {
      const [clauses, evidence] = await Promise.all([frameworks.clauses(framework), excellence.countedEvidence(framework)]);
      return { clauses, evidence };
    }, [framework]),
    framework !== "",
  );
  if (!can(info, "export.create") || list.length === 0) return null;
  return (
    <section aria-labelledby="audit-report-title" className="panel">
      <h2 id="audit-report-title">تقرير تدقيق أيزو</h2>
      <p className="hint">ملاحظات بفئاتها، بلا درجة ولا نسبة. البند برقمه وعنوانه، ونص المواصفة لا يُنسخ في التقرير.</p>
      <p className="note">المنصة لا تحفظ هذه الملاحظات. نزّل الملف قبل مغادرة الصفحة.</p>
      <FrameworkSelect of={{ ...all, list }} value={framework} onChange={setFramework} empty="اختر المعيار" />
      {framework ? <Loadable of={loaded}>{(data) => <ReportForm key={framework} framework={framework} {...data} />}</Loadable> : null}
    </section>
  );
}
