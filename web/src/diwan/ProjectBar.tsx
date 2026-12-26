/**
 * شريط المشروع: مهامه مرتبة بمن يحملها الآن. اللون زيادة على النص لا بديل عنه، والزعفراني معناه واحد:
 * تنتظرك. الاختيار والأعداد من الخادم، فالشريط واحد في «اليوم» وصفحة المشروع؛ وما زاد في قطعة أخيرة.
 */
import type { Bar, Carrier } from "../api/work";
import { Latin, Link } from "../components/ui";
import { CARRIERS, placeOf } from "./tasks";

const NAMES = Object.fromEntries(CARRIERS) as Record<Carrier, string>;

export function ProjectBar({ project, bar, label }: { project: string; bar: Bar; label: string }) {
  const { counts, tasks } = bar;
  const total = CARRIERS.reduce((sum, [by]) => sum + counts[by], 0);
  if (total === 0) return <p className="dw-empty">لا مهام فيه بعد.</p>;
  const rest = total - tasks.length;
  return (
    <>
      <ol className="dw-bar" aria-label={label}>
        {tasks.map(({ id, title, carrier: by }) => (
          <li key={id} data-by={by}>
            <Link to={placeOf(project, id)} current={false}>
              <b>{title}</b> <span>{NAMES[by]}</span>
            </Link>
          </li>
        ))}
        {rest > 0 ? (
          <li data-by="rest">
            <Link to={placeOf(project)} current={false}>
              <b>غيرها</b> <span><Latin>{rest}</Latin></span>
            </Link>
          </li>
        ) : null}
      </ol>
      <p className="dw-key">
        {CARRIERS.map(([by, name]) =>
          counts[by] ? (
            <span key={by} data-by={by}>
              {name} <Latin>{counts[by]}</Latin>
            </span>
          ) : null,
        )}
      </p>
    </>
  );
}
