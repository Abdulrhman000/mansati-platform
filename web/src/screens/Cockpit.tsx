/** غرفة القيادة (C30، T-211): بطاقات العائد والجاهزية، والخريطة، و«ماذا لو». الأرقام من الخادم كما هي. */
import { useCallback, useId, useState } from "react";
import { cockpit } from "../api/cockpit";
import type { Cards, Figure } from "../api/cockpit";
import type { SessionInfo } from "../api/identity";
import { Loadable, useLoad } from "../components/async";
import { EntryPicker, FigureProof } from "../components/proof";
import { Field, Latin, Link } from "../components/ui";
import { BASES, NOT_COUNTED } from "../labels";
import { withQuery } from "../nav";
import { UnitMapPanel } from "./CockpitMap";
import { ReadinessTrialPanel } from "./CockpitTrial";
import { formatDateTime } from "../strings";

/** عزل اتجاهي داخل نص لا يقبل عناصر (وصف الحقل). */
const ltr = (text: string) => `\u2066${text}\u2069`;

function FigureCard({ figure }: { figure: Figure }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const sourced = figure.entry_ids.length > 0 || figure.record !== null;
  return (
    <li className="panel">
      <h4 id={id}>{figure.label_ar}</h4>
      {figure.value === null ? (
        <p>
          <strong>غير مقيس</strong>: {figure.reason_ar}
        </p>
      ) : (
        <p className="figure">
          <Latin>{figure.value}</Latin> {figure.unit_ar}
        </p>
      )}
      {figure.value === null || figure.basis === "none" ? null : (
        <p className="hint">
          {figure.basis_ar.startsWith(BASES[figure.basis] ?? "") ? null : `${BASES[figure.basis] ?? ""}: `}
          {figure.basis_ar}
        </p>
      )}
      {sourced ? (
        <button type="button" aria-expanded={open} aria-describedby={id} onClick={() => setOpen(!open)}>
          {open ? "إخفاء المصدر" : "مصدر الرقم"}
        </button>
      ) : null}
      {open ? <FigureProof figure={figure} /> : null}
    </li>
  );
}

const Figures = ({ of }: { of: Figure[] }) => (
  <ul className="cards grid">
    {of.map((f) => (
      <FigureCard key={f.key} figure={f} />
    ))}
  </ul>
);

function Returns({ of }: { of: Cards["returns"] }) {
  return (
    <section aria-labelledby="returns">
      <h2 id="returns">العائد</h2>
      {of.available ? (
        <>
          {of.hidden_ar ? <p className="note">{of.hidden_ar}</p> : null}
          <Figures of={of.figures} />
          {(["pending", "lapsed", "partial"] as const).map((k) =>
            of.not_counted[k].length ? (
              <details key={k}>
                <summary>
                  {NOT_COUNTED[k]} (<Latin>{of.not_counted[k].length}</Latin>)
                </summary>
                <EntryPicker ids={of.not_counted[k]} />
              </details>
            ) : null,
          )}
        </>
      ) : (
        <p>{of.reason_ar}</p>
      )}
    </section>
  );
}

function Readiness({ of }: { of: Cards["readiness"] }) {
  return (
    <section aria-labelledby="readiness">
      <h2 id="readiness">الجاهزية</h2>
      {!of.available ? <p>{of.reason_ar}</p> : null}
      {of.available && of.frameworks.length === 0 ? <p>لا إطار منشوراً في هذه الجهة بعد.</p> : null}
      {of.available
        ? of.frameworks.map((fw) => (
            <section key={fw.framework_id} aria-label={fw.name_ar}>
              <h3>{fw.name_ar}</h3>
              {fw.computed_at ? (
                <p className="hint">
                  آخر حساب: <bdi>{formatDateTime(fw.computed_at)}</bdi>
                  {fw.partial ? "، والأعداد لما في نطاقك وحده" : ""}
                </p>
              ) : null}
              {fw.notes_ar.map((n) => (
                <p key={n} className="note">
                  {n}
                </p>
              ))}
              <Figures of={fw.figures} />
              <Link to={withQuery("/gaps", { framework: fw.framework_id })}>فجوات هذا الإطار</Link>
            </section>
          ))
        : null}
    </section>
  );
}

export function Cockpit({ info }: { info: SessionInfo }) {
  const [typed, setTyped] = useState("");
  const [period, setPeriod] = useState("");
  const loaded = useLoad(useCallback(() => cockpit.cards(period), [period]));
  return (
    <>
      <h1>غرفة القيادة</h1>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setPeriod(typed.trim());
        }}
      >
        <Field label="المدة" latin maxLength={7} value={typed} onChange={(e) => setTyped(e.target.value)}
          hint={`سنة ${ltr("2026")}، أو نصف ${ltr("2026-H1")}، أو ربع ${ltr("2026-Q1")}، أو شهر ${ltr("2026-03")}. الفارغ: السنة الحالية.`} />
        <button type="submit">عرض</button>
      </form>
      <Loadable of={loaded}>
        {(data) => (
          <>
            <p>
              من <Latin>{data.from}</Latin> إلى <Latin>{data.to}</Latin>
              {data.open ? "، والمدة لم تنتهِ بعد" : ""}
            </p>
            <Returns of={data.returns} />
            <Readiness of={data.readiness} />
          </>
        )}
      </Loadable>
      <UnitMapPanel />
      <ReadinessTrialPanel info={info} />
      <p>
        <Link to="/approvals">ما ينتظر قرارك</Link>
      </p>
    </>
  );
}
