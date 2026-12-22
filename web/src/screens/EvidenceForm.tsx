/** رفع دليل لبند، أو بديل لدليل معتمد. الملف يُحفظ مسودة، ولا يُحتسب قبل أن يعتمده مراجع غير رافعه. */
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { EvidenceDoc, UploadResult } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import {
  EvidenceLink,
  FrameworkSelect,
  NodeSelect,
  Select,
  TextArea,
  useFrameworks,
  useUnits,
} from "../components/pickers";
import { Field } from "../components/ui";
import { useQuery } from "../nav";
import { byUnitOnly, can } from "../permissions";

const FORMATS = ".pdf,.docx,.xlsx,.pptx,.csv,.eml,.msg,.png,.jpg,.jpeg,.webp";

function uploaded(done: UploadResult): string {
  const missed = done.rejected_attachments.length + done.attachments_not_extracted;
  return missed
    ? `حُفظ الدليل مسودة. مرفقات لم تُقبل أو لم تُستخرج: ${missed}. ارفعها منفصلة إن لزمت.`
    : "حُفظ الدليل مسودة.";
}

/** ``replaces``: الدليل المعتمد الذي يُرفع له بديل؛ البند ومتطلبه يؤخذان منه. */
export function EvidenceForm({
  info,
  replaces,
  onDone,
}: {
  info: SessionInfo;
  replaces?: EvidenceDoc;
  onDone: () => void;
}) {
  const query = useQuery();
  const frameworks = useFrameworks(info);
  const units = useUnits(info);
  const [framework, setFramework] = useState(query.get("framework") ?? "");
  const readiness = useLoad(
    useCallback(() => excellence.readiness(framework), [framework]),
    !replaces && framework !== "",
  );
  const [node, setNode] = useState(query.get("node") ?? "");
  const [requirement, setRequirement] = useState(query.get("requirement") ?? "");
  const [chosenUnit, setUnit] = useState("");
  // منحته على إدارات وحدها: الخادم لا يقبل منه دليلاً بلا وحدة.
  const unitNeeded = !replaces && byUnitOnly(info, "evidence.submit");
  const unit = chosenUnit || (unitNeeded && units.length === 1 ? (units[0]?.[0] ?? "") : "");
  const [title, setTitle] = useState(replaces?.title_ar ?? "");
  const [description, setDescription] = useState("");
  const [date, setDate] = useState(replaces?.evidence_date ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [saved, setSaved] = useState<{ id: string | null; n: number }>({ id: null, n: 0 });
  const { busy, run, outcome } = useAction();

  const nodes = (readiness.data?.nodes ?? []).filter((n) => can(info, "evidence.submit", n.criterion_key));
  const place = nodes.find((n) => n.node_id === node);
  const target = replaces ? true : place !== undefined;

  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    const fields = Object.fromEntries(
      Object.entries({
        title_ar: title.trim(),
        description_ar: description.trim(),
        evidence_date: date,
        unit_id: unit,
        ...(replaces ? {} : { subcriterion_id: node, requirement_id: place ? requirement : "" }),
      }).filter(([, value]) => value !== ""),
    );
    void run(async () => {
      const done = replaces
        ? await excellence.replace(replaces.id, file, fields)
        : await excellence.upload(file, fields);
      setSaved({ id: done.id, n: saved.n + 1 });
      setFile(null);
      onDone();
      return uploaded(done);
    });
  };

  return (
    <form onSubmit={save} aria-labelledby="upload-title" className="panel">
      <h2 id="upload-title">{replaces ? "رفع بديل لهذا الدليل" : "رفع دليل"}</h2>
      {replaces ? null : (
        <>
          <FrameworkSelect of={frameworks} value={framework}
            onChange={(id) => { setFramework(id); setNode(""); setRequirement(""); }} />
          {framework ? (
            <Loadable of={readiness}>
              {() =>
                nodes.length === 0 ? (
                  <p>لا بند في نطاقك يقبل رفع دليل في هذا الإطار.</p>
                ) : (
                  <NodeSelect nodes={nodes} value={node}
                    onChange={(id) => { setNode(id); setRequirement(""); }} />
                )
              }
            </Loadable>
          ) : null}
          {place?.requirements.length ? (
            <Select label="متطلب الدليل" value={requirement} onChange={setRequirement} empty="بلا متطلب محدد"
              hint="دليل بلا متطلب محدد لا يغطي متطلباً في حساب الجاهزية."
              options={place.requirements.map((r) => [r.requirement_id, r.description_ar])} />
          ) : null}
        </>
      )}
      <Field label="عنوان الدليل" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300}
        required />
      <TextArea label="الوصف (اختياري)" value={description} onChange={setDescription} maxLength={2000}
        hint="اكتب ما يثبته الملف، خاصة إن كان صورة." />
      <div className="filters">
        <Field label="تاريخ الدليل (اختياري)" type="date" value={date} onChange={(e) => setDate(e.target.value)}
          latin />
        {units.length ? (
          <Select label={unitNeeded ? "الوحدة" : "الوحدة (اختياري)"} value={unit} onChange={setUnit}
            required={unitNeeded} options={units}
            empty={replaces ? "وحدة الدليل الأصل" : unitNeeded ? "اختر الوحدة" : "بلا وحدة"} />
        ) : null}
        <Field key={saved.n} label="الملف" type="file" accept={FORMATS} required
          onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </div>
      <button type="submit" disabled={busy || !file || !title.trim() || !target || (unitNeeded && !unit)}>
        {busy ? "جارٍ الرفع…" : "حفظ مسودة"}
      </button>
      {outcome}
      {saved.id ? (
        <p>
          <EvidenceLink id={saved.id}>افتح الدليل المحفوظ لإرساله إلى المراجعة</EvidenceLink>
        </p>
      ) : null}
    </form>
  );
}
