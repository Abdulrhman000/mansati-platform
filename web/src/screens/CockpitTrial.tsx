/** «ماذا لو» على الجاهزية: المحرك في الخادم يعيد حساب آخر سجل بأدلة فرضية، ولا يُحفظ شيء. */
import { useCallback, useState } from "react";
import { cockpit } from "../api/cockpit";
import type { ReadinessTrial } from "../api/cockpit";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { FrameworkSelect, ShortId, useFrameworks } from "../components/pickers";
import { Latin } from "../components/ui";
import { can } from "../permissions";

const LIMIT = 200;

function Result({ of }: { of: ReadinessTrial }) {
  const { before, after, reason_ar } = of.coverage;
  return (
    <section aria-label="نتيجة المحاكاة" className="panel">
      <p>
        <strong>{of.simulation.label_ar}</strong> (المحرك{" "}
        <Latin>{`${of.simulation.engine_id} ${of.simulation.engine_version}`}</Latin> على سجل القرار{" "}
        <ShortId id={of.base.decision_record_id} />)
      </p>
      <dl className="facts">
        <div>
          <dt>البنود المستوفاة</dt>
          <dd>
            الآن <Latin>{of.covered_criteria.before}</Latin>، وفي المحاكاة <Latin>{of.covered_criteria.after}</Latin>، من{" "}
            <Latin>{of.measured_criteria}</Latin> مقيسة
          </dd>
        </div>
        <div>
          <dt>تغطية متطلبات الأدلة (من 0 إلى 1)</dt>
          <dd>
            {after === null ? reason_ar : <>الآن <Latin>{before ?? "غير مقيسة"}</Latin>، وفي المحاكاة <Latin>{after}</Latin>. ليست درجة في جائزة</>}
          </dd>
        </div>
      </dl>
      {of.already_satisfied ? (
        <p>
          متطلبات اخترتها وهي مستوفاة أصلاً: <Latin>{of.already_satisfied}</Latin>
        </p>
      ) : null}
      {of.nodes.length ? (
        <ul>
          {of.nodes.map((n) => (
            <li key={n.code}>
              البند <Latin>{n.code}</Latin>: مستوفى <Latin>{n.satisfied_before}</Latin> ثم{" "}
              <Latin>{n.satisfied_after}</Latin> من <Latin>{n.requirements}</Latin>
            </li>
          ))}
        </ul>
      ) : null}
      <p className="hint">{of.unchanged_ar}</p>
    </section>
  );
}

function Trial({ framework }: { framework: string }) {
  const nodes = useLoad(useCallback(() => excellence.readiness(framework), [framework]));
  const [chosen, setChosen] = useState<string[]>([]);
  const [result, setResult] = useState<ReadinessTrial | null>(null);
  const action = useAction();
  const toggle = (id: string) => {
    setResult(null);
    setChosen((c) => (c.includes(id) ? c.filter((x) => x !== id) : [...c, id]));
  };
  return (
    <Loadable of={nodes}>
      {(data) => (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void action.run(async () => {
              setResult(await cockpit.tryReadiness(framework, chosen));
              return null;
            });
          }}
        >
          <fieldset>
            <legend>ماذا لو اعتُمد دليل لهذه المتطلبات؟</legend>
            {data.nodes.flatMap((n) =>
              n.requirements.map((r) => (
                <label key={r.requirement_id} className="choice">
                  <input type="checkbox" checked={chosen.includes(r.requirement_id)}
                    onChange={() => toggle(r.requirement_id)} />
                  <span>
                    <Latin>{n.code}</Latin> {r.description_ar}
                  </span>
                </label>
              )),
            )}
          </fieldset>
          <button type="submit" disabled={action.busy || chosen.length === 0 || chosen.length > LIMIT}>
            تشغيل المحاكاة
          </button>
          {action.outcome}
          {result ? <Result of={result} /> : null}
        </form>
      )}
    </Loadable>
  );
}

export function ReadinessTrialPanel({ info }: { info: SessionInfo }) {
  const frameworks = useFrameworks(info);
  const [framework, setFramework] = useState("");
  if (!can(info, "gap.read") || !can(info, "evidence.read")) return null;
  return (
    <section aria-labelledby="trial-title">
      <h2 id="trial-title">ماذا لو: الجاهزية</h2>
      <FrameworkSelect of={frameworks} value={framework} onChange={setFramework} />
      {framework ? <Trial key={framework} framework={framework} /> : null}
    </section>
  );
}
