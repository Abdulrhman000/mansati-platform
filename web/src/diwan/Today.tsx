/** «اليوم»: ما ينتظر المستخدم أولاً. كل سطر مما أعاده الخادم، وما تعذرت قراءته يُقال. */
import { cockpit } from "../api/cockpit";
import type { Inbox } from "../api/cockpit";
import { useLoad } from "../components/async";
import type { Loaded } from "../components/async";
import { Latin, Link } from "../components/ui";
import { formatDay } from "./dates";
import { Read } from "./feedback";

function Decisions({ of }: { of: Inbox }) {
  const waiting = of.groups.filter((g) => g.available && (g.total ?? 0) > 0);
  const closed = of.groups.some((g) => !g.available);
  return (
    <>
      {waiting.length ? (
        <ul className="dw-rows">
          {waiting.map((g) => (
            <li key={g.kind}>
              <div>
                <h3>{g.title_ar}</h3>
                <p>
                  تنتظر قرارك: <Latin>{g.total}</Latin>
                  {g.items[0] ? <>. أقدمها منذ <bdi>{formatDay(g.items[0].since)}</bdi></> : null}
                </p>
              </div>
              <Link to="/approvals">افتح للبت</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="dw-empty">لا قرار ينتظرك الآن.</p>
      )}
      {closed ? (
        <p className="dw-quiet">
          أقسام من الاعتماد لا تظهر لك. <Link to="/approvals">أسبابها في صندوق الاعتماد</Link>
        </p>
      ) : null}
    </>
  );
}

export function Today() {
  const inbox: Loaded<Inbox> = useLoad(cockpit.inbox);
  return (
    <div className="dw-page">
      <header className="dw-head">
        <h1>اليوم</h1>
        <p>{formatDay(new Date().toISOString())}</p>
      </header>
      <section aria-labelledby="waiting" className="dw-wait">
        <h2 id="waiting">ينتظرك</h2>
        <Read of={inbox} what="ما ينتظر قرارك">{(data) => <Decisions of={data} />}</Read>
      </section>
    </div>
  );
}
