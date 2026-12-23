/**
 * الفجوات (``/gaps``، T-108): آخر تشغيل بترتيب أولويته، ولكل فجوة شدتها وسببها، وما يرتبط بها من أدلة.
 * البند المقترح لممارسة ليس ربطاً حتى يؤكده إنسان. التغطية عدد بنود أو نسبة أدلة، لا درجة جائزة.
 */
import { useCallback, useState } from "react";
import { ApiError } from "../api/client";
import { excellence } from "../api/excellence";
import type { Gap, GapRun, PracticeSuggestion } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { EvidenceLink, FrameworkSelect, Select, useFrameworks } from "../components/pickers";
import { Latin, Link, Status } from "../components/ui";
import { GAP_REASONS, GAP_TYPES, GAP_TYPE_REASONS, SEVERITY, labelOf } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { can, canForTenant } from "../permissions";
import { errorMessage, formatDateTime } from "../strings";
import { GapsExport } from "./Exports";

type Titles = ReadonlyMap<string, string>;

const reasonOf = (g: Gap) =>
  g.reason ? labelOf(GAP_REASONS, g.reason) : (GAP_TYPE_REASONS[g.type] ?? "سببها في سجل القرار.");

/** ``sop:X`` و ``mandate:X`` بالعربية؛ وغيرهما (ادعاء، دليل) له مكانه في البطاقة. */
function Practice({ code }: { code: string }) {
  const [kind = "", name = ""] = code.split(":");
  const label = { sop: "الإجراء", mandate: "الاختصاص" }[kind];
  return label ? (
    <>
      {label} <Latin>{name}</Latin>
    </>
  ) : (
    <Latin>{code}</Latin>
  );
}

function GapCard({ gap, titles, framework, info, guessed }: {
  gap: Gap;
  titles: Titles;
  framework: string;
  info: SessionInfo;
  /** بند الفجوة مقترح لم يؤكده إنسان. */
  guessed: boolean;
}) {
  const id = `gap-${gap.id}`;
  const suspended = gap.suspended_evidence_ids ?? [];
  const evidence = [...new Set([
    ...gap.evidence_item_ids,
    ...gap.sources.filter((s) => s.kind === "evidence_item").map((s) => s.ref),
  ])].filter((e) => !suspended.includes(e));
  const place = { framework, node: gap.node_id };
  const key = gap.criterion_key ?? undefined;
  return (
    <li>
      <article className="panel" aria-labelledby={id}>
        <h3 id={id}>{labelOf(GAP_TYPES, gap.type)}</h3>
        <p>
          <span className={`tag ${gap.severity}`}>الشدة: {labelOf(SEVERITY, gap.severity)}</span>{" "}
          <span className="tag">
            {gap.violation ? "مخالفة لبند إلزامي" : gap.obligation === "advisory" ? "بند إرشادي، ليست مخالفة" : "ليست مخالفة"}
          </span>
        </p>
        <p>
          {gap.node_code ? (
            <>
              {guessed ? "بند مقترح لم يؤكده إنسان" : "البند"} <Latin>{gap.node_code}</Latin>
              {titles.has(gap.node_code) ? <> · <bdi>{titles.get(gap.node_code)}</bdi></> : null}
            </>
          ) : (
            "على الإطار كله"
          )}
          {gap.period ? <> · الفترة <Latin>{gap.period}</Latin></> : null}
          {gap.subject && /^(sop|mandate):/.test(gap.subject) ? <> · <Practice code={gap.subject} /></> : null}
        </p>
        <p>السبب: {reasonOf(gap)}</p>
        {suspended.length ? (
          <p>
            سببها دليل معتمد موقوف احتسابه حتى يُراجع، لا دليل مفقود:{" "}
            {suspended.map((e) => <span key={e}><EvidenceLink id={e} /> </span>)}
          </p>
        ) : null}
        {evidence.length ? (
          <p>أدلة ذات صلة: {evidence.map((e) => <span key={e}><EvidenceLink id={e} /> </span>)}</p>
        ) : null}
        {gap.node_id && !guessed ? (
          <p>
            {can(info, "evidence.submit", key) ? (
              <><Link to={withQuery("/evidence", { ...place, requirement: gap.requirement_id })}>رفع دليل لهذا البند</Link>{" "}</>
            ) : null}
            {can(info, "draft.request", key) ? <Link to={withQuery("/reports", place)}>طلب مسودة للبند</Link> : null}
          </p>
        ) : null}
      </article>
    </li>
  );
}

