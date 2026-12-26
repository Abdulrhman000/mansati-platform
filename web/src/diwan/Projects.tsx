/** المشاريع: ما القارئ عضو فيه، وإنشاء مشروع لمن يملكه، وصفحة المشروع المختار. */
import { useId, useState } from "react";
import { work } from "../api/work";
import type { SessionInfo } from "../api/identity";
import { TextArea } from "../components/pickers";
import { Field, Link } from "../components/ui";
import { navigate, useQuery } from "../nav";
import { can } from "../permissions";
import { formatDay } from "./dates";
import { Read, useSubmit } from "./feedback";
import { usePaged } from "./paged";
import { ProjectPage } from "./ProjectPage";
import { placeOf } from "./tasks";

export const ROLE_IN: Record<string, string> = { owner: "مالك المشروع", member: "عضو" };

function NewProject({ onClose }: { onClose: () => void }) {
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const { busy, run, outcome } = useSubmit();
  return (
    <form className="dw-sheet" aria-label="مشروع جديد"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const made = await work.createProject(name.trim(), goal.trim());
          navigate(placeOf(made.id));
          return null;
        });
      }}>
      <h2>مشروع جديد</h2>
      <Field label="اسم المشروع" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
      <TextArea label="الهدف (اختياري)" maxLength={4000} value={goal} onChange={setGoal} hint="ما الذي ينتهي المشروع بتحققه؟" />
      <button type="submit" disabled={busy || !name.trim()}>
        أنشئ المشروع
      </button>
      <button type="button" className="link-button" onClick={onClose}>
        إلغاء
      </button>
      {outcome}
    </form>
  );
}

function List({ info }: { info: SessionInfo }) {
  const [adding, setAdding] = useState(false);
  const found = usePaged(work.projects);
  const next = useSubmit();
  const id = useId();
  const creates = can(info, "project.create");
  return (
    <div className="dw-page">
      <header className="dw-head">
        <h1 id={id}>المشاريع</h1>
        {creates && !adding ? (
          <button type="button" onClick={() => setAdding(true)}>
            مشروع جديد
          </button>
        ) : null}
      </header>
      {adding ? <NewProject onClose={() => setAdding(false)} /> : null}
      <Read of={found} what="المشاريع">
        {({ items, next: cursor }) =>
          items.length === 0 ? (
            <p className="dw-empty">
              لست عضواً في مشروع بعد. {creates ? "أنشئ مشروعاً، أو اطلب من مالك مشروع أن يضيفك." : "يضيفك مالك المشروع إليه."}
            </p>
          ) : (
            <>
              <div className="dw-sheet">
                <ul className="dw-rows" aria-labelledby={id}>
                  {items.map((p) => (
                    <li key={p.id}>
                      <div>
                        <h2>
                          <Link to={placeOf(p.id)}><bdi>{p.name}</bdi></Link>
                        </h2>
                        {p.goal ? <p className="dw-clip">{p.goal}</p> : null}
                      </div>
                      <p>
                        {ROLE_IN[p.my_role]}
                        {p.status === "archived" ? "، مؤرشف" : ""}
                        <br />
                        <bdi>{formatDay(p.updated_at)}</bdi>
                      </p>
                    </li>
                  ))}
                </ul>
              </div>
              {cursor ? (
                <button type="button" disabled={next.busy} onClick={() => void next.run(async () => (await found.more(), null))}>
                  اعرض مشاريع أقدم
                </button>
              ) : null}
              {next.outcome}
            </>
          )
        }
      </Read>
    </div>
  );
}

/** معرّف كما في الرابط: غير الصالح لا يُرسل إلى الخادم. */
const uuid = (value: string | null) => (value && /^[0-9a-f-]{36}$/i.test(value) ? value : null);

export function Projects({ info }: { info: SessionInfo }) {
  const query = useQuery();
  if (!query.get("project")) return <List info={info} />;
  const project = uuid(query.get("project"));
  if (!project)
    return (
      <div className="dw-page">
        <h1>الرابط غير صحيح</h1>
        <p>لا يدل على مشروع. <Link to="/projects">افتحه من قائمة المشاريع</Link></p>
      </div>
    );
  return <ProjectPage key={project} info={info} id={project} task={uuid(query.get("task"))} />;
}
