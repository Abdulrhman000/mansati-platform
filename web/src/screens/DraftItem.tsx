/**
 * مسودة واحدة (T-111؛ CLAUDE.md §3.1 و §3.4، CR-004): كل جملة بأدلتها وادعائها، والشرح بثلاثة مستويات
 * (سطر، ثم خطوات، ثم المسار الكامل)، وما يمنع اعتمادها، والقرار البشري على النسخة التي قُرئت.
 */
import { useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import type { ReactNode, Ref } from "react";
import { excellence } from "../api/excellence";
import type { Claim, CritiqueNote, DraftTrace } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { EvidenceLink, TextArea } from "../components/pickers";
import { ErrorAlert, Latin, Status } from "../components/ui";
import { DRAFT_FLAGS, DRAFT_STATUS, PROOF_DEGREES, labelOf } from "../labels";
import { can } from "../permissions";
import { formatDateTime } from "../strings";
import { CritiqueState, MARKS, Notes, placeSuggestion, waitsForCritic } from "./Critique";

const WORKING = ["requested", "generating"];
const EDITABLE = ["gate_failed", "provenance_failed", "awaiting_review", "changes_requested"];
const REFRESH_MS = 5000;

/** مواضع الجمل بمحارف Unicode كما يعدّها الخادم، لا بوحدات UTF-16. */
export function sentenceText(text: string, start: number, end: number): string {
  return Array.from(text).slice(start, end).join("").replace(MARKS, "").trim();
}

type Titles = ReadonlyMap<string, string>;
type OnUse = ((note: CritiqueNote) => void) | null;

function Sources({ ids, titles }: { ids: string[]; titles: Titles }) {
  return (
    <ul className="sources">
      {ids.map((id) => (
        <li key={id}>
          <EvidenceLink id={id}>{titles.has(id) ? <bdi>{titles.get(id)}</bdi> : undefined}</EvidenceLink>
        </li>
      ))}
    </ul>
  );
}

function ClaimDetails({ claim, titles }: { claim: Claim; titles: Titles }) {
  const parts: [string, ReactNode][] = [
    ["المتطلب", claim.requirement_ar],
    ["الادعاء", claim.statement_ar],
    ["الدليل", claim.evidence_item_ids.length ? <Sources key="e" ids={claim.evidence_item_ids} titles={titles} /> : "لا دليل معتمداً"],
    ["كفاية الدليل", claim.sufficiency_ar],
    ["حدود الاستنتاج", claim.limits_ar],
    ["التقييم", claim.assessment_ar],
    ["التوصية", claim.recommendation_ar],
  ];
  return (
    <details>
      <summary>
        الادعاء ودرجة إثباته: {claim.proof_degree ? labelOf(PROOF_DEGREES, claim.proof_degree) : "بلا دليل معتمد"}
      </summary>
      <dl className="facts">
        {parts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{typeof value === "string" ? <bdi>{value.replace(MARKS, "")}</bdi> : value}</dd>
          </div>
        ))}
      </dl>
    </details>
  );
}

function Text({ view, titles, onUse }: { view: DraftTrace; titles: Titles; onUse: OnUse }) {
  const { text_ar: text, sentences = [] } = view.draft;
  if (!text) return null;
  const claims = new Map(view.claims.map((c) => [c.id, c]));
  const notes = view.critique?.notes.filter((n) => n.field === "text_ar") ?? [];
  const starts = new Set(sentences.map((s) => s.offset));
  return (
    <section aria-labelledby="text-title">
      <h2 id="text-title">النص بإسناد كل جملة</h2>
      <ol className="cards">
        {sentences.map((s) => {
          const body = sentenceText(text, s.offset, s.end_offset);
          const about = <Notes notes={notes.filter((n) => n.offset === s.offset)} onUse={onUse} />;
          if (s.kind === "heading")
            return (
              <li key={s.offset}>
                <h3>
                  <bdi>{body}</bdi>
                </h3>
                {about}
              </li>
            );
          const own = s.claim_ids.flatMap((id) => claims.get(id) ?? []);
          return (
            <li key={s.offset} className="panel">
              <p>
                <bdi>{body}</bdi>
              </p>
              {s.evidence_item_ids.length ? (
                <>
                  <p className="hint">أدلتها:</p>
                  <Sources ids={s.evidence_item_ids} titles={titles} />
                </>
              ) : own.length === 0 ? (
                <p className="hint">لا دليل ولا ادعاء مسجلاً لهذه الجملة.</p>
              ) : null}
              {own.map((c) => (
                <ClaimDetails key={c.id} claim={c} titles={titles} />
              ))}
              {about}
            </li>
          );
        })}
      </ol>
      <Notes notes={notes.filter((n) => !starts.has(n.offset))} onUse={onUse} />
    </section>
  );
}

