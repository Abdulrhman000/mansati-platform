/** تنبيه من يدير القواعد بنسخة منصة أحدث (Q-342 البند 4). لا يُطبَّق شيء وحده، وتعديل الجهة يبقى. */
import { useState } from "react";
import { zb } from "../api/zb";
import type { Adopted, Difference, PlatformNotice } from "../api/zb";
import { useAction } from "../components/async";
import { Latin } from "../components/ui";
import { Shown, Table } from "./ZbRules";

const STATES: Record<Difference["state"], string> = {
  conflict: "غيّرتموه وغيّرته المنصة",
  update: "غيّرته المنصة وحدها",
  own: "غيّرتموه وحدكم؛ يبقى",
};

function Row({ row, taken, onTake }: { row: Difference; taken: boolean; onTake: (on: boolean) => void }) {
  return (
    <tr>
      <th scope="row">{row.label_ar}</th>
      <td>{STATES[row.state]}</td>
      <td>
        {row.source_only ? "نص المصدر وحده" : (
          <ul>
            {row.changes.map((c) => (
              <li key={c.field}>
                {c.label_ar}: عندكم <Shown value={c.before_ar} />، وفي المنصة <Shown value={c.after_ar} />
              </li>
            ))}
          </ul>
        )}
      </td>
      <td>
        {row.state === "conflict" ? (
          <label>
            <input type="checkbox" checked={taken} onChange={(e) => onTake(e.target.checked)}
              aria-label={`خذ قيمة المنصة: ${row.label_ar}`} /> خذ قيمة المنصة
          </label>
        ) : row.state === "update" ? "قيمة المنصة" : "قيمتكم"}
      </td>
    </tr>
  );
}

function Result({ made }: { made: Adopted }) {
  return (
    <>
      {made.kept_ar.length ? (
        <>
          <p>بقيت قيمتكم فيما يلي مع أن المنصة غيّرته:</p>
          <ul>{made.kept_ar.map((name) => <li key={name}>{name}</li>)}</ul>
        </>
      ) : null}
      {made.moved.length ? (
        <>
          <p>عبارات أضفتموها تغيّرت أولويتها، لأن عبارة من المنصة تشغل رقمها:</p>
          <ul>
            {made.moved.map((m) => (
              <li key={m.phrase}><bdi>{m.phrase}</bdi>: من <Latin>{m.before}</Latin> إلى <Latin>{m.after}</Latin></li>
            ))}
          </ul>
        </>
      ) : null}
    </>
  );
}

export function PlatformUpdate({ notice, onDone }: { notice: PlatformNotice; onDone: () => void }) {
  const [take, setTake] = useState<string[]>([]);
  const [made, setMade] = useState<Adopted | null>(null);
  const { busy, run, outcome } = useAction();
  const { in_force: ours, draft_version: draft } = notice;
  if (!notice.newer || ours === null) return null;
  return (
    <form className="panel" aria-label="نسخة أحدث من قواعد المنصة"
      onSubmit={(e) => {
        e.preventDefault();
        if (draft !== null && !window.confirm(`المسودة رقم ${draft} لم تُعتمد بعد، وستحل هذه محلها. هل تتابع؟`)) return;
        setMade(null);
        void run(async () => {
          try {
            const done = await zb.adopt({
              platform_version: notice.platform_version, base_sha256: notice.base_sha256, take, replace_draft: draft !== null,
            });
            setMade(done);
            return `حُفظت المسودة رقم ${done.latest?.version}. لا تسري قبل أن يعتمدها مراجع لم يحررها.`;
          } finally {
            onDone();
          }
        });
      }}>
      <h2>للمنصة نسخة قواعد أحدث</h2>
      <p>
        قواعدكم السارية (رقم <Latin>{ours.version}</Latin>) بُنيت على نسخة المنصة <Latin>{ours.platform_version}</Latin>،
        والمنصة الآن على نسختها <Latin>{notice.platform_version}</Latin>. لم يتغير عندكم شيء، ولا يتغير إلا بمسودة يعتمدها مراجع.
      </p>
      {ours.inferred ? <p className="hint">لم يُسجل رقم نسخة المنصة حين حُفظت قواعدكم؛ استُنتج بأقرب نسخة إليها.</p> : null}
      <Table title="الفروق بين قواعدكم السارية ونسخة المنصة الأحدث" heads={["القاعدة", "من غيّرها", "الفرق", "في المسودة"]}>
        {notice.differences.map((row) => (
          <Row key={row.field} row={row} taken={take.includes(row.field)}
            onTake={(on) => setTake((was) => (on ? [...was, row.field] : was.filter((f) => f !== row.field)))} />
        ))}
      </Table>
      <button type="submit" disabled={busy}>{busy ? "جارٍ الحفظ…" : "إعداد مسودة بالنسخة الأحدث"}</button>
      {outcome}
      {made ? <Result made={made} /> : null}
    </form>
  );
}
