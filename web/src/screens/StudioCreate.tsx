/** بدء مسودة في الاستوديو: من هدف مكتوب، أو من فجوات إطار. ومسار الإجراء يبدأ من شاشة الإجراءات. */
import { useState } from "react";
import type { SessionInfo } from "../api/identity";
import { studio } from "../api/studio";
import type { NewBuild, StudioReference } from "../api/studio";
import { FrameworkSelect, Select, TextArea, useFrameworks } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { SupervisorSelect } from "../components/supervisors";

export function StudioCreate({ info, reference, onDone }: { info: SessionInfo; reference: StudioReference; onDone: (id: string) => void }) {
  const [source, setSource] = useState<string>("goal");
  const [goal, setGoal] = useState("");
  const [domain, setDomain] = useState("");
  const [framework, setFramework] = useState("");
  const [specialists, setSpecialists] = useState<string[]>([]);
  const [supervisor, setSupervisor] = useState("");
  const frameworks = useFrameworks(info);
  const { busy, refused, run } = useRefusable();
  const offered = reference.domains.flatMap((d) => d.specialists);
  const advisor = source === "institutional_advisor";
  const ready = !!supervisor && (advisor ? !!framework : goal.trim().length >= 5);
  const body: NewBuild = advisor
    ? { source: "institutional_advisor", framework_id: framework, supervisor_user_id: supervisor, specialists }
    : { source: "goal", goal_ar: goal.trim(), supervisor_user_id: supervisor, ...(domain ? { domain } : {}) };
  return (
    <form
      className="panel"
      aria-label="مسودة جديدة"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => onDone((await studio.create(body)).id));
      }}
    >
      <h2>مسودة جديدة</h2>
      <p className="hint">المسودة لا تعمل. النشر بعد تشغيل جاف، وموافقة المشرف، واعتماد الإدارة.</p>
      <Select label="مصدر المسودة" value={source} onChange={setSource}
        options={[["goal", "هدف مكتوب"], ["institutional_advisor", "استشاري مؤسسي من فجوات إطار"]]}
        hint="وكيل لخطوة إجراء اعتُمد تحويلها يبدأ من شاشة تصفير البيروقراطية، وبديل وكيل قائم من شاشة البحث والتطوير." />
      {advisor ? (
        <>
          <FrameworkSelect of={frameworks} value={framework} onChange={setFramework} />
          {offered.length > 0 ? (
            <fieldset>
              <legend>متخصصون إضافيون (اختياري)</legend>
              {offered.map((s) => (
                <label key={s.key} className="choice">
                  <input type="checkbox" checked={specialists.includes(s.key)}
                    onChange={(e) => setSpecialists(e.target.checked ? [...specialists, s.key] : specialists.filter((k) => k !== s.key))} />
                  {s.name_ar}: {s.goal_ar}
                </label>
              ))}
            </fieldset>
          ) : null}
        </>
      ) : (
        <>
          <TextArea label="هدف الفريق" value={goal} onChange={setGoal} maxLength={500} required hint="جملة واحدة، من 5 أحرف إلى 500." />
          <Select label="المجال" value={domain} onChange={setDomain} empty="يُحدَّد من كلمات الهدف"
            options={reference.domains.map((d) => [d.id, d.has_team ? d.name_ar : `${d.name_ar} (لا مهارات معتمدة له بعد)`])} />
        </>
      )}
      <SupervisorSelect unit={null} value={supervisor} onChange={setSupervisor} required
        hint="من تشمل صلاحيته الجهة كلها. لعضو في وحدة بعينها غيّره من الخطة بعد إنشائها." />
      <button type="submit" disabled={busy || !ready}>أنشئ المسودة</button>
      <Refusal of={refused} />
    </form>
  );
}
