/** خطة المسودة كما سيختمها الخادم: الميثاق وأسئلته، والأعضاء ومشرفوهم، ومواصفة وكيل من مسار معتمد. */
import { useState } from "react";
import type { Build, BuildChange, Domain, SpecField } from "../api/studio";
import { useAction } from "../components/async";
import { Select, ShortId, TextArea } from "../components/pickers";
import { SupervisorSelect } from "../components/supervisors";
import { Latin } from "../components/ui";
import { SPEC_STATES, labelOf } from "../labels";

export type Change = (body: BuildChange, said: string) => Promise<void>;
interface Editing {
  build: Build;
  /** ``null``: للقراءة. */
  change: Change | null;
  busy: boolean;
}

const Lines = ({ title, items, none = "لا شيء" }: { title: string; items: string[]; none?: string }) => (
  <div>
    <dt>{title}</dt>
    <dd>
      {items.length === 0 ? none : (
        <ul>
          {items.map((t, i) => (
            <li key={i}>
              <bdi>{t}</bdi>
            </li>
          ))}
        </ul>
      )}
    </dd>
  </div>
);

function Questions({ build, change, busy }: Editing) {
  const { questions } = build.charter;
  const [given, setGiven] = useState<Record<string, string>>({});
  if (questions.length === 0) return null;
  const open = questions.filter((q) => q.answer === null).length;
  return (
    <form
      aria-label="أسئلة السياسة"
      onSubmit={(e) => {
        e.preventDefault();
        void change?.({ answers: given }, "حُفظت الإجابات. يلزم تشغيل جاف جديد.");
      }}
    >
      <h4>أسئلة السياسة</h4>
      <p>{open === 0 ? "أُجيب عنها كلها." : <>بلا إجابة: <Latin>{open}</Latin>. لا تشغيل جاف قبل إجابتها.</>}</p>
      {change === null ? (
        <ul>
          {questions.map((q) => (
            <li key={q.id}>
              {q.text_ar} <strong>{q.options.find((o) => o.id === q.answer)?.label_ar ?? "بلا إجابة"}</strong>
            </li>
          ))}
        </ul>
      ) : (
        <>
          {questions.map((q) => (
            <Select key={q.id} label={q.text_ar} value={given[q.id] ?? q.answer ?? ""} empty="بلا إجابة"
              onChange={(v) => setGiven({ ...given, [q.id]: v })}
              options={q.options.map((o) => [o.id, o.recommended ? `${o.label_ar} (الموصى به)` : o.label_ar])} />
          ))}
          <p className="actions">
            <button type="submit" disabled={busy || Object.values(given).filter(Boolean).length === 0}>
              احفظ الإجابات
            </button>
            {open > 0 ? (
              <button type="button" disabled={busy}
                onClick={() => void change({ adopt_recommended: true }, "اعتُمد الموصى به لما لم يُجب عنه. يلزم تشغيل جاف جديد.")}>
                اعتمد الموصى به لما لم يُجب عنه
              </button>
            ) : null}
          </p>
        </>
      )}
    </form>
  );
}

function Members({ build, change, busy, userId }: Editing & { userId: string }) {
  const [editing, setEditing] = useState<string | null>(null);
  const [chosen, setChosen] = useState("");
  return (
    <>
      <h4>أعضاء الفرقة</h4>
      {build.members.length === 0 ? <p>لا عضو بعد.</p> : null}
      <ul className="cards">
        {build.members.map((m) => (
          <li key={m.key} className="note">
            <strong>{m.name_ar}</strong>: <bdi>{m.goal_ar}</bdi>
            <dl className="facts">
              <div>
                <dt>الوحدة</dt>
                <dd>{m.unit?.name_ar ?? "بلا وحدة، بنطاق الجهة"}</dd>
              </div>
              <div>
                <dt>المهارات</dt>
                <dd><Latin>{m.skills.join(", ")}</Latin></dd>
              </div>
              <div>
                <dt>سبب وجوده</dt>
                <dd>{m.invocation_reason.text_ar}</dd>
              </div>
              <div>
                <dt>المشرف البشري</dt>
                <dd>
                  {m.supervisor_user_id === userId ? "أنت" : <ShortId id={m.supervisor_user_id} />}
                </dd>
              </div>
            </dl>
            {change && build.source !== "agent_spec" ? (
              <p className="actions">
                <button type="button" aria-expanded={editing === m.key}
                  onClick={() => {
                    setEditing(editing === m.key ? null : m.key);
                    setChosen("");
                  }}>
                  تغيير مشرف {m.name_ar}
                </button>
              </p>
            ) : null}
            {editing === m.key && change ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void change({ members: [{ key: m.key, supervisor_user_id: chosen }] }, "تغيّر المشرف. يلزم تشغيل جاف جديد.");
                }}
              >
                <SupervisorSelect unit={m.unit?.id ?? null} value={chosen} onChange={setChosen} required
                  {...(build.source === "rnd_study" ? { without: userId } : {})} />
                <button type="submit" disabled={busy || !chosen}>احفظ المشرف</button>
              </form>
            ) : null}
          </li>
        ))}
      </ul>
      {build.deferred.length > 0 ? (
        <p>
          أُجّل ما زاد على حد الفرقة: وحدات <Latin>{build.deferred.map((d) => d.unit_code ?? "-").join(", ")}</Latin>.
        </p>
      ) : null}
    </>
  );
}