function Problems({ view }: { view: DraftTrace }) {
  const { flags, invalidated, gate_findings: findings = [] } = view.draft;
  const blocking = findings.filter((f) => f.severity === "block");
  const notes = findings.filter((f) => f.severity === "warn");
  const list = (items: typeof findings) => (
    <ul>
      {items.map((f, n) => (
        <li key={n}>
          <bdi>{f.message_ar.replace(MARKS, "")}</bdi>
          {f.alternative_ar ? <> البديل المقترح: <bdi>{f.alternative_ar}</bdi></> : null}
        </li>
      ))}
    </ul>
  );
  return (
    <>
      {flags.length || invalidated ? (
        <div role="alert" className="alert error">
          <ul>
            {flags.map((f) => (
              <li key={f}>{labelOf(DRAFT_FLAGS, f)}</li>
            ))}
            {view.flag_reasons.map((r) => (
              <li key={`${r.evidence_item_id}:${r.reason}`}>
                <EvidenceLink id={r.evidence_item_id} />: {r.message_ar}
              </li>
            ))}
            {invalidated ? <li>أبطل تغيير سوق الجهة هذه المسودة؛ تحريرها يعيد فحصها بقواعد السوق الجديد.</li> : null}
          </ul>
        </div>
      ) : null}
      {blocking.length ? (
        <section aria-labelledby="blocking-title" className="panel">
          <h2 id="blocking-title">{view.draft.text_ar ? "ما يمنع عرضها للاعتماد" : "لماذا لم تُكتب"}</h2>
          {list(blocking)}
        </section>
      ) : null}
      {notes.length ? (
        <details>
          <summary>
            ملاحظات للمراجع: <Latin>{notes.length}</Latin>
          </summary>
          {list(notes)}
        </details>
      ) : null}
    </>
  );
}

