/**
 * القدرات والباقة (C15، DS-12.R014): الباقة وحدودها، وما يعمل من قدراتها. الواجهة ``PATCH`` لمدير النظام،
 * فيفعّل قدرة أو يوقفها أو يضبط نمطها وسقفها ضمن باقته. خارج الباقة يُعرض ولا يُفعّل. نمط العتبة يُعرض
 * بقاعدته ولا يُنشأ من هنا.
 */
import { useState } from "react";
import { oversight } from "../api/oversight";
import type { Capability, Entitlements } from "../api/oversight";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { Select } from "../components/pickers";
import { Field, Latin, Status } from "../components/ui";
import { ACTIVATIONS, CAPABILITIES, CONNECTORS, DEPLOYMENTS, ENTITLEMENT_PROBLEMS, LICENSE_STATES, PACKS, QUOTAS, labelOf } from "../labels";
import { canForTenant } from "../permissions";

const number = (n: number | null) => (n === null ? "بلا حد" : <Latin>{n.toLocaleString("en-US")}</Latin>);
const names = (labels: Parameters<typeof labelOf>[0], keys: string[]) => keys.map((k) => labelOf(labels, k)).join("، ") || "لا شيء";

function Edit({ of, onSaved }: { of: Capability; onSaved: () => void }) {
  const [enabled, setEnabled] = useState(of.enabled);
  const [activation, setActivation] = useState(of.activation);
  // الخادم يعيد السقف النافذ؛ ما ساوى سقف الباقة لم يُضبط له سقف أدنى.
  const own = of.monthly_token_cap === of.cap_ceiling ? null : of.monthly_token_cap;
  const [cap, setCap] = useState(own === null ? "" : String(own));
  const { busy, run, outcome } = useAction();
  const tokens = cap === "" ? null : Number(cap);
  const body = {
    ...(enabled === of.enabled ? {} : { enabled }),
    ...(activation === of.activation ? {} : { activation }),
    ...(tokens === own ? {} : { monthly_token_cap: tokens }),
  };
  const name = labelOf(CAPABILITIES, of.name);
  return (
    <details>
      <summary>ضبط {name}</summary>
      <form aria-label={`ضبط ${name}`}
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => { await oversight.setCapability(of.name, body); onSaved(); return "حُفظ الضبط."; });
        }}>
        <p>
          <label><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> مفعّلة</label>
        </p>
        <Select label="نمط التشغيل" value={activation} onChange={setActivation}
          options={of.activations.filter((a) => a !== "threshold" || a === of.activation).map((a) => [a, labelOf(ACTIVATIONS, a)])} />
        <Field label="السقف الشهري للرموز" type="number" min={0} step={1} {...(of.cap_ceiling === null ? {} : { max: of.cap_ceiling })} value={cap}
          onChange={(e) => setCap(e.target.value)} hint="الفارغ يعني سقف الباقة." />
        <button type="submit" disabled={busy || Object.keys(body).length === 0}>{busy ? "جارٍ الحفظ…" : "حفظ"}</button>
        {outcome}
      </form>
    </details>
  );
}

function Row({ of, manage, onSaved }: { of: Capability; manage: boolean; onSaved: () => void }) {
  const { threshold } = of;
  return (
    <tr>
      <th scope="row">{labelOf(CAPABILITIES, of.name)}</th>
      <td>{of.enabled ? "مفعّلة" : "موقوفة"}</td>
      <td>
        {labelOf(ACTIVATIONS, of.activation)}
        {threshold ? <> (<Latin>{threshold.metric} {threshold.direction === "above" ? ">" : "<"} {threshold.value}</Latin>)</> : null}
      </td>
      <td>{number(of.monthly_token_cap ?? of.cap_ceiling)}</td>
      {manage ? <td><Edit key={JSON.stringify(of)} of={of} onSaved={onSaved} /></td> : null}
    </tr>
  );
}

function Tier({ of }: { of: Entitlements }) {
  const rows = [
    ["الباقة", of.tier_name_ar ?? "غير محددة"],
    ["حالة الرخصة", labelOf(LICENSE_STATES, of.license_state)],
    ["الحزم المفعّلة", names(PACKS, of.packs)],
    ["الموصلات", names(CONNECTORS, of.connectors)],
    ["بيئات التشغيل", names(DEPLOYMENTS, of.deployment)],
  ] as const;
  return (
    <section aria-labelledby="tier-title">
      <h2 id="tier-title">الباقة وحدودها</h2>
      {of.problem ? <Status>{labelOf(ENTITLEMENT_PROBLEMS, of.problem)}</Status> : null}
      <dl className="facts">
        {rows.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}
        {Object.entries(of.quotas).map(([name, value]) => <div key={name}><dt>{labelOf(QUOTAS, name)}</dt><dd>{number(value)}</dd></div>)}
      </dl>
    </section>
  );
}

export function Capabilities({ info }: { info: SessionInfo }) {
  const allowed = canForTenant(info, "capability.read");
  const manage = canForTenant(info, "capability.manage");
  const loaded = useLoad(oversight.capabilities, allowed);
  return (
    <>
      <h1>القدرات والباقات</h1>
      {allowed ? null : <p>القدرات والباقة لمدير النظام.</p>}
      <Loadable of={loaded}>
        {(data) => (
          <>
            <Tier of={data} />
            <h2>القدرات</h2>
            {data.capabilities.length === 0 ? <p>لا قدرات متاحة الآن.</p> : (
              <div className="scroll">
                <table>
                  <caption>قدرات الباقة</caption>
                  <thead>
                    <tr>{["القدرة", "الحال", "نمط التشغيل", "السقف الشهري للرموز", ...(manage ? ["الضبط"] : [])].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
                  </thead>
                  <tbody>{data.capabilities.map((c) => <Row key={c.name} of={c} manage={manage} onSaved={loaded.reload} />)}</tbody>
                </table>
              </div>
            )}
            {data.outside_tier.length ? <p>خارج باقتك، وتحتاج ترقيتها: {names(CAPABILITIES, data.outside_tier)}.</p> : null}
          </>
        )}
      </Loadable>
    </>
  );
}
