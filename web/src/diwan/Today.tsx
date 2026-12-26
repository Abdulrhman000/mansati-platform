/**
 * «اليوم»: ما ينتظر المستخدم أولاً، ثم مشاريعه. كل سطر مما أعاده الخادم، وما تعذرت قراءته أو لم يُقرأ
 * يُقال، فلا يُفهم سكوت الشاشة أنه لا شيء ينتظر.
 */
import { useCallback } from "react";
import { cockpit } from "../api/cockpit";
import type { Inbox } from "../api/cockpit";
import type { SessionInfo } from "../api/identity";
import { work } from "../api/work";
import type { Project, Task } from "../api/work";
import { useLoad } from "../components/async";
import { Latin, Link } from "../components/ui";
import { can } from "../permissions";
import { formatDay } from "./dates";
import { Read, tell } from "./feedback";
import { readPages } from "./paged";
import { ProjectBar } from "./ProjectBar";
import { carrier, placeOf } from "./tasks";

/** أكثر ما يُقرأ من مشاريع لهذه الشاشة `[تقدير]`: لا نقطة في الخادم تجمع مهام القارئ بعد. */
const PROJECTS_READ = 12;

type Held = { project: Project; tasks: Task[]; more: boolean; error: unknown };
interface Mine {
  projects: Held[];
  /** مشاريع مفتوحة لم تُقرأ مهامها هنا. */
  unread: boolean;
}

async function readMine(): Promise<Mine> {
  const { items, next_cursor } = await readPages(work.projects);
  const open = items.filter((p) => p.status === "active");
  const projects = await Promise.all(
    open.slice(0, PROJECTS_READ).map(async (project): Promise<Held> => {
      try {
        const got = await readPages((cursor) => work.tasks(project.id, cursor));
        return { project, tasks: got.items, more: got.next_cursor !== null, error: null };
      } catch (error) {
        return { project, tasks: [], more: false, error };
      }
    }),
  );
  return { projects, unread: open.length > PROJECTS_READ || next_cursor !== null };
}

function MyTasks({ of, me }: { of: Mine; me: string }) {
  const waiting = of.projects
    .flatMap(({ project, tasks }) => tasks.filter((t) => carrier(t, me) === "wait").map((task) => ({ project, task })))
    // ما كُلّفت به قبل ما لم تُكلِّف به أحداً، والأقدم أولاً.
    .sort((a, b) => a.task.status.localeCompare(b.task.status) || a.task.created_at.localeCompare(b.task.created_at));
  const partial = of.unread || of.projects.some((p) => p.more || p.error);
  return (
    <>
      {waiting.length ? (
        <ul className="dw-rows">
          {waiting.map(({ project, task }) => (
            <li key={task.id}>
              <div>
                <h3><bdi>{task.title}</bdi></h3>
                <p>
                  {task.status === "assigned" ? "كُلّفت بها" : "تنتظر أن تكلّف بها أحداً"} <bdi>{formatDay(task.assigned_at ?? task.created_at)}</bdi>، ضمن مشروع <bdi>{project.name}</bdi>
                </p>
              </div>
              <Link to={placeOf(project.id, task.id)}>{task.status === "assigned" ? "افتحها" : "كلّف بها"}</Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="dw-empty">{partial ? "لا مهمة تنتظرك فيما قُرئ." : "لا مهمة تنتظرك."}</p>
      )}
      {partial ? (
        <p className="dw-quiet">
          لم تُقرأ كل مهامك هنا. <Link to="/projects">راجع بقيتها في المشاريع</Link>
        </p>
      ) : null}
    </>
  );
}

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
        <p className="dw-empty">لا قرار ينتظرك.</p>
      )}
      {closed ? (
        <p className="dw-quiet">
          أقسام من الاعتماد لا تظهر لك. <Link to="/approvals">أسبابها في صندوق الاعتماد</Link>
        </p>
      ) : null}
    </>
  );
}

function Bars({ of, me }: { of: Mine; me: string }) {
  if (of.projects.length === 0)
    return <p className="dw-empty">لا مشروع مفتوحاً أنت عضو فيه. <Link to="/projects">صفحة المشاريع</Link></p>;
  return (
    <>
      {of.projects.map(({ project, tasks, more, error }) => (
        <article key={project.id} className="dw-sheet">
          <h3>
            <Link to={placeOf(project.id)}><bdi>{project.name}</bdi></Link>
          </h3>
          {error ? (
            <p className="dw-empty">تعذرت قراءة مهامه: {tell(error).message}</p>
          ) : (
            <ProjectBar project={project.id} tasks={tasks} me={me} more={more} label={`مهام ${project.name} بحسب من يحملها`} />
          )}
        </article>
      ))}
    </>
  );
}

export function Today({ info }: { info: SessionInfo }) {
  const works = can(info, "project.read");
  const inbox = useLoad(cockpit.inbox);
  const mine = useLoad(useCallback(() => readMine(), []), works);
  const me = info.user_id;
  return (
    <div className="dw-page">
      <header className="dw-head">
        <h1>اليوم</h1>
        <p>{formatDay(new Date().toISOString())}</p>
      </header>
      <div className={works ? "dw-two dw-today" : undefined}>
        <section aria-labelledby="waiting" className="dw-wait">
          <h2 id="waiting">ينتظرك</h2>
          {works ? <Read of={mine} what="مهامك">{(data) => <MyTasks of={data} me={me} />}</Read> : null}
          <Read of={inbox} what="ما ينتظر قرارك">{(data) => <Decisions of={data} />}</Read>
        </section>
        {works ? (
          <section aria-labelledby="my-projects" className="dw-column">
            <h2 id="my-projects">مشاريعك</h2>
            {mine.error ? <p className="dw-empty">تظهر حين تكتمل القراءة.</p> : <Read of={mine} what="مشاريعك">{(data) => <Bars of={data} me={me} />}</Read>}
          </section>
        ) : null}
      </div>
    </div>
  );
}
