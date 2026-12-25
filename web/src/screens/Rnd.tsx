/**
 * البحث والتطوير (C24، T-209-cont): الدراسات بأرقام إشاراتها كما سُجلت، وطلب بناء بديل من دراسة مجتازة،
 * وإغلاق دراسة بسبب مكتوب. البناء مسودة: لا نشر إلا بعد موافقة المشرف والإدارة.
 */
import { useCallback, useState } from "react";
import type { SessionInfo } from "../api/identity";
import { rnd } from "../api/rnd";
import type { Assessment, Study, StudyStatus } from "../api/rnd";
import { studio } from "../api/studio";
import { Loadable, useAction, useLoad } from "../components/async";
import { Select, ShortId, TextArea } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { SupervisorSelect } from "../components/supervisors";
import { Latin } from "../components/ui";
import { BUILD_STATUS, IMPACT_COMPONENTS, SIGNAL_VALUES, STUDY_STATUS, STUDY_UNMEASURED, STUDY_VERDICT, labelOf } from "../labels";
import { canForTenant } from "../permissions";
import { formatDateTime } from "../strings";
import { StudyFigures } from "./RndFigures";
import { BuildPanel } from "./StudioBuild";

function BuildRequestForm({ study, info, onDone }: { study: Study; info: SessionInfo; onDone: () => void }) {
  const [change, setChange] = useState("");
  const [goal, setGoal] = useState("");
  const [domain, setDomain] = useState("");
  const [supervisor, setSupervisor] = useState("");
  const { busy, refused, run } = useRefusable();
  // وكيل لم ينشره الاستوديو لا خطة له تُنسخ: يقولها الخادم فتظهر الحقول.
  const fresh = study.agent_id === null || refused?.code === "goal_needed" || goal !== "";
  const reference = useLoad(studio.reference, fresh);
  const ready = change.trim().length >= 3 && (!fresh || (goal.trim().length >= 3 && domain && supervisor));
  return (
    <form
      className="note"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await rnd.requestBuild(study.id, {
            change_ar: change.trim(),
            ...(supervisor ? { supervisor_user_id: supervisor } : {}),
            ...(fresh ? { goal_ar: goal.trim(), domain } : {}),
          });
          onDone();
        });
      }}
    >
      <p>
        {fresh
          ? "لا خطة منشورة تُنسخ، فاكتب هدف الفريق ومجاله واختر مشرفه."
          : "تُنسخ المسودة من الخطة المنشورة للوكيل القائم، ويبقى يعمل كما هو."}
      </p>
      <TextArea label="ما التغيير الذي يعالج الإشارة؟" value={change} onChange={setChange} maxLength={500} required
        hint="من 3 أحرف إلى 500. يظهر لمن يراجع المسودة." />
      {fresh ? (
        <>
          <TextArea label="هدف الفريق" value={goal} onChange={setGoal} maxLength={500} required />
          <Loadable of={reference}>
            {(r) => (
              <Select label="المجال" value={domain} onChange={setDomain} empty="اختر المجال" required
                options={r.domains.map((d) => [d.id, d.name_ar])} />
            )}
          </Loadable>
        </>
      ) : null}
      <SupervisorSelect unit={study.unit_id} value={supervisor} onChange={setSupervisor} without={info.user_id} required={fresh}
        empty={fresh ? "اختر المشرف" : "يبقى مشرف الوكيل الحالي"}
        hint="لا يُقبل من طلب البناء أو أدخل أرقام الأثر مشرفاً عند التقديم." />
      <button type="submit" disabled={busy || !ready}>
        اطلب مسودة البناء
      </button>
      <Refusal of={refused} />
    </form>
  );
}

