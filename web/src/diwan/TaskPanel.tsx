/**
 * المهمة المفتوحة: المطلوب، ومن يحملها، والتكليف والإغلاق والإلغاء. لا حال تشغيل هنا: الخادم لا يعيد
 * تشغيلاً مع المهمة، فلا يُعرض ما لم يصل.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { work } from "../api/work";
import type { ProjectView, TaskView } from "../api/work";
import type { SessionInfo } from "../api/identity";
import { useLoad } from "../components/async";
import { Select } from "../components/pickers";
import { Link } from "../components/ui";
import { formatDay } from "./dates";
import { Read, useSubmit } from "./feedback";
import type { People } from "./people";
import { TASK_STATUS, executorLabel, manages, placeOf } from "./tasks";

interface PanelProps {
  id: string;
  info: SessionInfo;
  project: ProjectView;
  people: People;
  onChange: () => void;
}

function Open({ task, info, project, people, act, busy }: Omit<PanelProps, "id" | "onChange"> & {
  task: TaskView;
  busy: boolean;
  act: (change: () => Promise<unknown>, done: string) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [executor, setExecutor] = useState(task.executor.user_id ?? "");
  useEffect(() => heading.current?.focus(), []);
  const members = project.members;
  const chosen = members.some((m) => m.user_id === executor) ? executor : "";
  const mine = manages(info, project, task);
  return (
    <>
      <header className="dw-head">
        <h2 tabIndex={-1} ref={heading}><bdi>{task.title}</bdi></h2>
        <p>{TASK_STATUS[task.status]}</p>
        <Link to={placeOf(project.id)} current={false}>أغلق اللوحة</Link>
      </header>
      <p className="dw-text">{task.request}</p>
      <dl className="facts">
        {task.goal ? <div><dt>الهدف</dt><dd>{task.goal}</dd></div> : null}
        <div><dt>المالك</dt><dd>{people.name(task.owner_id)}</dd></div>
        <div>
          <dt>{executorLabel(task)}</dt>
          <dd>{task.executor.kind === "agent" ? "وكيل" : task.executor.user_id ? people.name(task.executor.user_id) : "لم يُحدد"}</dd>
        </div>
        {task.assigned_at ? <div><dt>كُلّف بها</dt><dd>{formatDay(task.assigned_at)}</dd></div> : null}
        {task.closed_at ? <div><dt>{TASK_STATUS[task.status]}</dt><dd>{formatDay(task.closed_at)}</dd></div> : null}
      </dl>
      {mine && task.status === "created" ? (
        <form aria-label="تكليف"
          onSubmit={(e) => {
            e.preventDefault();
            act(async () => {
              if (chosen !== task.executor.user_id) await work.setExecutor(task.id, chosen);
              await work.move(task.id, "assigned");
            }, "كُلّف المنفذ بالمهمة.");
          }}>
          <Select label="من ينفذها؟" value={chosen} onChange={setExecutor} empty="اختر المنفذ" required
            options={members.map((m) => [m.user_id, people.text(m.user_id)])} />
          <button type="submit" disabled={busy || !chosen}>
            كلّفه بها
          </button>
        </form>
      ) : null}
      {mine && task.status === "assigned" ? (
        <button type="button" disabled={busy} onClick={() => act(() => work.move(task.id, "completed"), "أُغلقت المهمة منجزة.")}>
          أغلقها منجزة
        </button>
      ) : null}
      {mine && (task.status === "created" || task.status === "assigned") ? (
        <button type="button" className="link-button" disabled={busy}
          onClick={() => {
            if (window.confirm("تُلغى المهمة نهائياً، ولا تعود بعدها. هل تلغيها؟"))
              act(() => work.move(task.id, "cancelled"), "أُلغيت المهمة.");
          }}>
          ألغِ المهمة
        </button>
      ) : null}
      {!mine && project.status === "active" && (task.status === "created" || task.status === "assigned") ? (
        <p className="dw-quiet">التكليف والإغلاق لمالك المهمة أو مالك المشروع.</p>
      ) : null}
    </>
  );
}

export function TaskPanel({ id, onChange, ...rest }: PanelProps) {
  const found = useLoad(useCallback(() => work.task(id), [id]));
  const { busy, run, outcome } = useSubmit();
  const act = (change: () => Promise<unknown>, done: string) =>
    void run(async () => {
      try {
        await change();
      } finally {
        // حتى مع الرفض: قد يكون بعضه تم، أو سبق إليه غيره.
        found.reload();
        onChange();
      }
      return done;
    });
  return (
    <section className="dw-sheet dw-open" aria-label="المهمة المفتوحة">
      <Read of={found} what="المهمة">
        {(task) =>
          task.project_id === rest.project.id ? (
            <Open task={task} busy={busy} act={act} {...rest} />
          ) : (
            <p className="dw-empty">هذه المهمة في مشروع آخر. <Link to={placeOf(task.project_id, task.id)} current={false}>افتحها فيه</Link></p>
          )
        }
      </Read>
      {outcome}
    </section>
  );
}
