/** مسودة واحدة أياً كان مصدرها: مراحلها وخطتها وتشغيلها الجاف وحسم حالاته، ثم تقديمها ونشرها. */
import { useCallback, useState } from "react";
import type { SessionInfo } from "../api/identity";
import { studio } from "../api/studio";
import type { Build, StudioReference } from "../api/studio";
import { Loadable, useLoad } from "../components/async";
import { Select } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { Latin, Status } from "../components/ui";
import { BUILD_STATUS, CASE_OUTCOMES, CASE_SOURCES, STAGE_STATES, labelOf } from "../labels";
import { canForTenant } from "../permissions";
import { StudioDeploy } from "./StudioDeploy";
import { StudioPlan } from "./StudioPlan";
import type { Change } from "./StudioPlan";
import { StudioProposal } from "./StudioProposal";

function Cases({ build, reference, onSaved }: { build: Build; reference: StudioReference; onSaved: () => void }) {
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const { busy, refused, run } = useRefusable();
  const waiting = build.dry_run?.unresolved ?? [];
  const cases = (build.dry_run?.cases ?? []).filter((c) => waiting.includes(c.id));
  if (cases.length === 0) return null;
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await studio.change(build.id, { decisions: chosen });
          onSaved();
        });
      }}
    >
      <h4>حالات تنتظر قرارك</h4>
      <ul>
        {cases.map((c) => (
          <li key={c.id}>
            <p>
              {c.title_ar} ({labelOf(CASE_SOURCES, c.source)}، نتيجتها الآن: {labelOf(CASE_OUTCOMES, c.outcome)}). {c.rule_ar}
            </p>
            <Select label={`ما يفعله الوكيل في: ${c.title_ar}`} value={chosen[c.id] ?? ""} empty="اختر"
              onChange={(v) => setChosen({ ...chosen, [c.id]: v })}
              options={reference.case_decisions.map((d) => [d.id, d.recommended ? `${d.rule_ar} (الموصى به)` : d.rule_ar])} />
          </li>
        ))}
      </ul>
      <button type="submit" disabled={busy || cases.some((c) => !chosen[c.id])}>
        احفظ القرارات
      </button>
      <Refusal of={refused} />
    </form>
  );
}

function DryRun({ build }: { build: Build }) {
  const run = build.dry_run;
  if (!run) return <p>لم يُشغَّل التشغيل الجاف على هذه المسودة بعد.</p>;
  const past = (run.cases ?? []).filter((c) => c.source === "historical").length;
  return (
    <p>
      التشغيل الجاف محاكاة بلا تنفيذ: <Latin>{run.total}</Latin> حالة
      {past > 0 ? <>، منها من سجل الوكيل السابق <Latin>{past}</Latin></> : null}.{" "}
      {run.within_targets ? "ضمن الحدود المعتمدة." : "خارج الحدود المعتمدة، فاعتماد الإدارة يلزمه سبب."}
    </p>
  );
}

const EDITABLE = ["draft", "tested", "rejected"];

export function BuildPanel({ id, info, onDone }: { id: string; info: SessionInfo; onDone: () => void }) {
  const loaded = useLoad(useCallback(() => studio.build(id), [id]));
  const reference = useLoad(studio.reference);
  const { busy, refused, run } = useRefusable();
  const [notice, setNotice] = useState<string | null>(null);
  const saved = (said: string) => {
    setNotice(said);
    loaded.reload();
  };
  const step = (action: () => Promise<Build>, said: string) =>
    run(async () => {
      setNotice(null);
      await action();
      saved(said);
    });
  const change: Change = (body, said) => step(() => studio.change(id, body), said);
  const deploys = canForTenant(info, "agent.register") && canForTenant(info, "agent.manage");
  return (
    <section className="note" aria-label="مسودة البناء">
      <Loadable of={loaded}>
        {(b) => {
          const editable = canForTenant(info, "studio.design") && EDITABLE.includes(b.status);
          const approved = b.status === "submitted" && b.stages.some((s) => s.id === "deployment" && s.state === "current");
          const domain = reference.data?.domains.find((d) => d.id === b.charter.domain);
          return (
            <>
              <p>
                {labelOf(BUILD_STATUS, b.status)}. {b.study ? <>التغيير المطلوب: <bdi>{b.study.change_ar}</bdi></> : null}
              </p>
              {b.study?.status === "closed" ? <p>أُغلقت الدراسة، فلا تُقدَّم هذه المسودة ولا تُنشر.</p> : null}
              {b.status === "rejected"
                ? b.approvals.filter((a) => a.decision === "rejected").map((a) => (
                    <p key={a.decided_at}>سبب الرفض: <bdi>{a.reason}</bdi></p>
                  ))
                : null}
              <ol aria-label="مراحل البناء">
                {b.stages.map((s) => (
                  <li key={s.id}>
                    {s.name_ar}: {labelOf(STAGE_STATES, s.state)}
                  </li>
                ))}
              </ol>
              <StudioPlan build={b} change={editable ? change : null} busy={busy} userId={info.user_id} domain={domain} />
              {editable ? <StudioProposal build={b} domain={domain} onSaved={saved} /> : null}
              <h3>التشغيل الجاف</h3>
              <DryRun build={b} />
              {editable ? (
                <>
                  {reference.data ? (
                    <Cases key={(b.dry_run?.unresolved ?? []).join()} build={b} reference={reference.data}
                      onSaved={() => saved("حُفظت القرارات. أعد التشغيل الجاف ليُختبر أثرها.")} />
                  ) : null}
                  <p className="actions">
                    <button type="button" disabled={busy} onClick={() => void step(() => studio.dryRun(id), "اكتمل التشغيل الجاف.")}>
                      تشغيل جاف
                    </button>
                    <button type="button" disabled={busy || !b.dry_run}
                      onClick={() => void step(async () => {
                        const sent = await studio.submit(id);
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
                  {!approved
                    ? "تنتظر المشرف والإدارة في صندوق الاعتماد، ثم ينشرها مدير النظام من شاشة الاستوديو."
                    : deploys ? "اكتملت الموافقات، وبقي نشرها." : "اكتملت الموافقات، وبقي أن ينشرها مدير النظام من شاشة الاستوديو."}
                </p>
              ) : null}
              {approved && deploys ? (
                <StudioDeploy build={b}
                  onDone={() => {
                    saved("نُشر الفريق.");
                    onDone();
                  }} />
              ) : null}
              {b.status === "deployed" ? (
                <p>
                  {b.study?.from_agent_id
                    ? "نُشر البديل. الوكيل القديم لم يتوقف، ووصل مشرفه اقتراح بإيقافه في صندوق الاعتماد."
                    : "نُشر الفريق، ويعمل كل وكيل فيه بمستوى المحاكاة."}
                </p>
              ) : null}
            </>
          );
        }}
      </Loadable>
      {notice ? <Status>{notice}</Status> : null}
      <Refusal of={refused} />
    </section>
  );
}
