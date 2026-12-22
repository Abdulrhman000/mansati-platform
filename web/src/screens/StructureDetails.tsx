/**
 * اختصاصات الوحدة وإجراءاتها وخطوات كل إجراء بمصفوفة RACI (C2، DS-02.R001). علامة المراجعة يضعها
 * الخادم على تعيين تغيّر البناء تحته؛ العرض يذكرها بسببها ولا يرفعها: ترفعها مصفوفة يُعاد إدخالها.
 */
import { useCallback, useState } from "react";
import { organization } from "../api/organization";
import type { Sop, Step } from "../api/organization";
import { Loadable, useLoad } from "../components/async";
import { Latin } from "../components/ui";
import { RACI_REVIEW, RACI_ROLES, TASK_CLASSES, labelOf } from "../labels";

type Names = ReadonlyMap<string, string>;

function Raci({ step, positions }: { step: Step; positions: Names }) {
  if (step.raci.length === 0) return <>لا تعيين لهذه الخطوة</>;
  return (
    <ul>
      {step.raci.map((r) => (
        <li key={`${r.role}:${r.position_id}`}>
          {labelOf(RACI_ROLES, r.role)} (<Latin>{r.role}</Latin>):{" "}
          {positions.has(r.position_id) ? <bdi>{positions.get(r.position_id)}</bdi> : <Latin>{r.position_code}</Latin>}
          {r.needs_review ? (
            <> <span className="tag medium">ينتظر المراجعة: {labelOf(RACI_REVIEW, r.review_reason ?? "")}</span></>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function Steps({ id, positions }: { id: string; positions: Names }) {
  const sop = useLoad(useCallback(() => organization.sop(id), [id]));
  return (
    <Loadable of={sop}>
      {({ code, steps }) =>
        steps.length === 0 ? <p>لا خطوات مسجلة لهذا الإجراء.</p> : (
          <div className="scroll">
            <table>
              <caption>خطوات الإجراء <Latin>{code}</Latin></caption>
              <thead>
                <tr>{["الخطوة", "نوع المهمة", "الاختصاص", "المسؤوليات"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
              </thead>
              <tbody>
                {steps.map((s) => (
                  <tr key={s.id}>
                    <th scope="row"><Latin>{s.step_no}</Latin> · <bdi>{s.title_ar}</bdi></th>
                    <td>{labelOf(TASK_CLASSES, s.task_class)}</td>
                    <td><Latin>{s.mandate_code}</Latin></td>
                    <td><Raci step={s} positions={positions} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      }
    </Loadable>
  );
}

/** الإجراءات بعناوينها؛ خطوات كل إجراء تُطلب حين يُفتح. */
export function Sops({ rows, positions }: { rows: Sop[]; positions: Names }) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <ul>
      {rows.map((s) => (
        <li key={s.id}>
          <button type="button" className="link-button" aria-expanded={open === s.id} onClick={() => setOpen(open === s.id ? null : s.id)}>
            <Latin>{s.code}</Latin> <bdi>{s.title_ar}</bdi>
          </button>
          {s.needs_review ? <> <span className="tag medium">تعيينات تنتظر المراجعة: {s.needs_review}</span></> : null}
          {open === s.id ? <Steps id={s.id} positions={positions} /> : null}
        </li>
      ))}
    </ul>
  );
}

function Mandates({ unit, name, sops, positions }: { unit: string; name: string; sops: Sop[]; positions: Names }) {
  const doc = useLoad(useCallback(() => organization.unit(unit), [unit]));
  return (
    <Loadable of={doc}>
      {({ mandates }) => (
        <section aria-label={`اختصاصات ${name} وإجراءاتها`} className="note">
          <p>الاختصاصات</p>
          {mandates.length ? (
            <ul>{mandates.map((m) => <li key={m.code}><Latin>{m.code}</Latin> <bdi>{m.text_ar}</bdi></li>)}</ul>
          ) : <p className="hint">لا اختصاصات مسجلة.</p>}
          <p>الإجراءات</p>
          {sops.length ? <Sops rows={sops} positions={positions} /> : <p className="hint">لا إجراءات مسجلة.</p>}
        </section>
      )}
    </Loadable>
  );
}

export function UnitDetails(props: { unit: string; name: string; sops: Sop[]; positions: Names }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="link-button" aria-expanded={open} aria-label={`الاختصاصات والإجراءات: ${props.name}`}
        onClick={() => setOpen(!open)}>
        الاختصاصات والإجراءات
      </button>
      {open ? <Mandates {...props} /> : null}
    </>
  );
}
