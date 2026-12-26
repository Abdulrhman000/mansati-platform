/** صفحة المشروع: شريطه، ومهامه، وأعضاؤه، ومصادره. كل قسم بحالاته، وفشل واحد لا يُسقط غيره. */
import { useCallback, useState } from "react";
import { work } from "../api/work";
import type { ProjectRole, ProjectView, Task } from "../api/work";
import type { SessionInfo } from "../api/identity";
import { useLoad } from "../components/async";
import { Select, TextArea } from "../components/pickers";
import { Field, Link } from "../components/ui";
import { navigate } from "../nav";
import { can } from "../permissions";
import { isSystemAdmin } from "../session";
import { formatDay } from "./dates";
import { Read, useSubmit } from "./feedback";
import { usePaged } from "./paged";
import { usePeople } from "./people";
import type { People } from "./people";
import { ProjectBar } from "./ProjectBar";
import { TaskPanel } from "./TaskPanel";
import { TASK_STATUS, carrier, placeOf } from "./tasks";

function NewTask({ project, people, onMade, onClose, me }: {
  project: ProjectView;
  people: People;
  me: string;
  onMade: (id: string) => void;
  onClose: () => void;
}) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [executor, setExecutor] = useState(me);
  const { busy, run, outcome } = useSubmit();
  return (
    <form className="dw-sheet" aria-label="مهمة جديدة"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const made = await work.createTask(project.id, title.trim(), text.trim(), executor);
          onMade(made.id);
          return null;
        });
      }}>
      <h2>مهمة جديدة</h2>
      <Field label="العنوان" required maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
      <TextArea label="المطلوب" required maxLength={20000} rows={5} value={text} onChange={setText}
        hint="اكتب ما تريده وكيف تعرف أنه اكتمل. بعد التكليف لا يتغير هذا النص." />
      <Select label="المنفذ" value={executor} onChange={setExecutor}
        options={project.members.map((m) => [m.user_id, people.text(m.user_id)])} hint="من أعضاء المشروع." />
      <button type="submit" disabled={busy || !title.trim() || !text.trim()}>
        أنشئ المهمة
      </button>
      <button type="button" className="link-button" onClick={onClose}>
        إلغاء
      </button>
      {outcome}
    </form>
  );
}

function TaskRow({ task, me, people, current }: { task: Task; me: string; people: People; current: boolean }) {
  const by = carrier(task, me);
  const { kind, user_id } = task.executor;
  return (
    <li>
      <div>
        <h3>
          <Link to={placeOf(task.project_id, task.id)} current={current}><bdi>{task.title}</bdi></Link>
        </h3>
        <p>
          المنفذ: {kind === "agent" ? "وكيل" : user_id ? people.name(user_id) : "لم يُحدد"}. أُنشئت <bdi>{formatDay(task.created_at)}</bdi>
        </p>
      </div>
      <span className="dw-state" data-by={by ?? "off"}>
        {by === "wait" ? (task.status === "created" ? "تنتظر تكليفك" : "تنتظر عملك") : TASK_STATUS[task.status]}
      </span>
    </li>
  );
}

const ROLES: [ProjectRole, string][] = [["member", "عضو"], ["owner", "مالك المشروع"]];

