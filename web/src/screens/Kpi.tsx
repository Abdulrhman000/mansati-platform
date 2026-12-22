/**
 * سلسلة مؤشر (T-106، DS-07.R011): إنشاؤها، وقيمها فترة فترة أو من ملف، ومنهجيتها. كل قيمة، وخط الأساس،
 * بمصدر: دليل ملف معتمد. القيم تُقفل بإرسال السلسلة إلى المراجعة، ولا كتابة فوق قيمة محفوظة.
 */
import { useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { excellence } from "../api/excellence";
import type { KpiSeries, Methodology } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { useAction, useLoad } from "../components/async";
import { EvidenceLink, Select, TextArea, useUnits } from "../components/pickers";
import { filled, usePlace } from "../components/place";
import { Field, Latin } from "../components/ui";
import { FREQUENCIES, KPI_DIRECTIONS, KPI_UNITS } from "../labels";

interface Point {
  period: string;
  value: string;
  source: string;
}
const NO_POINT: Point = { period: "", value: "", source: "" };
const complete = (p: Point) => Boolean(p.period.trim() && p.value.trim() && p.source);
const sent = (p: Point) => ({ period: p.period.trim(), value: p.value.trim(), source_evidence_item_id: p.source });

/** ملفات الأدلة المعتمدة في نطاق المستخدم: وحدها تصلح مصدراً لقيمة. */
function useSources() {
  const loaded = useLoad(excellence.approvedEvidence);
  const files = (loaded.data?.items ?? []).filter((e) => e.evidence.kind === "file" && !e.evidence.superseded_by);
  const more = loaded.data !== null && loaded.data.total > loaded.data.items.length;
  return { files, more, loading: loaded.loading, failed: Boolean(loaded.error) };
}
type Sources = ReturnType<typeof useSources>;

function sourceHint({ files, more, loading, failed }: Sources): string {
  if (loading) return "جارٍ تحميل الأدلة المعتمدة…";
  if (failed) return "تعذر تحميل الأدلة المعتمدة.";
  if (files.length === 0) return "لا ملف معتمداً في نطاقك بعد. ارفع كشف القياس دليلاً، وبعد اعتماده يصلح مصدراً.";
  return more ? "تظهر أحدث الأدلة المعتمدة فقط." : "ملف معتمد في نطاقك تظهر فيه القيمة.";
}

function PointFields({ point, onChange, sources, names }: {
  point: Point;
  onChange: (point: Point) => void;
  sources: Sources;
  names: { period: string; value: string; source: string };
}) {
  const set = (key: keyof Point) => (value: string) => onChange({ ...point, [key]: value });
  return (
    <div className="filters">
      <Field label={names.period} value={point.period} onChange={(e) => set("period")(e.target.value)} latin maxLength={7}
        hint="2025 أو 2025-Q2 أو 2025-H1 أو 2025-03" />
      <Field label={names.value} value={point.value} onChange={(e) => set("value")(e.target.value)} latin
        inputMode="decimal" maxLength={40} hint="رقم بلا وحدة ولا فواصل، مثل 81.5" />
      <Select label={names.source} value={point.source} onChange={set("source")} empty="اختر الدليل"
        options={sources.files.map((e) => [e.evidence.id, `${e.evidence.title_ar} (${e.criterion_key})`])}
        hint={sourceHint(sources)} />
    </div>
  );
}

/** سلسلة جديدة: تُحفظ مسودة، ثم تُضاف قيمها وتُرسل من صفحتها. */
export function KpiForm({ info }: { info: SessionInfo }) {
  const place = usePlace(info);
  const sources = useSources();
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("");
  const [direction, setDirection] = useState("");
  const [target, setTarget] = useState("");
  const [base, setBase] = useState(NO_POINT);
  const [saved, setSaved] = useState<string | null>(null);
  const { busy, run, outcome } = useAction();
  const based = Object.values(base).some(Boolean);
  const ready = place.ready && name.trim() && unit && direction && (!based || complete(base));
  const save = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const made = await excellence.createSeries({
        ...filled({ name_ar: name.trim(), unit, direction, target: target.trim(), ...place.fields }),
        ...(based ? { baseline: sent(base) } : {}),
      });
      setSaved(made.evidence_id);
      setName("");
      setTarget("");
      setBase(NO_POINT);
      return "حُفظت سلسلة المؤشر مسودة.";
    });
  };
  return (
    <form onSubmit={save} aria-labelledby="kpi-title" className="panel">
      <h2 id="kpi-title">سلسلة جديدة</h2>
      {place.nodeFields}
      <Field label="اسم المؤشر" value={name} onChange={(e) => setName(e.target.value)} maxLength={300} required />
      <div className="filters">
        <Select label="وحدة القياس" value={unit} onChange={setUnit} empty="اختر وحدة القياس" required
          options={Object.entries(KPI_UNITS)} />
        <Select label="اتجاه التحسن" value={direction} onChange={setDirection} empty="اختر الاتجاه" required
          options={Object.entries(KPI_DIRECTIONS)} />
        <Field label="المستهدف (اختياري)" value={target} onChange={(e) => setTarget(e.target.value)} latin
          inputMode="decimal" maxLength={40} />
        {place.unitField}
      </div>
      <fieldset>
        <legend>خط الأساس (اختياري)</legend>
        <p className="hint">يُسجل عند إنشاء السلسلة، ولا يُضاف بعده.</p>
        <PointFields point={base} onChange={setBase} sources={sources}
          names={{ period: "فترة خط الأساس", value: "قيمة خط الأساس", source: "مصدر خط الأساس" }} />
      </fieldset>
      <button type="submit" disabled={busy || !ready}>
        {busy ? "جارٍ الحفظ…" : "حفظ السلسلة"}
      </button>
      {outcome}
      {saved ? (
        <p>
          <EvidenceLink id={saved}>افتح السلسلة لإضافة قيمها وإرسالها إلى المراجعة</EvidenceLink>
        </p>
      ) : null}
    </form>
  );
}