function CloseForm({ study, onDone }: { study: Study; onDone: () => void }) {
  const [reason, setReason] = useState("");
  const action = useAction();
  return (
    <form
      className="note"
      onSubmit={(e) => {
        e.preventDefault();
        void action.run(async () => {
          await rnd.close(study.id, reason.trim());
          onDone();
          return null;
        });
      }}
    >
      <p>
        الإغلاق نهائي لهذه الدراسة، ويُسجل باسمك.
        {study.build && study.build.status !== "deployed" ? " ومسودة البناء المرتبطة بها لا تُقدَّم بعده." : ""}
      </p>
      <TextArea label="سبب الإغلاق" value={reason} onChange={setReason} maxLength={500} required hint="من 3 أحرف إلى 500." />
      <button type="submit" disabled={action.busy || reason.trim().length < 3}>
        أغلق الدراسة
      </button>
      {action.outcome}
    </form>
  );
}

/** الصافي كما حسبه المحرك: الساعات والمبالغ منفصلة إلا بتكلفة ساعة معتمدة. */
function NetResult({ of }: { of: Assessment }) {
  const { net_hours, net_amount, net_total, missing, estimated } = of.result;
  const names = (keys: string[]) => keys.map((k) => labelOf(IMPACT_COMPONENTS, k)).join("، ");
  return (
    <>
      {net_hours !== null ? <>. صافي الساعات <Latin>{net_hours}</Latin></> : null}
      {net_amount !== null ? <>. صافي المبلغ <Latin>{net_amount} {of.currency}</Latin></> : null}
      {net_total !== null ? <>. الصافي بتكلفة الساعة المعتمدة <Latin>{net_total} {of.currency}</Latin></> : null}
      {net_hours !== null || net_amount !== null ? <> خلال <Latin>{of.months}</Latin> شهراً</> : null}
      {missing.length > 0 ? <>. بلا قيمة: {names(missing)}</> : null}
      {estimated.length > 0 ? <>. <span className="tag medium">تقدير</span> {names(estimated)}</> : null}
    </>
  );
}

