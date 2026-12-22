/** رفع دليل لبند، أو بديل لدليل معتمد. الملف يُحفظ مسودة، ولا يُحتسب قبل أن يعتمده مراجع غير رافعه. */
import { useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { EvidenceDoc, UploadResult } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { useAction } from "../components/async";
import { EvidenceLink, TextArea } from "../components/pickers";
import { filled, usePlace } from "../components/place";
import { Field } from "../components/ui";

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
  const place = usePlace(info, { replaces: replaces !== undefined });
  const [title, setTitle] = useState(replaces?.title_ar ?? "");
  const [description, setDescription] = useState("");
  const [date, setDate] = useState(replaces?.evidence_date ?? "");
  const [file, setFile] = useState<File | null>(null);
  const [saved, setSaved] = useState<{ id: string | null; n: number }>({ id: null, n: 0 });
  const { busy, run, outcome } = useAction();

  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    const fields = filled({
      title_ar: title.trim(),
      description_ar: description.trim(),
      evidence_date: date,
      ...place.fields,
    });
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
      {place.nodeFields}
      <Field label="عنوان الدليل" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300}
        required />
      <TextArea label="الوصف (اختياري)" value={description} onChange={setDescription} maxLength={2000}
        hint="اكتب ما يثبته الملف، خاصة إن كان صورة." />
      <div className="filters">
        <Field label="تاريخ الدليل (اختياري)" type="date" value={date} onChange={(e) => setDate(e.target.value)}
          latin />
        {place.unitField}
        <Field key={saved.n} label="الملف" type="file" accept={FORMATS} required
          onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </div>
      <button type="submit" disabled={busy || !file || !title.trim() || !place.ready}>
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
