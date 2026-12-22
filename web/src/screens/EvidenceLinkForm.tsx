/** ربط دليل معتمد ببند آخر بالملف نفسه بلا رفع (Q-276). الناتج مسودة تمر بدورة الاعتماد نفسها. */
import { useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { useAction } from "../components/async";
import { EvidenceLink } from "../components/pickers";
import { filled, usePlace } from "../components/place";

export function EvidenceLinkForm({ info, id }: { info: SessionInfo; id: string }) {
  const place = usePlace(info, { action: "evidence.link", unitOf: "original" });
  const [saved, setSaved] = useState<string | null>(null);
  const { busy, run, outcome } = useAction();
  const save = (event: FormEvent) => {
    event.preventDefault();
    setSaved(null);
    void run(async () => {
      const done = await excellence.link(id, filled(place.fields));
      setSaved(done.id);
      return "رُبط الملف بالبند في دليل جديد مسودة. لا يُحتسب قبل أن يعتمده مراجع للبند الجديد.";
    });
  };
  return (
    <form onSubmit={save} aria-labelledby="link-title" className="panel">
      <h2 id="link-title">استعمال هذا الدليل لبند آخر</h2>
      <p className="hint">الملف نفسه بلا رفع ثانٍ. اعتماده لبنده الأول لا ينسحب على البند الجديد.</p>
      {place.nodeFields}
      {place.unitField}
      <button type="submit" disabled={busy || !place.ready}>
        ربط بالبند
      </button>
      {outcome}
      {saved ? (
        <p>
          <EvidenceLink id={saved}>افتح الدليل المربوط لإرساله إلى المراجعة</EvidenceLink>
        </p>
      ) : null}
    </form>
  );
}
