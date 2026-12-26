/**
 * «اليوم»: ما ينتظر المستخدم أولاً، ثم مشاريعه. كل سطر مما أعاده الخادم، وما تعذرت قراءته أو لم يُقرأ
 * يُقال، فلا يُفهم سكوت الشاشة أنه لا شيء ينتظر.
 */
import { useCallback } from "react";
import { cockpit } from "../api/cockpit";
import type { Inbox } from "../api/cockpit";
import type { SessionInfo } from "../api/identity";
import { work } from "../api/work";
import type { MyTask, PageOf, ProjectBarItem } from "../api/work";
import { useLoad } from "../components/async";
import { Latin, Link } from "../components/ui";
import { can } from "../permissions";
import { formatDay } from "./dates";
import { Read } from "./feedback";
import { readPages } from "./paged";
import { ProjectBar } from "./ProjectBar";
import { carrier, placeOf } from "./tasks";

type Mine = PageOf<MyTask>;

/** ما ينتظر القارئ نفسه: ما كُلّف به، وما يملكه ولم يُكلَّف به أحد. */
const waitsFor = (me: string, { task }: MyTask) => carrier(task, me) === "wait";

function why({ task }: MyTask, waits: boolean, me: string): string {
  if (task.status === "assigned") return "كُلّفت بها";
  if (waits) return "تنتظر أن تكلّف بها أحداً منذ";
  return task.executor.user_id === me ? "اقتُرحت لتنفذها ولم تُكلَّف بها بعد، أُنشئت" : "أنشأتها وتنتظر تكليف مالكها منذ";
}

function Rows({ of, waits, me }: { of: MyTask[]; waits: boolean; me: string }) {
  return (
    <ul className="dw-rows">
      {of.map((item) => (
        <li key={item.task.id}>
          <div>
            <h3><bdi>{item.task.title}</bdi></h3>
            <p>
              {why(item, waits, me)} <bdi>{formatDay(item.task.assigned_at ?? item.task.created_at)}</bdi>، ضمن مشروع <bdi>{item.project.name}</bdi>
            </p>
          </div>
          <Link to={placeOf(item.project.id, item.task.id)}>{waits && item.task.status === "created" ? "كلّف بها" : "افتحها"}</Link>
        </li>
      ))}
    </ul>
  );
}

/** ما كُلّف به القارئ قبل ما لم يُكلَّف به أحد، والأقدم أولاً. */
const inOrder = (of: Mine) =>
  [...of.items].sort((a, b) => a.task.status.localeCompare(b.task.status) || a.task.created_at.localeCompare(b.task.created_at));

function MyTasks({ of, me }: { of: Mine; me: string }) {
  const waiting = inOrder(of).filter((i) => waitsFor(me, i));
  const partial = of.next_cursor !== null;
  return (
    <>
      {waiting.length ? <Rows of={waiting} waits me={me} /> : <p className="dw-empty">{partial ? "لا مهمة تنتظرك فيما قُرئ." : "لا مهمة تنتظرك."}</p>}
      {partial ? (
        <p className="dw-quiet">
          هذه أحدث مهامك، ولم تُقرأ كلها هنا. <Link to="/projects">راجع بقيتها في المشاريع</Link>
        </p>
      ) : null}
    </>
  );
}

/** ما اقتُرح له القارئ أو أنشأه، وتكليفه بيد غيره: خارج «ينتظرك». */
function WithOthers({ of, me }: { of: Mine; me: string }) {
  const others = inOrder(of).filter((i) => !waitsFor(me, i));
  if (!others.length) return null;
  return (
    <section aria-labelledby="with-others">
      <h2 id="with-others">تنتظر تكليفاً من غيرك</h2>
      <div className="dw-sheet">
        <Rows of={others} waits={false} me={me} />
      </div>
    </section>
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

function Bars({ of }: { of: PageOf<ProjectBarItem> }) {
  if (of.items.length === 0)
    return <p className="dw-empty">لا مشروع مفتوحاً أنت عضو فيه. <Link to="/projects">صفحة المشاريع</Link></p>;
  return (
    <>
      {of.items.map(({ project, ...bar }) => (
        <article key={project.id} className="dw-sheet">
          <h3>
            <Link to={placeOf(project.id)}><bdi>{project.name}</bdi></Link>
          </h3>
          <ProjectBar project={project.id} bar={bar} label={`مهام ${project.name} بحسب من يحملها`} />
        </article>
      ))}
      {of.next_cursor ? (
        <p className="dw-quiet">
          هذه أحدث <Latin>{of.items.length}</Latin> من مشاريعك المفتوحة، ولك غيرها. <Link to="/projects">كل المشاريع</Link>
        </p>
      ) : null}
    </>
  );
}

export function Today({ info }: { info: SessionInfo }) {
  const works = can(info, "project.read");
  const inbox = useLoad(cockpit.inbox);
  const mine = useLoad(useCallback(() => readPages(work.myTasks), []), works);
  const bars = useLoad(work.bars, works);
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
          <div className="dw-column">
            <section aria-labelledby="my-projects">
              <h2 id="my-projects">مشاريعك</h2>
              <Read of={bars} what="مشاريعك">{(data) => <Bars of={data} />}</Read>
            </section>
            {mine.data ? <WithOthers of={mine.data} me={me} /> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
