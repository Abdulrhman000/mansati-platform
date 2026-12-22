/**
 * مكتبة المراجع (``/library``، T-120): سؤال بغرض، ومعه إطار أو مرجع مسمّى اختيارياً. النتيجة تذكر الدليل
 * وطبعته وصفحته ومقطعاً قصيراً، ولا تسلّم ملفاً. «لم أجد» جواب عادي لا خطأ.
 */
import { useState } from "react";
import type { FormEvent } from "react";
import { excellence } from "../api/excellence";
import type { LibraryAnswer, LibraryResult } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { useAction, useLoad } from "../components/async";
import { FrameworkSelect, Select, TextArea, useFrameworks } from "../components/pickers";
import { Latin, Status } from "../components/ui";
import { PURPOSES } from "../labels";
import { useQuery } from "../nav";
import { canForTenant } from "../permissions";

function Result({ result, n }: { result: LibraryResult; n: number }) {
  const id = `result-${n}`;
  const english = result.language === "en";
  const notes = [result.note_ar, result.applicability.message_ar, ...result.warnings.map((w) => w.message_ar)];
  return (
    <li>
      <article className="panel" aria-labelledby={id}>
        <h3 id={id}>
          <bdi>{result.title_ar}</bdi>
        </h3>
        <p>
          الطبعة <Latin>{result.edition}</Latin>
          {result.edition_status === "old" ? " (سابقة)" : ""} · الصفحة <Latin>{result.page}</Latin> ·{" "}
          {result.strength_ar}
        </p>
        <blockquote lang={result.language} dir={english ? "ltr" : "rtl"}>
          {result.passage}
        </blockquote>
        {notes.filter(Boolean).map((note) => (
          <p key={note} className="hint">
            {note}
          </p>
        ))}
      </article>
    </li>
  );
}

export function Library({ info }: { info: SessionInfo }) {
  const allowed = canForTenant(info, "library.search");
  const frameworks = useFrameworks(info);
  const references = useLoad(excellence.references, allowed);
  const [framework, setFramework] = useState(useQuery().get("framework") ?? "");
  const [reference, setReference] = useState("");
  const [purpose, setPurpose] = useState("");
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<LibraryAnswer | null>(null);
  const { busy, run, outcome } = useAction();

  if (!allowed)
    return (
      <>
        <h1>مكتبة المراجع</h1>
        <p>
          البحث في المكتبة لمدير النظام ومالك المعيار والمراجع بمنحة على مستوى الجهة. اطلبها من مدير
          النظام.
        </p>
      </>
    );

  const guides = references.data?.references ?? [];
  const named = guides.find((r) => r.reference_id === reference);
  const purposes = Object.entries(PURPOSES).filter(([key]) => !named || named.purposes.includes(key));
  // غرض لا يخدمه المرجع المسمّى يعود فارغاً دائماً، فيُختار غيره.
  const chosen = purposes.some(([key]) => key === purpose) ? purpose : "";

  const search = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      setAnswer(null);
      setAnswer(
        await excellence.search({
          query: question.trim(),
          purpose: chosen,
          ...(framework ? { framework_id: framework } : {}),
          ...(reference ? { reference_id: reference } : {}),
        }),
      );
      return null;
    });
  };

  return (
    <>
      <h1>مكتبة المراجع</h1>
      <p>
        اسأل عن بند أو مفهوم، فتظهر مقاطع قصيرة من الأدلة المرجعية باسم الدليل وطبعته وصفحته. النص الكامل
        عند ناشر الدليل.
      </p>
      <form onSubmit={search} aria-label="البحث في المكتبة" className="panel">
        <TextArea label="السؤال" value={question} onChange={setQuestion} maxLength={2000} rows={2} required
          hint="كلمات تصف ما تبحث عنه، أو رقم البند." />
        <div className="filters">
          <Select label="المرجع (اختياري)" value={reference} onChange={setReference}
            empty={references.loading ? "جارٍ التحميل…" : "كل المراجع"}
            options={guides.map((r) => [r.reference_id, r.title_ar])}
            {...(references.error ? { hint: "تعذر تحميل قائمة المراجع." } : {})} />
          <Select label="الغرض" value={chosen} onChange={setPurpose} empty="اختر الغرض" options={purposes}
            required />
          <FrameworkSelect of={frameworks} value={framework} onChange={setFramework} empty="بلا إطار" />
        </div>
        <button type="submit" disabled={busy || !question.trim() || !chosen}>
          بحث
        </button>
      </form>
      {busy ? <Status>جارٍ البحث…</Status> : null}
      {outcome}
      {answer ? (
        <section aria-labelledby="results-title">
          <h2 id="results-title">النتائج</h2>
          {answer.results.length === 0 ? (
            <>
              <Status>{answer.message_ar ?? "لم أجد"}</Status>
              <p>لا مقطع يجيب عن السؤال في المراجع المتاحة لهذا الغرض. جرّب كلمات أخرى أو غرضاً آخر.</p>
            </>
          ) : (
            <>
              <Status>
                عدد النتائج: <Latin>{answer.results.length}</Latin>
              </Status>
              <ol className="cards">
                {answer.results.map((r, n) => (
                  <Result key={`${r.reference_id}:${r.language}:${r.page}`} result={r} n={n} />
                ))}
              </ol>
              <p className="hint">{answer.guidance_ar}</p>
            </>
          )}
        </section>
      ) : null}
    </>
  );
}