function Reasoning({ view, titles }: { view: DraftTrace; titles: Titles }) {
  const steps = view.draft.reasoning_steps ?? [];
  if (steps.length === 0) return null;
  return (
    <section aria-labelledby="steps-title">
      <h2 id="steps-title">خطوات الاستدلال</h2>
      <ol>
        {steps.map((s, n) => (
          <li key={n}>
            <bdi>{s.text_ar.replace(MARKS, "")}</bdi>
            <Sources ids={s.refs.filter((r) => r.kind === "evidence_item").map((r) => r.id)} titles={titles} />
          </li>
        ))}
      </ol>
      <details>
        <summary>المسار الكامل</summary>
        <p>الأدلة التي قرأها النموذج:</p>
        <Sources ids={view.evidence.map((e) => e.id)} titles={titles} />
        {view.decision_records.length ? <p>الحسابات التي استندت إليها:</p> : null}
        <ul>
          {view.decision_records.map((d) => (
            <li key={d.id}>
              <Latin>
                {d.engine_id} {d.engine_version}
              </Latin>{" "}
              في <bdi>{formatDateTime(d.computed_at)}</bdi>، السجل <Latin>{d.id}</Latin>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

interface ActionProps {
  view: DraftTrace;
  info: SessionInfo;
  onChanged: (done: string) => void;
}

function Review({ view, info, onChanged }: ActionProps) {
  const { busy, run, outcome } = useAction();
  const [notes, setNotes] = useState("");
  const [read, setRead] = useState(false);
  const [without, setWithout] = useState(false);
  const { draft } = view;
  if (draft.status !== "awaiting_review") return null;
  const waiting = waitsForCritic(view);
  const blocked = draft.flags.length > 0 || draft.invalidated !== null || (waiting && !without);
  const send = (decision: "approve" | "request_changes") =>
    void run(async () => {
      await excellence.reviewDraft(draft.id, {
        decision,
        revision: draft.revision,
        ...(notes.trim() ? { notes_ar: notes.trim() } : {}),
        ...(decision === "approve" && waiting && without ? { without_critique: true as const } : {}),
      });
      onChanged(decision === "approve" ? "اعتُمدت المسودة." : "أُعيدت المسودة لطلب تعديل.");
      return null;
    });
  let body: ReactNode;
  if (view.decision.reason === "author") {
    const requested = view.authors.some((a) => a.user_id === info.user_id && a.requested);
    body = (
      <p>
        {requested ? "طلبت هذه المسودة" : "حررت هذه المسودة"}، فيعتمدها غيرك: من كتبها لا يبت فيها. تظهر
        لمراجعي المعيار في قائمة مسوداتهم.
      </p>
    );
  } else if (!view.decision.can_decide)
    body = <p>يعتمدها مالك المعيار أو المراجع في نطاق هذا المعيار.</p>;
  else
    body = (
      <>
        <TextArea label="ملاحظات المراجعة" value={notes} onChange={setNotes} maxLength={2000}
          hint="إلزامية عند طلب التعديل." />
        <p>
          <label>
            <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> قرأت النص وأدلة
            جمله في هذه النسخة.
          </label>
        </p>
        {waiting ? (
          <>
            <p>الاعتماد ينتظر الناقد التحريري. طلب التعديل لا ينتظره.</p>
            <p>
              <label>
                <input type="checkbox" checked={without} onChange={(e) => setWithout(e.target.checked)} /> أعتمد
                بلا انتظار ملاحظات الناقد، ويُسجل ذلك في التدقيق.
              </label>
            </p>
          </>
        ) : null}
        <button type="button" disabled={busy || blocked || !read} onClick={() => send("approve")}>
          اعتماد المسودة
        </button>
        <button type="button" disabled={busy || !notes.trim()} onClick={() => send("request_changes")}>
          طلب تعديل
        </button>
      </>
    );
  return (
    <section aria-labelledby="review-title" className="panel">
      <h2 id="review-title">قرار الإنسان</h2>
      {body}
      {outcome}
    </section>
  );
}

const canEdit = ({ draft, place }: DraftTrace, info: SessionInfo) =>
  Boolean(draft.text_ar) && EDITABLE.includes(draft.status) && draft.flags.length === 0 &&
  can(info, "draft.request", place.criterion_key);

interface Editor {
  use: (note: CritiqueNote) => void;
}

function Edit({ view, info, onChanged, ref }: ActionProps & { ref: Ref<Editor> }) {
  const { draft } = view;
  const { busy, run, outcome } = useAction();
  const [text, setText] = useState(draft.text_ar ?? "");
  const [summary, setSummary] = useState(draft.summary_ar ?? "");
  const [moved, setMoved] = useState<{ field: CritiqueNote["field"]; at: [number, number] | null } | null>(null);
  const box = useRef<HTMLDetailsElement>(null);
  const textArea = useRef<HTMLTextAreaElement>(null);
  const summaryArea = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => ({
    use: (note) => {
      const [current, set] = note.field === "text_ar" ? [text, setText] : [summary, setSummary];
      const placed = placeSuggestion(current, draft[note.field] ?? "", note);
      if (placed) set(placed.text);
      if (box.current) box.current.open = true;
      setMoved({ field: note.field, at: placed && [placed.start, placed.end] });
    },
  }));
  useEffect(() => {
    if (!moved) return;
    const area = (moved.field === "text_ar" ? textArea : summaryArea).current;
    area?.focus();
    if (moved.at) area?.setSelectionRange(...moved.at);
  }, [moved, textArea, summaryArea]);
  if (!canEdit(view, info)) return null;
  return (
    <details ref={box}>
      <summary>تحرير النص</summary>
      <form aria-label="تحرير النص"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            const { draft: next } = await excellence.editDraft(draft.id, {
              text_ar: text,
              ...(summary.trim() ? { summary_ar: summary.trim() } : {}),
              revision: draft.revision,
            });
            onChanged(`حُفظ التحرير وأُعيد الفحص: ${labelOf(DRAFT_STATUS, next.status)}.`);
            return null;
          });
        }}>
        <p>من يحرر النص لا يعتمده. أبقِ وسم الدليل بعد كل رقم كما هو، فبدونه يُحجب النص.</p>
        {moved ? (
          <Status>
            {moved.at
              ? "نُقل الاقتراح إلى المحرر ولم يُحفظ. راجعه ثم احفظ."
              : "لم يُنقل الاقتراح: الجملة تغيّرت في المحرر أو تكررت. عدّلها بنفسك."}
          </Status>
        ) : null}
        <TextArea ref={textArea} label="النص" value={text} onChange={setText} maxLength={20000} rows={12} required />
        <TextArea ref={summaryArea} label="السطر الملخص" value={summary} onChange={setSummary} maxLength={600} rows={2} />
        <button type="submit" disabled={busy || !text.trim()}>
          حفظ وإعادة الفحص
        </button>
        {outcome}
      </form>
    </details>
  );
}