/** ما لا مصدر مسجل له يكتبه إنسان؛ والمسجل يُصحَّح في مصدره. */
const WRITABLE = ["inputs", "outputs", "success_indicators", "decision_limits"];
const entered = (f: SpecField | undefined) => (f?.items ?? []).filter((i) => i.basis === "entered").map((i) => i.text_ar);
const open = (f: SpecField | undefined) => f?.state === "missing" || f?.state === "entered";
export const lines = (text: string) => text.split("\n").map((t) => t.trim()).filter(Boolean);

function SpecForm({ build, change, domain }: { build: Build; change: Change; domain: Domain | undefined }) {
  const fields = build.spec?.fields ?? {};
  const writable = WRITABLE.filter((k) => open(fields[k]));
  const [text, setText] = useState<Record<string, string>>(
    () => Object.fromEntries(writable.map((k) => [k, entered(fields[k]).join("\n")])),
  );
  const [skills, setSkills] = useState<string[]>(entered(fields.skills));
  const { busy, run, outcome } = useAction();
  return (
    <form
      aria-label="حقول المواصفة"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const spec = Object.fromEntries(writable.map((k) => [k, lines(text[k] ?? "")]));
          await change({ spec: { ...spec, ...(open(fields.skills) ? { skills } : {}) } }, "حُفظت المواصفة. يلزم تشغيل جاف جديد.");
          return null;
        });
      }}
    >
      {writable.map((k) => (
        <TextArea key={k} label={fields[k]?.title_ar ?? k} value={text[k] ?? ""} maxLength={6000}
          onChange={(v) => setText({ ...text, [k]: v })} hint="بند في كل سطر. يُسجل باسمك ووقته." />
      ))}
      {open(fields.skills) ? (
        <fieldset>
          <legend>المهارات المعتمدة لهذا المجال</legend>
          {(domain?.skills ?? []).length === 0 ? <p>لا مهارات معتمدة لهذا المجال في الكتالوج بعد.</p> : null}
          {(domain?.skills ?? []).map((s) => (
            <label key={s} className="choice">
              <input type="checkbox" checked={skills.includes(s)}
                onChange={(e) => setSkills(e.target.checked ? [...skills, s] : skills.filter((x) => x !== s))} />
              <Latin>{s}</Latin>
            </label>
          ))}
        </fieldset>
      ) : null}
      <button type="submit" disabled={busy}>احفظ المواصفة</button>
      {outcome}
    </form>
  );
}

function SpecView({ build, change, domain }: { build: Build; change: Change | null; domain: Domain | undefined }) {
  const { spec } = build;
  if (!spec) return null;
  return (
    <section aria-label="مواصفة الوكيل">
      <h4>مواصفة الوكيل من الخطوة <Latin>{spec.step_no}</Latin>، خط الأساس <Latin>{spec.baseline_version}</Latin></h4>
      {spec.stale_reasons.map((r) => (
        <p key={r.code} className="alert error">{r.message_ar}</p>
      ))}
      <dl className="facts">
        {Object.entries(spec.fields).map(([key, f]) => (
          <Lines key={key} title={`${f.title_ar} (${labelOf(SPEC_STATES, f.state)})`} items={f.items.map((i) => i.text_ar)} />
        ))}
      </dl>
      {change ? <SpecForm key={build.updated_at} build={build} change={change} domain={domain} /> : null}
    </section>
  );
}

export function StudioPlan({ build, change, busy, userId, domain }: Editing & { userId: string; domain: Domain | undefined }) {
  const c = build.charter;
  return (
    <section aria-label="الخطة">
      <h3>الخطة</h3>
      {c.llm_assisted ? <p><span className="tag medium">نص كتبه نموذج وقبله إنسان</span></p> : null}
      <dl className="facts">
        <Lines title="الهدف" items={[c.goal_ar]} />
        <Lines title="المجال" items={[c.domain_name_ar]} />
        <Lines title="الدور" items={[c.persona_ar]} />
        <Lines title="الخطوات" items={c.steps_ar} />
        <Lines title="المهام" items={c.subtasks.map((t) => t.title_ar)} />
        <Lines title="قيود إضافية" items={c.constraints_ar} none="لا قيود فوق القواعد أدناه" />
        <Lines title="معايير الفشل" items={c.failure_criteria_ar} />
      </dl>
      <details>
        <summary>القواعد التي يعمل بها (<Latin>{c.dimensions.length}</Latin>)</summary>
        <ul>
          {c.dimensions.map((d) => (
            <li key={d.id}>
              {d.title_ar}: {d.rule_ar}
            </li>
          ))}
        </ul>
      </details>
      <SpecView build={build} change={change} domain={domain} />
      <Questions key={`q${build.updated_at}`} build={build} change={change} busy={busy} />
      <Members build={build} change={change} busy={busy} userId={userId} />
    </section>
  );
}
