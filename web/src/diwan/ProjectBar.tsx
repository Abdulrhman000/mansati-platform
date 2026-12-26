/**
 * شريط المشروع: مهامه مرتبة بمن يحملها الآن. اللون زيادة على النص لا بديل عنه، والزعفراني معناه واحد:
 * تنتظرك. ما زاد على سعة الشريط في قطعة أخيرة، والأعداد مما قُرئ فعلاً ويُقال إن لم يكتمل.
 */
import type { Task } from "../api/work";
import { Latin, Link } from "../components/ui";
import { CARRIERS, carrier, placeOf } from "./tasks";
import type { Carrier } from "./tasks";

const SEGMENTS = 7;
const NAMES = Object.fromEntries(CARRIERS) as Record<Carrier, string>;

/** ما يفتح العمل يسبق عند الضيق: ما ينتظرك، ثم ما عند غيرك، ثم غير المكلَّف به، ثم المغلق. */
const KEPT: Carrier[] = ["wait", "moving", "idle", "done"];

export function ProjectBar({ project, tasks, me, more, label }: {
  project: string;
  tasks: Task[];
  me: string;
  /** في الخادم مهام أقدم لم تُقرأ. */
  more: boolean;
  label: string;
}) {
  const held = tasks.flatMap((task) => {
    const by = carrier(task, me);
    return by ? [{ task, by }] : [];
  });
  if (held.length === 0) return <p className="dw-empty">{more ? "لا مهمة مفتوحة في أحدث ما قُرئ." : "لا مهام فيه بعد."}</p>;
  const kept = new Set(KEPT.flatMap((by) => held.filter((h) => h.by === by)).slice(0, SEGMENTS));
  // الخادم يعيد الأحدث أولاً، والشريط يُقرأ من الأقدم.
  const oldest = [...held].reverse();
  const shown = CARRIERS.flatMap(([by]) => oldest.filter((h) => h.by === by && kept.has(h)));
  const rest = held.length - shown.length;
  return (
    <>
      <ol className="dw-bar" aria-label={label}>
        {shown.map(({ task, by }) => (
          <li key={task.id} data-by={by}>
            <Link to={placeOf(project, task.id)} current={false}>
              <b>{task.title}</b> <span>{NAMES[by]}</span>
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
        {more ? <span>في أحدث <Latin>{tasks.length}</Latin> مهمة:</span> : null}
        {CARRIERS.map(([by, name]) => {
          const count = held.filter((h) => h.by === by).length;
          return count ? (
            <span key={by} data-by={by}>
              {name} <Latin>{count}</Latin>
            </span>
          ) : null;
        })}
      </p>
    </>
  );
}