function Import({ series, sources, onChanged }: { series: KpiSeries; sources: Sources; onChanged: (done: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const { busy, run, outcome } = useAction();
  return (
    <form aria-label="استيراد القيم من ملف"
      onSubmit={(e) => {
        e.preventDefault();
        if (!file) return;
        void run(async () => {
          const { added } = await excellence.importValues(series.id, file);
          onChanged(`أُضيفت القيم من الملف. عددها: ${added}`);
          return null;
        });
      }}>
      <Field label="ملف القيم" type="file" accept=".csv,.xlsx" required
        hint="صف عناوين: الفترة، القيمة، الدليل. عمود الدليل فيه معرّف الدليل المصدر. خطأ في صف يرفض الملف كله."
        onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      {sources.files.length ? (
        <details>
          <summary>معرّفات الأدلة المعتمدة</summary>
          <ul>
            {sources.files.map((e) => (
              <li key={e.evidence.id} className="break">
                <bdi>{e.evidence.title_ar}</bdi>: <Latin>{e.evidence.id}</Latin>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      <button type="submit" disabled={busy || !file}>
        {busy ? "جارٍ الاستيراد…" : "استيراد القيم"}
      </button>
      {outcome}
    </form>
  );
}

/** إضافة القيم ما دامت السلسلة مسودة. */
export function KpiValues({ series, onChanged }: { series: KpiSeries; onChanged: (done: string) => void }) {
  const sources = useSources();
  const [point, setPoint] = useState(NO_POINT);
  const { busy, run, outcome } = useAction();
  const taken = series.values.some((v) => v.period === point.period.trim());
  const add = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await excellence.addValues(series.id, [sent(point)]);
      setPoint(NO_POINT);
      onChanged("أُضيفت القيمة.");
      return null;
    });
  };
  return (
    <section aria-labelledby="values-title" className="panel">
      <h2 id="values-title">إضافة قيم</h2>
      <p>القيمة المحفوظة لا تُعدل، وبعد الإرسال إلى المراجعة لا تُضاف قيم.</p>
      <form aria-label="إضافة قيمة" onSubmit={add}>
        <PointFields point={point} onChange={setPoint} sources={sources}
          names={{ period: "الفترة", value: "القيمة", source: "الدليل المصدر" }} />
        {taken ? <p>لهذه الفترة قيمة محفوظة.</p> : null}
        <button type="submit" disabled={busy || taken || !complete(point)}>
          إضافة القيمة
        </button>
        {outcome}
      </form>
      <Import series={series} sources={sources} onChanged={onChanged} />
    </section>
  );
}

const METHOD = ["formula_ar", "source_ar", "scope_ar", "sample_ar", "frequency", "owner_unit_id"] as const;

/** المنهجية تُحفظ كاملة بدل السابقة، فتبدأ الحقول بالمسجل منها. */
export function KpiMethodology({ info, series, onChanged }: {
  info: SessionInfo;
  series: KpiSeries;
  onChanged: (done: string) => void;
}) {
  const units = useUnits(info);
  const [given, setGiven] = useState<Partial<Methodology>>({});
  const { busy, run, outcome } = useAction();
  const of = (name: (typeof METHOD)[number]) => given[name] ?? series.methodology?.[name] ?? "";
  const set = (name: (typeof METHOD)[number]) => (value: string) => setGiven((old) => ({ ...old, [name]: value }));
  const owner = of("owner_unit_id");
  const owners: [string, string][] =
    owner && !units.some(([id]) => id === owner) ? [[owner, `المالك المسجل (${owner.slice(0, 8)})`], ...units] : units;
  const text = (name: (typeof METHOD)[number], label: string): ReactNode => (
    <Field label={label} value={of(name)} onChange={(e) => set(name)(e.target.value)} maxLength={300}
      required={name === "source_ar"} />
  );
  return (
    <form aria-labelledby="method-title" className="panel"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await excellence.setMethodology(series.id, filled(Object.fromEntries(METHOD.map((m) => [m, of(m).trim()]))));
          setGiven({});
          onChanged("حُفظت منهجية القياس.");
          return null;
        });
      }}>
      <h2 id="method-title">منهجية القياس</h2>
      <TextArea label="معادلة القياس" value={of("formula_ar")} onChange={set("formula_ar")} maxLength={1000} required />
      {text("source_ar", "مصدر البيانات")}
      <div className="filters">
        {text("scope_ar", "نطاق القياس (اختياري)")}
        {text("sample_ar", "العينة (اختياري)")}
        <Select label="دورية القياس (اختياري)" value={of("frequency")} onChange={set("frequency")} empty="غير محددة"
          options={Object.entries(FREQUENCIES)} />
        <Select label="الوحدة المالكة للمؤشر (اختياري)" value={owner} onChange={set("owner_unit_id")} empty="غير محددة"
          options={owners} />
      </div>
      <button type="submit" disabled={busy || !of("formula_ar").trim() || !of("source_ar").trim()}>
        حفظ المنهجية
      </button>
      {outcome}
    </form>
  );
}