function SignalFigures({ study }: { study: Study }) {
  const { value, threshold, reason } = study.figures;
  return (
    <dl className="facts">
      <div>
        <dt>{SIGNAL_VALUES[study.signal]}</dt>
        <dd>
          {value === null ? `غير مقيس: ${labelOf(STUDY_UNMEASURED, reason ?? "")}` : <Latin>{value}</Latin>}
          {" "}(عتبة الجهة المعتمدة <Latin>{threshold}</Latin>)
        </dd>
      </div>
      <div>
        <dt>المصدر</dt>
        <dd>
          سجل القرار <ShortId id={study.proof.decision_record_id} />، المحرك <Latin>{study.proof.engine_id}</Latin>، عدد سجلاته{" "}
          <Latin>{study.records.length}</Latin>
          {study.peer_hidden ? "، والوكيل المقارَن به في وحدة لا تقرؤها" : ""}
        </dd>
      </div>
      {study.assessments.map((a) => (
        <div key={a.number}>
          <dt>
            حساب الأثر <Latin>{a.number}</Latin>
          </dt>
          <dd>
            {labelOf(STUDY_VERDICT, a.verdict)}
            {a.reason_ar ? `: ${a.reason_ar}` : ""}
            <NetResult of={a} />
            {a.note_ar ? <>. ملاحظة من أدخله: <bdi>{a.note_ar}</bdi></> : null}. سجل القرار{" "}
            <ShortId id={a.proof.decision_record_id} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

type Opened = "figures" | "build" | "close" | "draft" | null;

function StudyItem({ study, info, onDone }: { study: Study; info: SessionInfo; onDone: () => void }) {
  const [opened, setOpened] = useState<Opened>(null);
  const live = study.status === "open" || study.status === "passed";
  const mayBuild = study.status === "passed" && !study.build && canForTenant(info, "studio.design");
  const buttons: [Opened, string, boolean][] = [
    ["figures", "إدخال أرقام الأثر", study.status === "open" && canForTenant(info, "rnd.study.assess")],
    ["build", "طلب بناء بديل", mayBuild],
    ["draft", "متابعة مسودة البناء", !!study.build?.id],
    ["close", "إغلاق بسبب مكتوب", live && canForTenant(info, "rnd.study.assess")],
  ];
  return (
    <li className="panel">
      <h3>{study.title_ar}</h3>
      <p>
        الحالة: {labelOf(STUDY_STATUS, study.status)}
        {live && !study.still_observed ? "، ولم تعد الإشارة قائمة في آخر رصد" : ""}
        {study.agent_id ? <>، الوكيل <ShortId id={study.agent_id} /></> : null}
        {study.unit_id ? <>، الوحدة <ShortId id={study.unit_id} /></> : null}، فُتحت <bdi>{formatDateTime(study.opened_at)}</bdi>
      </p>
      <SignalFigures study={study} />
      {study.closed ? (
        <p className="note">
          أُغلقت <bdi>{formatDateTime(study.closed.closed_at)}</bdi>
          {study.closed.mine ? " بقرارك" : ""}. السبب: <bdi>{study.closed.reason_ar}</bdi>
        </p>
      ) : null}
      {study.build ? (
        <p>
          مسودة البناء: {labelOf(BUILD_STATUS, study.build.status)}
          {study.build.id ? "" : "، وتفاصيلها لمن يقرأ المصنع"}
        </p>
      ) : null}
      <p className="actions">
        {buttons
          .filter(([, , shown]) => shown)
          .map(([key, label]) => (
            <button key={key} type="button" aria-expanded={opened === key}
              onClick={() => setOpened(opened === key ? null : key)}>
              {label}
            </button>
          ))}
      </p>
      {opened === "figures" ? (
        <StudyFigures study={study} info={info}
          onDone={() => {
            setOpened(null);
            onDone();
          }} />
      ) : null}
      {opened === "build" ? <BuildRequestForm study={study} info={info} onDone={onDone} /> : null}
      {opened === "close" ? <CloseForm study={study} onDone={onDone} /> : null}
      {opened === "draft" && study.build?.id ? (
        <BuildPanel id={study.build.id} info={info} onDone={onDone} />
      ) : null}
    </li>
  );
}

const CHOICES: [StudyStatus, string][] = [
  ["passed", "اجتازت الأثر الصافي"],
  ["open", "مفتوحة تنتظر الحساب"],
  ["closed", "مغلقة بسبب"],
  ["dropped", "ساقطة"],
];

export function Rnd({ info }: { info: SessionInfo }) {
  const [status, setStatus] = useState<string>("");
  const loaded = useLoad(useCallback(() => rnd.studies(status), [status]), canForTenant(info, "rnd.study.read"));
  if (!canForTenant(info, "rnd.study.read"))
    return (
      <>
        <h1>البحث والتطوير</h1>
        <p>قراءة الدراسات لمالك معيار أو مراجع بنطاق الجهة.</p>
      </>
    );
  return (
    <>
      <h1>البحث والتطوير</h1>
      <p className="hint">
        دراسات فتحها تجاوز عتبة اعتمدتها الجهة. الأثر يحسبه محرك المنصة من أرقام بأدلتها. طلب البناء ينشئ مسودة، والنشر بعد موافقة المشرف واعتماد الإدارة.
      </p>
      <Select label="الحالة" value={status} onChange={setStatus} options={CHOICES} empty="القائمة: مفتوحة ومجتازة" />
      <Loadable of={loaded}>
        {({ items }) =>
          items.length === 0 ? (
            <p>لا دراسة بهذه الحالة.</p>
          ) : (
            <ul className="cards">
              {items.map((s) => (
                <StudyItem key={`${s.id}-${s.status}-${s.build?.status ?? ""}`} study={s} info={info} onDone={loaded.reload} />
              ))}
            </ul>
          )
        }
      </Loadable>
    </>
  );
}
