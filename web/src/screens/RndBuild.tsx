/** مسودة المصنع التي طُلبت من دراسة: مراحلها، وتشغيلها الجاف، وحسم حالاتها، وتقديمها للموافقة. */
import { useCallback, useState } from "react";
import { rnd } from "../api/rnd";
import type { StudyBuild } from "../api/rnd";
import { Loadable, useLoad } from "../components/async";
import { Select } from "../components/pickers";
import { Latin, Status } from "../components/ui";
import { BUILD_STATUS, CASE_OUTCOMES, CASE_SOURCES, STAGE_STATES, labelOf } from "../labels";
import { Refusal, useRefusable } from "./RndRefusal";

function Cases({ build, onSaved }: { build: StudyBuild; onSaved: (b: StudyBuild) => void }) {
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const { busy, refused, run } = useRefusable();
  const reference = useLoad(rnd.reference);
  const waiting = build.dry_run?.unresolved ?? [];
  const cases = (build.dry_run?.cases ?? []).filter((c) => waiting.includes(c.id));
  if (cases.length === 0) return null;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => onSaved(await rnd.decideCases(build.id, chosen)));
      }}
    >
      <h4>حالات تنتظر قرارك</h4>
      <Loadable of={reference}>
        {(r) => (
          <ul>
            {cases.map((c) => (
              <li key={c.id}>
                <p>
                  {c.title_ar} ({labelOf(CASE_SOURCES, c.source)}، نتيجتها الآن: {labelOf(CASE_OUTCOMES, c.outcome)}).{" "}
                  {c.rule_ar}
                </p>
                <Select label={`ما يفعله الوكيل في: ${c.title_ar}`} value={chosen[c.id] ?? ""} empty="اختر"
                  onChange={(v) => setChosen({ ...chosen, [c.id]: v })}
                  options={r.case_decisions.map((d) => [d.id, d.recommended ? `${d.rule_ar} (الموصى به)` : d.rule_ar])} />
              </li>
            ))}
          </ul>
        )}
      </Loadable>
      <button type="submit" disabled={busy || cases.some((c) => !chosen[c.id])}>
        احفظ القرارات
      </button>
      <Refusal of={refused} />
    </form>
  );
}

export function StudyBuildPanel({ id, mayDesign, onDone }: { id: string; mayDesign: boolean; onDone: () => void }) {
  const loaded = useLoad(useCallback(() => rnd.build(id), [id]));
  const { busy, refused, run } = useRefusable();
  const [notice, setNotice] = useState<string | null>(null);
  const step = (action: () => Promise<StudyBuild>, said: string) =>
    run(async () => {
      setNotice(null);
      await action();
      setNotice(said);
      loaded.reload();
    });
  return (
    <section className="note" aria-label="مسودة البناء">
      <Loadable of={loaded}>
        {(b) => (
          <>
            <p>
              {labelOf(BUILD_STATUS, b.status)}. {b.study ? <>التغيير المطلوب: <bdi>{b.study.change_ar}</bdi></> : null}
            </p>
            {b.study?.status === "closed" ? <p>أُغلقت الدراسة، فلا تُقدَّم هذه المسودة ولا تُنشر.</p> : null}
            <ol aria-label="مراحل البناء">
              {b.stages.map((s) => (
                <li key={s.id}>
                  {s.name_ar}: {labelOf(STAGE_STATES, s.state)}
                </li>
              ))}
            </ol>
            {b.dry_run ? (
              <p>
                التشغيل الجاف محاكاة بلا تنفيذ: <Latin>{b.dry_run.total}</Latin> حالة، منها من سجل الوكيل السابق{" "}
                <Latin>{(b.dry_run.cases ?? []).filter((c) => c.source === "historical").length}</Latin>.{" "}
                {b.dry_run.within_targets ? "ضمن الحدود المعتمدة." : "خارج الحدود المعتمدة، فاعتماد الإدارة يلزمه سبب."}
              </p>
            ) : (
              <p>لم يُشغَّل التشغيل الجاف على هذه المسودة بعد.</p>
            )}
            {mayDesign && ["draft", "tested", "rejected"].includes(b.status) ? (
              <>
                <Cases key={(b.dry_run?.unresolved ?? []).join()} build={b}
                  onSaved={() => {
                    setNotice("حُفظت القرارات. أعد التشغيل الجاف ليُختبر أثرها.");
                    loaded.reload();
                  }} />
                <p className="actions">
                  <button type="button" disabled={busy} onClick={() => void step(() => rnd.dryRun(id), "اكتمل التشغيل الجاف.")}>
                    تشغيل جاف
                  </button>
                  <button type="button" disabled={busy || !b.dry_run}
                    onClick={() => void step(async () => {
                      const sent = await rnd.submit(id);
                      onDone();
                      return sent;
                    }, "قُدّمت للموافقة.")}>
                    تقديم للمشرف والإدارة
                  </button>
                </p>
              </>
            ) : null}
            {b.status === "submitted" ? (
              <p>
                {b.stages.some((s) => s.id === "deployment" && s.state === "current")
                  ? "اكتملت الموافقات، وبقي أن ينشرها مدير النظام (لا شاشة للنشر بعد)."
                  : "تنتظر المشرف والإدارة في صندوق الاعتماد، ثم ينشرها مدير النظام (لا شاشة للنشر بعد)."}
              </p>
            ) : null}
            {b.status === "deployed" ? (
              <p>نُشر البديل. الوكيل القديم لم يتوقف، ووصل مشرفه اقتراح بإيقافه في صندوق الاعتماد.</p>
            ) : null}
          </>
        )}
      </Loadable>
      {notice ? <Status>{notice}</Status> : null}
      <Refusal of={refused} />
    </section>
  );
}