function Members({ info, project, people, onChange }: { info: SessionInfo; project: ProjectView; people: People; onChange: () => void }) {
  const [user, setUser] = useState("");
  const [role, setRole] = useState<string>("member");
  const { busy, run, outcome } = useSubmit();
  const manages = project.my_role === "owner" && project.status === "active" && can(info, "project.manage");
  const inside = new Set(project.members.map((m) => m.user_id));
  const outside = people.users.filter((u) => u.status === "active" && !inside.has(u.id));
  return (
    <section className="dw-sheet" aria-labelledby="members">
      <h2 id="members">الأعضاء</h2>
      <ul className="dw-rows">
        {project.members.map((m) => (
          <li key={m.user_id}>
            <div>
              <h3>{people.name(m.user_id)}</h3>
              <p>{ROLES.find(([r]) => r === m.role)?.[1]}</p>
            </div>
            {manages && m.user_id !== info.user_id ? (
              <button type="button" className="link-button" disabled={busy} aria-label={`أخرج ${people.text(m.user_id)} من المشروع`}
                onClick={() => void run(async () => {
                  await work.removeMember(project.id, m.user_id);
                  onChange();
                  return "خرج العضو من المشروع.";
                })}>
                إخراج
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {manages && outside.length ? (
        <form aria-label="إضافة عضو"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              await work.putMember(project.id, user, role as ProjectRole);
              setUser("");
              onChange();
              return "أُضيف العضو إلى المشروع.";
            });
          }}>
          <Select label="أضف عضواً" value={user} onChange={setUser} empty="اختر الشخص" required
            options={outside.map((u) => [u.id, u.display_name])} />
          <Select label="دوره" value={role} onChange={setRole} options={ROLES} />
          <button type="submit" disabled={busy || !user}>
            أضف إلى المشروع
          </button>
        </form>
      ) : null}
      {manages && !isSystemAdmin(info) ? (
        <p className="dw-quiet">إضافة عضو من هنا تحتاج قائمة المستخدمين، وهي لمدير النظام.</p>
      ) : null}
      {outcome}
    </section>
  );
}

function Sources({ project }: { project: string }) {
  const found = useLoad(useCallback(() => work.sources(project), [project]));
  return (
    <section className="dw-sheet" aria-labelledby="sources">
      <h2 id="sources">مصادر الملفات</h2>
      <Read of={found} what="المصادر">
        {({ items }) =>
          items.length ? (
            <ul>
              {items.map((s) => (
                <li key={s.source_id}><bdi>{s.name}</bdi></li>
              ))}
            </ul>
          ) : (
            <p className="dw-empty">لا مصدر ملفات مربوطاً بهذا المشروع.</p>
          )
        }
      </Read>
    </section>
  );
}

export function ProjectPage({ info, id, task }: { info: SessionInfo; id: string; task: string | null }) {
  const project = useLoad(useCallback(() => work.project(id), [id]));
  const tasks = usePaged(useCallback((cursor: string | null) => work.tasks(id, cursor), [id]));
  const people = usePeople(info);
  const [adding, setAdding] = useState(false);
  const older = useSubmit();
  const me = info.user_id;
  return (
    <div className="dw-page">
      <p className="dw-back">
        <Link to="/projects" current={false}>كل المشاريع</Link>
      </p>
      <Read of={project} what="المشروع">
        {(p) => (
          <>
            <header className="dw-head">
              <h1><bdi>{p.name}</bdi></h1>
              {p.status === "active" && can(info, "task.create") && !adding ? (
                <button type="button" onClick={() => setAdding(true)}>
                  مهمة جديدة
                </button>
              ) : null}
            </header>
            {p.goal ? <p className="dw-goal">{p.goal}</p> : null}
            {p.status === "archived" ? <p className="dw-note">المشروع مؤرشف: يُقرأ ولا يُكتب فيه.</p> : null}
            {tasks.data?.items.length ? (
              <section className="dw-sheet" aria-label="شريط المشروع">
                <ProjectBar project={id} tasks={tasks.data.items} me={me} more={tasks.data.next !== null} label="المهام بحسب من يحملها" />
              </section>
            ) : null}
            <div className="dw-two">
              <div className="dw-column">
                {adding ? (
                  <NewTask project={p} people={people} me={me} onClose={() => setAdding(false)}
                    onMade={(made) => {
                      setAdding(false);
                      tasks.reload();
                      navigate(placeOf(id, made));
                    }} />
                ) : null}
                {task ? <TaskPanel key={task} id={task} info={info} project={p} people={people} onChange={tasks.reload} /> : null}
                <section className="dw-sheet" aria-labelledby="tasks">
                  <h2 id="tasks">المهام</h2>
                  <Read of={tasks} what="المهام">
                    {({ items, next }) =>
                      items.length === 0 ? (
                        <p className="dw-empty">لا مهام في المشروع بعد. {p.status === "active" && can(info, "task.create") ? "أنشئ أول مهمة وحدد منفذها." : ""}</p>
                      ) : (
                        <>
                          <ul className="dw-rows">
                            {items.map((t) => (
                              <TaskRow key={t.id} task={t} me={me} people={people} current={t.id === task} />
                            ))}
                          </ul>
                          {next ? (
                            <button type="button" disabled={older.busy} onClick={() => void older.run(async () => (await tasks.more(), null))}>
                              اعرض مهام أقدم
                            </button>
                          ) : null}
                          {older.outcome}
                        </>
                      )
                    }
                  </Read>
                </section>
              </div>
              <div className="dw-column">
                <Members info={info} project={p} people={people} onChange={project.reload} />
                <Sources project={id} />
              </div>
            </div>
          </>
        )}
      </Read>
    </div>
  );
}
