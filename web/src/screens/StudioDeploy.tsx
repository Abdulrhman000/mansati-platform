/** النشر بيد مدير النظام بعد اكتمال الموافقات: يقرأ ما سيُنشر بعينه، ثم يؤكده (DS-09.R001). */
import { useCallback, useState } from "react";
import { studio } from "../api/studio";
import type { Build } from "../api/studio";
import { Loadable, useLoad } from "../components/async";
import { ShortId } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { eligibleNames } from "../components/supervisors";
import { Latin } from "../components/ui";
import { APPROVAL_KINDS, labelOf } from "../labels";
import { formatDateTime } from "../strings";

function Confirm({ build, onDone }: { build: Build; onDone: () => void }) {
  const { members } = build;
  const names = useLoad(useCallback(() => eligibleNames(members.map((m) => m.unit?.id ?? null)), [members]));
  const [read, setRead] = useState(false);
  const { busy, refused, run } = useRefusable();
  return (
    <form
      className="note"
      aria-label="تأكيد النشر"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await studio.deploy(build.id);
          onDone();
        });
      }}
    >
      <h4>ما سيُنشر</h4>
      <Loadable of={names}>
        {(known) => (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th scope="col">الوكيل</th>
                  <th scope="col">هدفه</th>
                  <th scope="col">الوحدة</th>
                  <th scope="col">المهارات</th>
                  <th scope="col">المشرف البشري</th>
                  <th scope="col">الاستقلالية</th>
                </tr>
              </thead>
              <tbody>
                {members.map((m) => {
                  const name = known.get(`${m.unit?.id ?? ""}:${m.supervisor_user_id}`);
                  return (
                    <tr key={m.key}>
                      <th scope="row">{m.name_ar}</th>
                      <td><bdi>{m.goal_ar}</bdi></td>
                      <td>{m.unit?.name_ar ?? "بنطاق الجهة"}</td>
                      <td><Latin>{m.skills.join(", ")}</Latin></td>
                      <td>
                        {name ?? <><ShortId id={m.supervisor_user_id} />: لم يعد مؤهلاً للإشراف هنا، وقد يرفض الخادم النشر</>}
                      </td>
                      <td><Latin>{m.autonomy.level}</Latin> ({m.autonomy.label_ar})</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </Loadable>
      <dl className="facts">
        <div>
          <dt>الموافقات</dt>
          <dd>
            <ul>
              {build.approvals.map((a) => (
                <li key={`${a.kind}${a.decided_at}`}>
                  {labelOf(APPROVAL_KINDS, a.kind)}، <bdi>{formatDateTime(a.decided_at)}</bdi>
                  {a.reason ? <>. السبب: <bdi>{a.reason}</bdi></> : null}
                </li>
              ))}
            </ul>
          </dd>
        </div>
        <div>
          <dt>ختم الخطة</dt>
          <dd><Latin>{build.seal?.slice(0, 12)}</Latin>، المراجعة <Latin>{build.revision}</Latin></dd>
        </div>
      </dl>
      <p>
        يبدأ كل وكيل في المحاكاة، فلا يكتب على نظام خارجي. رفع مستواه طلب مستقل بموافقته.
        {build.study?.from_agent_id ? " والوكيل القديم يبقى يعمل، ويصل مشرفه اقتراح بإيقافه." : ""}
      </p>
      <label className="choice">
        <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} />
        راجعت ما سيُنشر أعلاه
      </label>
      <button type="submit" disabled={busy || !read || !names.data}>
        {members.length === 1 ? "انشر الوكيل" : `انشر الوكلاء (${members.length})`}
      </button>
      <Refusal of={refused} />
    </form>
  );
}

export function StudioDeploy({ build, onDone }: { build: Build; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <p className="actions">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
          راجع ما سيُنشر
        </button>
      </p>
      {open ? <Confirm build={build} onDone={onDone} /> : null}
    </>
  );
}
