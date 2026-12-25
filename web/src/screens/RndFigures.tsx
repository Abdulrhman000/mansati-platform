/**
 * أرقام أثر الدراسة بأدلتها (DS-09.R007 البند 3): ستة مدخلات، لكل منها قيمة بوحدتها وأساسها ودليلها، أو سبب
 * غيابها. الصافي والحكم يحسبهما محرك الخادم؛ لا يُحسب هنا شيء ولا يُملأ ناقص بصفر.
 */
import { useState } from "react";
import { excellence } from "../api/excellence";
import type { EvidenceEntry } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { organization } from "../api/organization";
import { rnd } from "../api/rnd";
import type { Component, Figure, Study } from "../api/rnd";
import { Loadable, useAction, useLoad } from "../components/async";
import { Select, TextArea, useUnits } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { Field, Latin } from "../components/ui";
import { IMPACT_COMPONENTS, IMPACT_UNITS } from "../labels";

/** وحدة هذين المدخلين ثابتة في المحرك. */
const FIXED: Partial<Record<Component, string>> = { time_saved: "hours", cost_saved: "amount" };
const NAMES = Object.keys(IMPACT_COMPONENTS) as Component[];

interface Entry {
  known: string;
  value: string;
  unit: string;
  basis: string;
  evidence: string[];
  reason: string;
}
const EMPTY: Entry = { known: "", value: "", unit: "", basis: "", evidence: [], reason: "" };
const unitOf = (name: Component, e: Entry) => FIXED[name] ?? e.unit;
const NUMBER = /^\d+(\.\d+)?$/;

function complete(name: Component, e: Entry): boolean {
  if (e.known === "no") return e.reason.trim().length >= 3;
  return e.known === "yes" && NUMBER.test(e.value.trim()) && !!unitOf(name, e) && !!e.basis && e.evidence.length > 0;
}

function figureOf(name: Component, e: Entry): Figure {
  if (e.known === "no") return { value: null, reason_ar: e.reason.trim() };
  return { value: e.value.trim(), unit: unitOf(name, e), basis: e.basis, evidence_item_ids: e.evidence };
}