function Suggestions({ run, framework, titles, info, onChanged }: {
  run: GapRun;
  framework: string;
  titles: Titles;
  info: SessionInfo;
  onChanged: () => void;
}) {
  const action = useAction();
  const keys = new Map(run.gaps.map((g) => [g.id, g.criterion_key]));
  const decide = (s: { practice: string; node_code: string }, call: typeof excellence.linkPractice, done: string) =>
    void action.run(async () => {
      await call(framework, s.practice, s.node_code);
      onChanged();
      return `${done} يظهر أثره في الفجوات بعد إعادة الحساب.`;
    });
  const may = (s: PracticeSuggestion) => can(info, "gap.link", keys.get(s.gap_id) ?? undefined);
  return (
    <section aria-labelledby="suggested-title">
      <h2 id="suggested-title">بنود مقترحة تنتظر قرار إنسان</h2>
      {action.outcome}
      {run.practice_suggestions.length === 0 ? <p>لا بند مقترحاً ينتظر القرار.</p> : (
        <ul className="cards">
          {run.practice_suggestions.map((s) => {
            const name = `${s.practice} بالبند ${s.node_code}`;
            return (
              <li key={`${s.practice}:${s.node_code}`} className="panel">
                <p>
                  <Practice code={s.practice} /> ← البند <Latin>{s.node_code}</Latin>
                  {titles.has(s.node_code) ? <> · <bdi>{titles.get(s.node_code)}</bdi></> : null}
                </p>
                <p className="hint">{s.label_ar}</p>
                {s.matched_terms.length ? <p>كلمات مشتركة (بعد توحيد كتابة الهمزات والتاء المربوطة): <bdi>{s.matched_terms.join("، ")}</bdi></p> : null}
                {s.matched_links.length ? (
                  <p>ممارسات قريبة رُبطت بالبند: {s.matched_links.map((c) => <span key={c}><Practice code={c} /> </span>)}</p>
                ) : null}
                {may(s) ? (
                  <>
                    <button type="button" disabled={action.busy} aria-label={`تأكيد ربط ${name}`}
                      onClick={() => decide(s, excellence.linkPractice, "رُبطت الممارسة بالبند.")}>
                      تأكيد الربط
                    </button>
                    <button type="button" disabled={action.busy} aria-label={`رفض ربط ${name}`}
                      onClick={() => {
                        if (window.confirm("رفض الاقتراح؟ لن يُقترح هذا البند للممارسة ثانية."))
                          decide(s, excellence.rejectPractice, "رُفض الاقتراح.");
                      }}>
                      رفض
                    </button>
                  </>
                ) : <p>يؤكده مالك هذا المعيار أو يرفضه.</p>}
              </li>
            );
          })}
        </ul>
      )}
      {run.practice_links.length ? (
        <details>
          <summary>ممارسات ربطها إنسان</summary>
          <ul>
            {run.practice_links.map((l) => (
              <li key={`${l.practice}:${l.node_code}`}>
                <Practice code={l.practice} /> ← البند <Latin>{l.node_code}</Latin>{" "}
                {can(info, "gap.link") ? (
                  <button type="button" className="link-button" disabled={action.busy}
                    aria-label={`فك ربط ${l.practice} بالبند ${l.node_code}`}
                    onClick={() => decide(l, excellence.unlinkPractice, "فُك الربط.")}>
                    فك الربط
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </section>
  );
}

function Summary({ run }: { run: GapRun }) {
  const ratio = run.coverage.coverage;
  return (
    <section aria-labelledby="summary-title">
      <h2 id="summary-title">التغطية</h2>
      <p>
        حُسبت في <bdi>{formatDateTime(run.computed_at)}</bdi>. {run.partial ? "المعروض معايير نطاقك وحدها." : ""}
      </p>
      {run.stale ? (
        <div role="alert" className="alert error">
          <p>هذا الحساب لا يصف الحال الآن:</p>
          <ul>{run.stale_reasons.map((r) => <li key={r.code}>{r.message_ar}</li>)}</ul>
        </div>
      ) : null}
      {run.stale_scope_ar ? <p className="hint">{run.stale_scope_ar}</p> : null}
      <p>{run.coverage_summary.message_ar}</p>
      {ratio !== null ? (
        <p>
          تغطية متطلبات الأدلة: <Latin>{Number((Number(ratio) * 100).toFixed(1))}%</Latin>. نسبة أدلة محسوبة، وليست
          درجة في جائزة.
        </p>
      ) : null}
      {run.suspension ? (
        <div role="note" className="alert info">
          <p>{run.suspension.message_ar}</p>
          <ul>
            {run.suspension.items.map((i) => (
              <li key={i.evidence_id}>
                <EvidenceLink id={i.evidence_id} /> على البند <Latin>{i.node_code}</Latin>
                {i.conflict_ids.map((c) => (
                  <span key={c}> · <Link to={withQuery("/evidence", { conflict: c })}>افتح التعارض</Link></span>
                ))}
              </li>
            ))}
          </ul>
          {run.suspension.hidden ? <p>أدلة أخرى خارج نطاقك: <Latin>{run.suspension.hidden}</Latin></p> : null}
        </div>
      ) : null}
    </section>
  );
}

function GapList({ run, ...card }: { run: GapRun; titles: Titles; framework: string; info: SessionInfo }) {
  const [severity, setSeverity] = useState("");
  const [type, setType] = useState("");
  const linked = new Set(run.practice_links.map((l) => `${l.practice} ${l.node_code}`));
  const guessed = (g: Gap) => Boolean(g.suggestion) && !linked.has(`${g.subject} ${g.node_code}`);
  const shown = run.gaps.filter((g) => (!severity || g.severity === severity) && (!type || g.type === type));
  const types = [...new Set(run.gaps.map((g) => g.type))];
  return (
    <section aria-labelledby="gaps-title">
      <h2 id="gaps-title">قائمة الفجوات</h2>
      {run.gaps.length === 0 ? <p>لا فجوات في هذا الحساب ضمن نطاقك.</p> : (
        <>
          <p className="hint">{run.gap_order.message_ar}</p>
          <div className="filters">
            <Select label="الشدة" value={severity} onChange={setSeverity} empty="كل الدرجات" options={Object.entries(SEVERITY)} />
            <Select label="نوع الفجوة" value={type} onChange={setType} empty="كل الأنواع"
              options={types.map((t) => [t, labelOf(GAP_TYPES, t)])} />
          </div>
          <Status>المعروض: <Latin>{shown.length}</Latin> من <Latin>{run.gaps.length}</Latin></Status>
          <ol className="cards">
            {shown.map((g) => <GapCard key={g.id} gap={g} guessed={guessed(g)} {...card} />)}
          </ol>
        </>
      )}
    </section>
  );
}

function FrameworkGaps({ framework, info }: { framework: string; info: SessionInfo }) {
  const run = useLoad(useCallback(() => excellence.gaps(framework), [framework]));
  const nodes = useLoad(useCallback(() => excellence.readiness(framework), [framework]));
  const titles: Titles = new Map(nodes.data?.nodes.map((n) => [n.code, n.title_ar]));
  const action = useAction();
  return (
    <>
      {canForTenant(info, "gap.run") ? (
        <button type="button" disabled={action.busy}
          onClick={() =>
            void action.run(async () => {
              await excellence.runGaps(framework);
              run.reload();
              return "اكتمل حساب الفجوات.";
            })
          }>
          {action.busy ? "جارٍ الحساب…" : "حساب الفجوات الآن"}
        </button>
      ) : (
        <p className="hint">حساب الفجوات لمالك المعيار أو المراجع بمنحة على مستوى الجهة.</p>
      )}
      {action.outcome}
      {run.error instanceof ApiError && run.error.status === 404 ? (
        <p>{errorMessage(run.error)}</p>
      ) : (
      <Loadable of={run}>
        {(data) => (
          <>
            <Summary run={data} />
            <GapsExport framework={framework} info={info} />
            <Suggestions run={data} framework={framework} titles={titles} info={info} onChanged={run.reload} />
            <GapList run={data} framework={framework} titles={titles} info={info} />
          </>
        )}
      </Loadable>
      )}
    </>
  );
}

export function Gaps({ info }: { info: SessionInfo }) {
  const framework = useQuery().get("framework") ?? "";
  const frameworks = useFrameworks(info);
  if (!can(info, "gap.read"))
    return (
      <>
        <h1>الفجوات والجاهزية</h1>
        <p>قراءة الفجوات لمالك المعيار ومساهم الأدلة والمراجع، كل في نطاقه. دورك الحالي لا يشملها.</p>
      </>
    );
  return (
    <>
      <h1>الفجوات والجاهزية</h1>
      <FrameworkSelect of={frameworks} value={framework}
        onChange={(id) => navigate(withQuery("/gaps", { framework: id }), { replace: true })} />
      {framework ? <FrameworkGaps key={framework} framework={framework} info={info} /> : null}
    </>
  );
}
