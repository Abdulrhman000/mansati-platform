/**
 * سجل التدقيق للقراءة (C10، DS-11.R013): من الأحدث، بمرشحاته، بصلاحية ``audit.read`` على الجهة. الخادم
 * يحجب الفاعل عمن لا يملك قراءته، ويسجل القراءة التي تكشفه، فالمرشحات تُطبق بزر لا مع كل حرف.
 */
import { useCallback, useState } from "react";
import { oversight } from "../api/oversight";
import type { AuditEvent } from "../api/oversight";
import type { SessionInfo } from "../api/identity";
import { Loadable, useLoad } from "../components/async";
import { Select, ShortId } from "../components/pickers";
import { Field, Latin } from "../components/ui";
import { ACTOR_TYPES, AUDIT_OUTCOMES, labelOf } from "../labels";
import { canForTenant } from "../permissions";
import { formatDateTime } from "../strings";

const EMPTY = { action: "", resource_type: "", actor_type: "", since: "", until: "" };

/** بداية اليوم بتوقيت القارئ، بمنطقته الزمنية؛ ``days`` لنهاية المدى غير المشمولة. */
function dayStart(day: string, days = 0): string {
  if (!day) return "";
  const at = new Date(`${day}T00:00:00`);
  at.setDate(at.getDate() + days);
  return at.toISOString();
}

function Row({ event }: { event: AuditEvent }) {
  const details = Object.entries(event.details ?? {});
  return (
    <tr>
      <th scope="row"><Latin>{event.seq}</Latin></th>
      <td><bdi>{formatDateTime(event.occurred_at)}</bdi></td>
      <td>
        {labelOf(ACTOR_TYPES, event.actor.type)}: <Latin>{event.actor.id}</Latin>
        {event.actor.ip ? <>، <Latin>{event.actor.ip}</Latin></> : null}
      </td>
      <td><Latin>{event.action}</Latin></td>
      <td><Latin>{event.resource.type}</Latin>{event.resource.id ? <> <ShortId id={event.resource.id} /></> : null}</td>
      <td>{labelOf(AUDIT_OUTCOMES, event.outcome)}</td>
      <td>
        {details.length ? (
          <details>
            <summary>عرض</summary>
            <ul>{details.map(([k, v]) => <li key={k}><Latin>{k}: {typeof v === "string" ? v : JSON.stringify(v)}</Latin></li>)}</ul>
          </details>
        ) : "—"}
      </td>
    </tr>
  );
}

function Events({ info }: { info: SessionInfo }) {
  const [form, setForm] = useState(EMPTY);
  const [filter, setFilter] = useState(EMPTY);
  const [cursors, setCursors] = useState<number[]>([]); // مؤشر كل صفحة بعد الأولى
  const cursor = cursors.at(-1);
  const page = useLoad(useCallback(() => oversight.audit({
    action: filter.action, resource_type: filter.resource_type, actor_type: filter.actor_type,
    since: dayStart(filter.since), until: dayStart(filter.until, 1), cursor: cursor ? String(cursor) : "",
  }), [filter, cursor]));
  const set = (key: keyof typeof EMPTY) => (value: string) => setForm((f) => ({ ...f, [key]: value }));
  return (
    <>
      {canForTenant(info, "audit.personal.read") ? <p className="hint">يظهر لك الفاعل بمعرّفه وعنوانه، وتُسجل هذه القراءة في السجل نفسه.</p> : null}
      <form aria-label="مرشحات السجل" className="panel"
        onSubmit={(e) => { e.preventDefault(); setCursors([]); setFilter({ ...form, action: form.action.trim(), resource_type: form.resource_type.trim() }); }}>
        <div className="filters">
          <Field label="رمز الإجراء" latin value={form.action} hint="كاملاً، مثل framework.published" onChange={(e) => set("action")(e.target.value)} />
          <Field label="نوع المورد" latin value={form.resource_type} hint="كاملاً، مثل framework" onChange={(e) => set("resource_type")(e.target.value)} />
          <Select label="نوع الفاعل" value={form.actor_type} empty="الكل" options={Object.entries(ACTOR_TYPES)} onChange={set("actor_type")} />
          <Field label="من يوم" type="date" value={form.since} onChange={(e) => set("since")(e.target.value)} />
          <Field label="إلى يوم" type="date" min={form.since} value={form.until} onChange={(e) => set("until")(e.target.value)} />
        </div>
        <button type="submit">تطبيق</button>
      </form>
      <Loadable of={page}>
        {({ items, next_cursor: next, masked }) => (
          <>
            {masked ? <p className="hint">معرّف الفاعل وعنوانه محجوبان عن دورك ويظهران نجوماً.</p> : null}
            {items.length === 0 ? <p>لا أحداث بهذا الوصف.</p> : (
              <div className="scroll">
                <table>
                  <caption>الأحداث، من الأحدث</caption>
                  <thead>
                    <tr>{["الرقم", "الوقت", "الفاعل", "الإجراء", "المورد", "النتيجة", "التفاصيل"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
                  </thead>
                  <tbody>{items.map((e) => <Row key={e.id} event={e} />)}</tbody>
                </table>
              </div>
            )}
            <nav aria-label="صفحات السجل">
              <button type="button" disabled={cursors.length === 0} onClick={() => setCursors(cursors.slice(0, -1))}>الأحدث</button>{" "}
              <button type="button" disabled={next === null} onClick={() => next !== null && setCursors([...cursors, next])}>الأقدم</button>
            </nav>
          </>
        )}
      </Loadable>
    </>
  );
}

export function Audit({ info }: { info: SessionInfo }) {
  return (
    <>
      <h1>سجل التدقيق</h1>
      {canForTenant(info, "audit.read") ? <Events info={info} /> : <p>قراءة السجل لمدير النظام أو لمراجع على الجهة كلها.</p>}
    </>
  );
}
