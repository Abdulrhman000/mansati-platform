/** الخريطة ثنائية الأبعاد: قطاع ← إدارة ← قسم ← وكيل، بصناديق متداخلة. الحالة بنصها، واللون زيادة. */
import { useCallback, useState } from "react";
import { cockpit } from "../api/cockpit";
import type { AgentSpot, MapUnit, Reached, UnitMap } from "../api/cockpit";
import { Loadable, useAction, useLoad } from "../components/async";
import { AgentFigures, FigureRow } from "../components/proof";
import { ShortId } from "../components/pickers";
import { Latin, Link } from "../components/ui";
import { AGENT_STATUS, GAP_TYPES, RECORD_KINDS, SEVERITY, STUDY_FIGURES, UNIT_LEVELS, labelOf } from "../labels";
import type { RecordFigure, Ripple } from "../api/cockpit";
import { withQuery } from "../nav";
import { formatDateTime } from "../strings";

interface Picked {
  unit: string | null;
  agent: AgentSpot | null;
}

function UnitBox({ unit, map, picked, onPick }: {
  unit: MapUnit;
  map: UnitMap;
  picked: string | null;
  onPick: (id: string) => void;
}) {
  const below = map.units.filter((u) => u.parent_id === unit.id);
  return (
    <li className={`unit ${unit.state}`}>
      <button type="button" className="link-button" aria-expanded={picked === unit.id} onClick={() => onPick(unit.id)}>
        {labelOf(UNIT_LEVELS, unit.level)}: {unit.name_ar}
      </button>
      <span className={`tag ${unit.state}`}>{unit.state_ar}</span>
      {unit.agents?.length ? (
        <span className="hint">
          {" "}وكلاء: <Latin>{unit.agents.length}</Latin>
        </span>
      ) : null}
      {below.length ? (
        <ul className="units">
          {below.map((u) => (
            <UnitBox key={u.id} unit={u} map={map} picked={picked} onPick={onPick} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

function Reach({ title, rows }: { title: string; rows: Reached[] }) {
  if (rows.length === 0) return null;
  return (
    <div className="scroll">
      <table>
        <caption>{title}</caption>
        <thead>
          <tr>
            <th scope="col">الاسم</th>
            <th scope="col">الاتجاه</th>
            <th scope="col">المسافة</th>
            <th scope="col">المسار</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.direction}:${r.kind}:${r.code}`}>
              <td>
                {labelOf(RECORD_KINDS, r.kind)}: {r.name_ar}
              </td>
              <td>{r.direction === "downstream" ? "قد يصل إليها أثر التغيير" : "قد يأتي أثرها إلى هذه الوحدة"}</td>
              <td>
                <Latin>{r.distance}</Latin>
              </td>
              <td>
                <Latin>{r.path.join(" > ")}</Latin>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function UnitDrawer({ unit, map, onAgent }: { unit: MapUnit; map: UnitMap; onAgent: (a: AgentSpot) => void }) {
  const action = useAction();
  const [ripple, setRipple] = useState<Ripple | null>(null);
  const names = new Map(map.units.map((u) => [u.id, u.name_ar]));
  return (
    <section className="panel" aria-labelledby="unit-title">
      <h3 id="unit-title">
        {unit.name_ar} <Latin>{unit.code}</Latin>
      </h3>
      <p>{unit.state_ar}</p>
      {unit.gaps?.length ? (
        <ul>
          {unit.gaps.map((g) => (
            <li key={g.id}>
              <Link to={withQuery("/gaps", { framework: g.framework_id })}>{labelOf(GAP_TYPES, g.type)}</Link>، الشدة:{" "}
              {labelOf(SEVERITY, g.severity)}
              {g.node_code ? <>، البند <Latin>{g.node_code}</Latin></> : null}، سجل القرار <ShortId id={g.decision_record_id} />
            </li>
          ))}
        </ul>
      ) : null}
      {unit.links.length ? (
        <p>
          علاقات مسجلة: {unit.links.map((k) => `${labelOf(RECORD_KINDS, k.kind)} ${names.get(k.unit_id) ?? ""}`).join("، ")}
        </p>
      ) : null}
      {unit.agents?.length ? <Agents of={unit.agents} onAgent={onAgent} /> : null}
      <button type="button" disabled={action.busy}
        onClick={() => void action.run(async () => { setRipple(await cockpit.ripple(unit.id)); return null; })}>
        ماذا لو تغيّرت هذه الوحدة؟
      </button>
      {action.outcome}
      {ripple ? (
        <section aria-label="محاكاة أثر التغيير" className="note">
          <p>
            <strong>{ripple.simulation.label_ar}</strong> (المحرك{" "}
            <Latin>{`${ripple.simulation.engine_id} ${ripple.simulation.engine_version}`}</Latin>)
          </p>
          {ripple.hidden_ar ? <p>{ripple.hidden_ar}</p> : null}
          {ripple.affected.length + ripple.records.length === 0 ? <p>لا علاقة مسجلة لهذه الوحدة بغيرها.</p> : null}
          <Reach title="وحدات مرتبطة" rows={ripple.affected} />
          <Reach title="اختصاصات وإجراءات مرتبطة" rows={ripple.records} />
          <p>مقدار الأثر: غير مقيس. {ripple.amount_reason_ar}</p>
        </section>
      ) : null}
    </section>
  );
}

const Agents = ({ of, onAgent }: { of: AgentSpot[]; onAgent: (a: AgentSpot) => void }) => (
  <ul>
    {of.map((a) => (
      <li key={a.id}>
        <button type="button" className="link-button" onClick={() => onAgent(a)}>
          {a.name_ar}
        </button>{" "}
        <Latin>{a.code}</Latin>، {labelOf(AGENT_STATUS, a.status)}، نضج <Latin>{a.maturity_level}</Latin>، {a.autonomy.label_ar}
      </li>
    ))}
  </ul>
);

function AgentDrawer({ agent }: { agent: AgentSpot }) {
  const card = useLoad(useCallback(() => cockpit.agentCard(agent.id), [agent.id]));
  const studies = useLoad(useCallback(() => cockpit.agentStudies(agent.id), [agent.id]));
  return (
    <section className="panel" aria-labelledby="agent-title">
      <h3 id="agent-title">
        {agent.name_ar} <Latin>{agent.code}</Latin>
      </h3>
      <p>
        الحالة: {labelOf(AGENT_STATUS, agent.status)}، النضج <Latin>{agent.maturity_level}</Latin>، الاستقلالية: {agent.autonomy.label_ar}
      </p>
      <Loadable of={card}>{(data) => <AgentFigures card={data} />}</Loadable>
      <h4>دراسات التطوير</h4>
      <Loadable of={studies}>
        {(data) => (
          <dl className="facts">
            {Object.entries(STUDY_FIGURES).map(([key, name]) => (
              <FigureRow key={key} name={name} of={data[key] as RecordFigure} />
            ))}
          </dl>
        )}
      </Loadable>
    </section>
  );
}

function Atlas({ map }: { map: UnitMap }) {
  const [picked, setPicked] = useState<Picked>({ unit: null, agent: null });
  const roots = map.units.filter((u) => u.parent_id === null);
  const unit = map.units.find((u) => u.id === picked.unit);
  const onAgent = (agent: AgentSpot) => setPicked((p) => ({ ...p, agent }));
  return (
    <>
      {map.hidden_ar ? <p className="note">{map.hidden_ar}</p> : null}
      {map.gaps.available ? (
        <>
          {map.gaps.runs.map((r) => (
            <p key={r.framework_id} className="hint">
              {r.name_ar}: آخر حساب <bdi>{formatDateTime(r.computed_at)}</bdi>
              {r.stale ? "، وتغيّر ما حُسبت به فأعد الحساب" : ""}
              {r.partial ? "، بما في نطاقك وحده" : ""}
            </p>
          ))}
          {map.gaps.never_run_ar.map((n) => (
            <p key={n} className="hint">{n}: لم تُحسب فجواته بعد</p>
          ))}
          {map.gaps.unplaced ? (
            <p>
              فجوات لا تخص وحدة ظاهرة بعينها: <Latin>{map.gaps.unplaced}</Latin>
            </p>
          ) : null}
        </>
      ) : (
        <p>الفجوات: {map.gaps.reason_ar}</p>
      )}
      {map.agents.available ? null : <p>الوكلاء: {map.agents.reason_ar}</p>}
      {map.units.length === 0 ? <p>لا وحدات في الهيكل بعد.</p> : null}
      <ul className="units atlas" aria-label="خريطة الوحدات">
        {roots.map((u) => (
          <UnitBox key={u.id} unit={u} map={map} picked={picked.unit}
            onPick={(id) => setPicked({ unit: picked.unit === id ? null : id, agent: null })} />
        ))}
      </ul>
      {map.agents.available && map.agents.unplaced.length ? (
        <>
          <h3>وكلاء بلا وحدة ظاهرة</h3>
          <Agents of={map.agents.unplaced} onAgent={onAgent} />
        </>
      ) : null}
      {unit ? <UnitDrawer key={unit.id} unit={unit} map={map} onAgent={onAgent} /> : null}
      {picked.agent ? <AgentDrawer key={picked.agent.id} agent={picked.agent} /> : null}
    </>
  );
}

export function UnitMapPanel() {
  const loaded = useLoad(cockpit.map);
  return (
    <section aria-labelledby="map-title">
      <h2 id="map-title">خريطة الوحدات</h2>
      <Loadable of={loaded}>{(map) => <Atlas map={map} />}</Loadable>
    </section>
  );
}
