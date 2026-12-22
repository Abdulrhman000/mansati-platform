/**
 * أقفال الفترات (``/evidence?view=locks``، X-11): ما أُقفل من أدلة كل معيار في نطاق القارئ. يقفل مالك
 * المعيار فترة قبل الصياغة، ويفك القفل بسبب يُدوَّن في سجل التدقيق.
 */
import { useCallback, useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { ReadinessNode } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { FrameworkSelect, Select, TextArea, useFrameworks } from "../components/pickers";
import { Field, Latin } from "../components/ui";
import { useQuery } from "../nav";
import { onCriterion } from "../permissions";

interface Criterion {
  key: string;
  code: string;
  title: string | null;
  periods: (string | null)[];
}

/** المعايير التي يقرؤها كاملة، بأقفالها. القفل على المعيار كله، فلا يُعرض لمن يقرأ وحداته وحدها. */
function criteriaOf(nodes: ReadinessNode[]): Criterion[] {
  const found = new Map<string, Criterion>();
  for (const n of nodes) {
    if (n.scope !== "criterion") continue;
    const code = n.criterion_key.slice(n.criterion_key.indexOf(":") + 1);
    const known = found.get(n.criterion_key);
    const title = n.code === code ? n.title_ar : (known?.title ?? null);
    found.set(n.criterion_key, { key: n.criterion_key, code, title, periods: n.locked_periods });
  }
  return [...found.values()];
}

const periodText = (period: string | null) => (period === null ? "كل الفترات" : <Latin>{period}</Latin>);

function Release({ framework, criterion, period, onDone }: {
  framework: string;
  criterion: Criterion;
  period: string | null;
  onDone: (done: string) => void;
}) {
  const { busy, run, outcome } = useAction();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const name = `${criterion.code}، ${period ?? "كل الفترات"}`;
  if (!open)
    return (
      <button type="button" aria-label={`فك القفل: ${name}`} onClick={() => setOpen(true)}>
        فك القفل
      </button>
    );
  return (
    <form aria-label={`فك القفل: ${name}`}
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await excellence.releaseLock(framework, criterion.code, period, reason.trim());
          onDone("فُك القفل، ودُوّن سببه في سجل التدقيق.");
          return null;
        });
      }}>
      <TextArea label="سبب فك القفل" value={reason} onChange={setReason} maxLength={1000} required rows={2} />
      <button type="submit" disabled={busy || !reason.trim()}>
        تأكيد فك القفل
      </button>{" "}
      <button type="button" disabled={busy} onClick={() => setOpen(false)}>
        إلغاء
      </button>
      {outcome}
    </form>
  );
}

function LockForm({ framework, criteria, onDone }: {
  framework: string;
  criteria: Criterion[];
  onDone: (done: string) => void;
}) {
  const { busy, run, outcome } = useAction();
  const [code, setCode] = useState(criteria.length === 1 ? (criteria[0]?.code ?? "") : "");
  const [period, setPeriod] = useState("");
  const save = (event: FormEvent) => {
    event.preventDefault();
    const scope = period.trim() ? `الفترة ${period.trim()}` : "كل الفترات";
    if (!window.confirm(`قفل أدلة المعيار ${code} في ${scope}؟ لا يُضاف فيها دليل ولا يُعتمد حتى يُفك القفل.`)) return;
    void run(async () => {
      const { created } = await excellence.lock(framework, code, period.trim() || null);
      setPeriod("");
      onDone(created ? "أُقفلت الفترة." : "الفترة مقفلة من قبل.");
      return null;
    });
  };
  return (
    <form onSubmit={save} aria-labelledby="lock-title" className="panel">
      <h2 id="lock-title">قفل فترة</h2>
      <div className="filters">
        <Select label="المعيار" value={code} onChange={setCode} empty="اختر المعيار" required
          options={criteria.map((c) => [c.code, c.title ? `${c.code} · ${c.title}` : c.code])} />
        <Field label="الفترة (اختياري)" value={period} onChange={(e) => setPeriod(e.target.value)} maxLength={7}
          latin hint="مثل 2025 أو 2025-Q2 أو 2025-H1 أو 2025-03. بلا فترة يُقفل المعيار كله." />
      </div>
      <button type="submit" disabled={busy || !code}>
        قفل
      </button>
      {outcome}
    </form>
  );
}

export function Locks({ info }: { info: SessionInfo }) {
  const frameworks = useFrameworks(info);
  const [framework, setFramework] = useState(useQuery().get("framework") ?? "");
  // النموذج يُعاد بعد كل تغيير ناجح، فلا يبقى خطأ سابق بجانب خبر نجاح.
  const [{ notice, changes }, setDone] = useState<{ notice: string | null; changes: number }>({ notice: null, changes: 0 });
  const readiness = useLoad(useCallback(() => excellence.readiness(framework), [framework]), framework !== "");
  const done = (text: string) => {
    setDone({ notice: text, changes: changes + 1 });
    readiness.reload();
  };
  return (
    <>
      <h1>أقفال الفترات</h1>
      <p>
        القفل يثبّت أدلة معيار قبل الصياغة: لا يُضاف دليل تاريخه في الفترة المقفلة ولا يُعتمد، ويبقى رفع بديل
        لدليل معتمد متاحاً. دليل بلا تاريخ يُحسب بيوم رفعه.
      </p>
      <FrameworkSelect of={frameworks} value={framework} onChange={(id) => { setFramework(id); setDone({ notice: null, changes }); }} />
      <p role="status">{notice}</p>
      {framework ? (
        <Loadable of={readiness}>
          {({ nodes }) => {
            const criteria = criteriaOf(nodes);
            const lockable = criteria.filter((c) => onCriterion(info, "evidence.lock", c.key));
            const locked = criteria.flatMap((c) => c.periods.map((period) => ({ c, period })));
            if (criteria.length === 0) return <p>القفل على المعيار كله، ونطاقك وحدات بعينها.</p>;
            return (
              <>
                {locked.length === 0 ? (
                  <p>لا فترة مقفلة في معايير نطاقك.</p>
                ) : (
                  <div className="scroll">
                    <table>
                      <caption>الفترات المقفلة</caption>
                      <thead>
                        <tr>
                          <th scope="col">المعيار</th>
                          <th scope="col">الفترة</th>
                          <th scope="col">الإجراء</th>
                        </tr>
                      </thead>
                      <tbody>
                        {locked.map(({ c, period }) => (
                          <tr key={`${c.key}:${period}`}>
                            <th scope="row">
                              <Latin>{c.code}</Latin>
                              {c.title ? <> · <bdi>{c.title}</bdi></> : null}
                            </th>
                            <td>{periodText(period)}</td>
                            <td>
                              {onCriterion(info, "evidence.unlock", c.key) ? (
                                <Release framework={framework} criterion={c} period={period} onDone={done} />
                              ) : (
                                "يفكه مالك المعيار"
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
                {lockable.length ? (
                  <LockForm key={`${framework}:${changes}`} framework={framework} criteria={lockable} onDone={done} />
                ) : (
                  <p>يقفل الفترات مالك المعيار.</p>
                )}
              </>
            );
          }}
        </Loadable>
      ) : null}
    </>
  );
}