export function DraftItem({ id, info }: { id: string; info: SessionInfo }) {
  const loaded = useLoad(useCallback(() => excellence.draft(id), [id]));
  const [notice, setNotice] = useState<string | null>(null);
  const editor = useRef<Editor>(null);
  const { data, reload, refresh } = loaded;
  const working = data !== null && WORKING.includes(data.draft.status);

  useEffect(() => {
    // ``data`` جديدة مع كل قراءة، فيُعاد التوقيت حتى تنتهي الصياغة.
    if (!working) return;
    const timer = setTimeout(reload, REFRESH_MS);
    return () => clearTimeout(timer);
  }, [data, reload, working]);

  const waiting = data !== null && waitsForCritic(data);
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(refresh, REFRESH_MS);
    return () => clearInterval(timer);
  }, [refresh, waiting]);

  return (
    <>
      <h1>مسودة</h1>
      <Loadable of={loaded}>
        {(view) => {
          const { draft } = view;
          const titles: Titles = new Map(view.evidence.map((e) => [e.id, e.title_ar]));
          const onUse: OnUse = canEdit(view, info) ? (note) => editor.current?.use(note) : null;
          const props = {
            view,
            info,
            onChanged: (done: string) => {
              setNotice(done);
              reload();
            },
          };
          return (
            <>
              {notice ? <Status>{notice}</Status> : null}
              <dl className="facts">
                <div>
                  <dt>البند</dt>
                  <dd>
                    <Latin>{view.place.node_code}</Latin> · <bdi>{view.place.node_title_ar}</bdi>، في{" "}
                    <bdi>{view.place.framework_name_ar}</bdi>
                  </dd>
                </div>
                <div>
                  <dt>من كتبها</dt>
                  <dd>
                    <ul className="sources">
                      {view.authors.map((a) => (
                        <li key={a.user_id}>
                          <bdi>{a.name ?? "مستخدم غير معروف"}</bdi>:{" "}
                          {[a.requested && "طلبها", a.edited && "حررها"].filter(Boolean).join(" و")}
                        </li>
                      ))}
                    </ul>
                  </dd>
                </div>
                <div>
                  <dt>الحالة</dt>
                  <dd>{draft.status === "gate_failed" && !draft.text_ar ? "لم يُكتب نصها" : labelOf(DRAFT_STATUS, draft.status)}</dd>
                </div>
                <div>
                  <dt>طبيعة النص</dt>
                  <dd>صياغة بمساعدة نموذج لغوي، ولا تصير نهائية إلا باعتماد إنسان</dd>
                </div>
                <div>
                  <dt>النسخة</dt>
                  <dd>
                    <Latin>{draft.revision}</Latin>
                  </dd>
                </div>
                <div>
                  <dt>معرّف المسودة</dt>
                  <dd>
                    <Latin>{draft.id}</Latin>
                  </dd>
                </div>
              </dl>
              {view.pending ? (
                <ErrorAlert message={`${view.pending.message} المحاولة التالية: ${formatDateTime(view.pending.retry_at)}.`} />
              ) : working ? (
                <Status>الصياغة جارية. تتحدث الصفحة وحدها، ويمكنك العودة إليها برابطها.</Status>
              ) : null}
              <Problems view={view} />
              {view.critique ? <CritiqueState pass={view.critique} waiting={waiting} /> : null}
              {draft.summary_ar ? (
                <p>
                  <strong>الخلاصة:</strong> <bdi>{draft.summary_ar.replace(MARKS, "")}</bdi>
                </p>
              ) : null}
              <Notes notes={view.critique?.notes.filter((n) => n.field === "summary_ar") ?? []} onUse={onUse} />
              <Text view={view} titles={titles} onUse={onUse} />
              <Reasoning view={view} titles={titles} />
              {draft.review ? (
                <section aria-labelledby="last-title" className="panel">
                  <h2 id="last-title">آخر قرار بشري</h2>
                  <p>
                    {draft.review.decision === "approve" ? "اعتماد" : "طلب تعديل"} في{" "}
                    <bdi>{formatDateTime(draft.review.decided_at)}</bdi>
                  </p>
                  {draft.review.notes_ar ? (
                    <p>
                      الملاحظات: <bdi>{draft.review.notes_ar}</bdi>
                    </p>
                  ) : null}
                </section>
              ) : null}
              <Review key={`r${draft.revision}`} {...props} />
              <Edit key={`e${draft.revision}`} ref={editor} {...props} />
            </>
          );
        }}
      </Loadable>
    </>
  );
}
