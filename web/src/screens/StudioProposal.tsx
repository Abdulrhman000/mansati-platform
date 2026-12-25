/** نص خطة كتبه نموذج: يبقى موسوماً به حتى يقبله إنسان، كما هو أو بعد تعديله، أو يرفضه. */
import { useState } from "react";
import { studio } from "../api/studio";
import type { Build, CharterText, Domain, Proposal } from "../api/studio";
import { TextArea } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { PROPOSAL_FAILURES } from "../labels";
import { formatDateTime } from "../strings";
import { lines } from "./StudioPlan";

const TEXTS: [Exclude<keyof CharterText, "subtasks">, string, string][] = [
  ["persona_ar", "الدور", "جملة أو جملتان."],
  ["steps_ar", "الخطوات", "خطوة في كل سطر، من خطوتين إلى ست."],
  ["constraints_ar", "قيود إضافية", "قيد في كل سطر. تُضاف إلى قواعد المجال ولا تلغيها."],
  ["failure_criteria_ar", "معايير الفشل", "معيار في كل سطر."],
];
const flat = (v: string | string[]) => (typeof v === "string" ? v : v.join("\n"));

function Review({ build, proposal, text, domain, onSaved }: {
  build: Build; proposal: Proposal; text: CharterText; domain: Domain | undefined; onSaved: (said: string) => void;
}) {
  const [now, setNow] = useState(() => Object.fromEntries(TEXTS.map(([k]) => [k, flat(text[k])])));
  const [subtasks, setSubtasks] = useState(text.subtasks);
  const { busy, refused, run } = useRefusable();
  const edited = TEXTS.some(([k]) => now[k] !== flat(text[k])) || subtasks.join() !== text.subtasks.join();
  const send = (accept: boolean) =>
    run(async () => {
      const mine: CharterText = {
        persona_ar: (now.persona_ar ?? "").trim(), steps_ar: lines(now.steps_ar ?? ""),
        constraints_ar: lines(now.constraints_ar ?? ""), failure_criteria_ar: lines(now.failure_criteria_ar ?? ""), subtasks,
      };
      await studio.decideProposal(build.id, { accept, proposal_id: proposal.id, ...(accept && edited ? { text: mine } : {}) });
      onSaved(accept ? "قُبل النص ودخل الخطة. يلزم تشغيل جاف جديد." : "رُفض النص، والخطة كما كانت.");
    });
  return (
    <form
      aria-label="مراجعة نص النموذج"
      onSubmit={(e) => {
        e.preventDefault();
        void send(true);
      }}
    >
      <p>
        <span className="tag medium">كتبه نموذج، ولم يقبله أحد بعد</span> لا يدخل الخطة قبل قبولك. عدّل ما يلزم، ولا تكتب فيه أرقاماً.
      </p>
      {TEXTS.map(([k, label, hint]) => (
        <TextArea key={k} label={`${label} (نص النموذج)`} value={now[k] ?? ""} onChange={(v) => setNow({ ...now, [k]: v })}
          maxLength={2000} hint={hint} required />
      ))}
      <fieldset>
        <legend>المهام المقترحة من قائمة المجال</legend>
        {(domain?.subtasks ?? []).map((t) => (
          <label key={t.id} className="choice">
            <input type="checkbox" checked={subtasks.includes(t.id)}
              onChange={(e) => setSubtasks(e.target.checked ? [...subtasks, t.id] : subtasks.filter((x) => x !== t.id))} />
            {t.title_ar}
          </label>
        ))}
      </fieldset>
      <p className="actions">
        <button type="submit" disabled={busy || subtasks.length === 0}>
          {edited ? "اقبله بعد تعديلك" : "اقبله كما هو"}
        </button>
        <button type="button" disabled={busy} onClick={() => void send(false)}>
          ارفض نص النموذج
        </button>
      </p>
      <Refusal of={refused} />
    </form>
  );
}

export function StudioProposal({ build, domain, onSaved }: { build: Build; domain: Domain | undefined; onSaved: (said: string) => void }) {
  const { busy, refused, run } = useRefusable();
  const { proposal } = build;
  if (build.source === "agent_spec") return null; // مواصفة من مصادر مسجلة لا يكتبها نموذج
  const status = proposal?.status;
  return (
    <section aria-label="مقترح النموذج">
      <h4>صياغة بمساعدة نموذج (اختيارية)</h4>
      {status === "queued" ? (
        <p>
          {proposal?.message_ar ?? "الطلب في الطابور."}{" "}
          {proposal?.retry_at ? <>المحاولة التالية: <bdi>{formatDateTime(proposal.retry_at)}</bdi>. </> : null}
          <button type="button" onClick={() => onSaved("قُرئت حالة الطلب.")}>حدّث الحالة</button>
        </p>
      ) : null}
      {status === "failed" ? (
        <p>
          لم يصل نص صالح: {PROPOSAL_FAILURES[proposal?.code ?? ""] ?? "تعذر التوليد"}. الخطة تعمل بقالب المجال بلا نموذج.
        </p>
      ) : null}
      {status === "rejected" ? <p>رُفض آخر نص كتبه النموذج، ولم يدخل الخطة.</p> : null}
      {status === "accepted" ? <p>قبل إنسان آخر نص كتبه النموذج، وهو في الخطة أعلاه.</p> : null}
      {status === "pending_review" && proposal?.text ? (
        <Review key={proposal.id} build={build} proposal={proposal} text={proposal.text} domain={domain} onSaved={onSaved} />
      ) : null}
      {status !== "queued" && status !== "pending_review" ? (
        <p className="actions">
          <button type="button" disabled={busy}
            onClick={() => void run(async () => {
              await studio.propose(build.id);
              onSaved("أُرسل الطلب إلى الطابور. لا يتغير شيء في الخطة قبل أن تقبل النص.");
            })}>
            اطلب نصاً من النموذج
          </button>
        </p>
      ) : null}
      <Refusal of={refused} />
    </section>
  );
}