function EntryFields({ name, entry, evidence, onChange }: {
  name: Component; entry: Entry; evidence: EvidenceEntry[]; onChange: (e: Entry) => void;
}) {
  const set = (key: keyof Entry) => (value: string) => onChange({ ...entry, [key]: value });
  const left = evidence.filter((e) => !entry.evidence.includes(e.evidence.id));
  const titleOf = (id: string) => evidence.find((e) => e.evidence.id === id)?.evidence.title_ar ?? id;
  const label = IMPACT_COMPONENTS[name];
  return (
    <fieldset>
      <legend>{label}</legend>
      <Select label={`هل لـ«${label}» قيمة؟`} value={entry.known} onChange={set("known")} empty="اختر"
        options={[["yes", "نعم، بدليل معتمد"], ["no", "لا، وأكتب السبب"]]} />
      {entry.known === "no" ? (
        <TextArea label={`سبب غياب قيمة «${label}»`} value={entry.reason} onChange={set("reason")} maxLength={500} rows={2} required
          hint="ما دام مدخل واحد بلا قيمة فلا حكم على الدراسة." />
      ) : null}
      {entry.known === "yes" ? (
        <>
          <Field label={`قيمة «${label}» لكامل المدة`} latin inputMode="decimal" value={entry.value} required
            onChange={(e) => set("value")(e.target.value)} pattern="[0-9]+(\.[0-9]+)?" />
          {FIXED[name] ? <p>الوحدة: {IMPACT_UNITS[FIXED[name]]}</p> : (
            <Select label={`وحدة «${label}»`} value={entry.unit} onChange={set("unit")} empty="اختر" options={Object.entries(IMPACT_UNITS)} />
          )}
          <Select label={`أساس «${label}»`} value={entry.basis} onChange={set("basis")} empty="اختر"
            options={[["measured", "مقيس"], ["estimated", "تقدير"]]} hint="التقدير يظهر تقديراً في كل عرض." />
          {left.length > 0 ? (
            <Select label={`أضف دليل «${label}»`} value="" empty="اختر دليلاً معتمداً"
              onChange={(id) => id && onChange({ ...entry, evidence: [...entry.evidence, id] })}
              options={left.map((e) => [e.evidence.id, e.evidence.title_ar])} />
          ) : null}
          <ul>
            {entry.evidence.map((id) => (
              <li key={id}>
                <bdi>{titleOf(id)}</bdi>{" "}
                <button type="button" aria-label={`أزل ${titleOf(id)} من «${label}»`}
                  onClick={() => onChange({ ...entry, evidence: entry.evidence.filter((x) => x !== id) })}>
                  أزل
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </fieldset>
  );
}

/** الاختصاصات التي يتعارض معها المقترح، من اختصاصات الوحدات المسجلة. */
function Mandates({ info, chosen, onChange }: { info: SessionInfo; chosen: string[]; onChange: (codes: string[]) => void }) {
  const units = useUnits(info);
  const [unit, setUnit] = useState("");
  const [found, setFound] = useState<{ code: string; text_ar: string }[]>([]);
  const { run, outcome } = useAction();
  return (
    <>
      <Select label="وحدة الاختصاص المتعارض" value={unit} empty="اختر الوحدة" options={units}
        onChange={(id) => {
          setUnit(id);
          setFound([]);
          if (id) void run(async () => {
            const { mandates } = await organization.unit(id);
            setFound(mandates);
            return mandates.length === 0 ? "لا اختصاص مسجلاً لهذه الوحدة." : null;
          });
        }} />
      {found.map((m) => (
        <label key={m.code} className="choice">
          <input type="checkbox" checked={chosen.includes(m.code)}
            onChange={(e) => onChange(e.target.checked ? [...chosen, m.code] : chosen.filter((c) => c !== m.code))} />
          <Latin>{m.code}</Latin> {m.text_ar}
        </label>
      ))}
      {chosen.length > 0 ? <p>المختار: <Latin>{chosen.join(", ")}</Latin></p> : null}
      {outcome}
    </>
  );
}

export function StudyFigures({ study, info, onDone }: { study: Study; info: SessionInfo; onDone: () => void }) {
  const evidence = useLoad(excellence.approvedEvidence);
  const [entries, setEntries] = useState<Partial<Record<Component, Entry>>>({});
  const [months, setMonths] = useState("");
  const [currency, setCurrency] = useState(study.assessments.at(-1)?.currency ?? "");
  const [reviewed, setReviewed] = useState("");
  const [conflicts, setConflicts] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const { busy, refused, run } = useRefusable();
  const of = (name: Component) => entries[name] ?? EMPTY;
  const span = Number(months);
  const ready = Number.isInteger(span) && span >= 1 && span <= 60 && /^[A-Z]{3}$/.test(currency) && !!reviewed
    && (reviewed !== "conflict" || conflicts.length > 0) && (note.trim() === "" || note.trim().length >= 3)
    && NAMES.every((n) => complete(n, of(n)));
  return (
    <form
      className="note"
      aria-label="أرقام الأثر الصافي"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await rnd.assess(study.id, {
            months: span, currency,
            figures: Object.fromEntries(NAMES.map((n) => [n, figureOf(n, of(n))])) as Record<Component, Figure>,
            ...(reviewed === "none" ? { mandate_conflicts: [] } : reviewed === "conflict" ? { mandate_conflicts: conflicts } : {}),
            ...(note.trim() ? { note_ar: note.trim() } : {}),
          });
          onDone();
        });
      }}
    >
      <p>
        تُسجل الأرقام باسمك، ويحسب محرك المنصة الصافي ويحكم بعتبة جهتك المعتمدة. ومن أدخلها لا يشرف على بديل الوكيل ولا يعتمده.
      </p>
      <Field label="المدة التي تغطيها الأرقام (شهور)" type="number" min={1} max={60} value={months} required
        onChange={(e) => setMonths(e.target.value)} hint="من 1 إلى 60، وهي نفسها لكل المدخلات." />
      <Field label="العملة" latin maxLength={3} value={currency} required onChange={(e) => setCurrency(e.target.value.toUpperCase())}
        hint="رمزها بثلاثة أحرف، وهو نفسه في تكلفة الساعة المعتمدة إن وُجدت." />
      <Loadable of={evidence}>
        {({ items, total }) => {
          const counted = items.filter((i) => i.counted);
          return (
            <>
              {counted.length === 0 ? <p>لا دليل معتمداً محتسباً تقرؤه بعد، فلا تُدخل قيمة قبل اعتماد دليلها.</p> : null}
              {total > items.length ? <p className="hint">يُعرض أحدث <Latin>{items.length}</Latin> دليلاً معتمداً من <Latin>{total}</Latin>.</p> : null}
              {NAMES.map((n) => (
                <EntryFields key={n} name={n} entry={of(n)} evidence={counted} onChange={(e) => setEntries({ ...entries, [n]: e })} />
              ))}
            </>
          );
        }}
      </Loadable>
      <Select label="هل يتعارض المقترح مع اختصاص قانوني؟" value={reviewed} onChange={setReviewed} empty="اختر"
        options={[["none", "راجعت الاختصاصات ولا تعارض"], ["conflict", "يتعارض مع اختصاص أحدده"], ["later", "لم تُراجع الاختصاصات بعد"]]}
        hint="التعارض يسقط الدراسة مهما كان صافيها. وبلا مراجعة لا حكم." />
      {reviewed === "conflict" ? <Mandates info={info} chosen={conflicts} onChange={setConflicts} /> : null}
      <TextArea label="ملاحظة (اختيارية)" value={note} onChange={setNote} maxLength={500} hint="من 3 أحرف إلى 500." rows={2} />
      <button type="submit" disabled={busy || !ready}>احسب الأثر الصافي</button>
      <Refusal of={refused} />
    </form>
  );
}
