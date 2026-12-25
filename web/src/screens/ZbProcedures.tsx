/**
 * إجراءات الجهة وخط أساسها (C25، DS-04.R002): قراءة ما سيُجمَّد كاملاً ثم تجميده بيد مراجع لم يحرره، وبدء
 * مسودة وكيل من خطوة اعتُمد تحويلها. الأرقام بوسمها ومصدرها كما أعادها الخادم.
 */
import { useCallback, useState } from "react";
import { ApiError } from "../api/client";
import type { SessionInfo } from "../api/identity";
import { studio } from "../api/studio";
import { zb } from "../api/zb";
import type { ProcedureDoc, ProcedureStep, TaggedFigure, Triage } from "../api/zb";
import { Loadable, useLoad } from "../components/async";
import { Pager, Select } from "../components/pickers";
import { Refusal, useRefusable } from "../components/refusal";
import { Latin, Link, Status } from "../components/ui";
import { DECISION_STATUS, ESTIMATE_INPUTS, ZB_PATHS, labelOf } from "../labels";
import { navigate, withQuery } from "../nav";
import { canForTenant } from "../permissions";
import { formatDateTime } from "../strings";

function Tagged({ of }: { of: TaggedFigure }) {
  if (of.value === null) return <span className="tag medium">{of.label_ar}</span>;
  const inputs = Object.entries(of.inputs ?? {}).filter(([k]) => k in ESTIMATE_INPUTS);
  return (
    <>
      <Latin>{of.value}</Latin> {of.unit_ar} <span className={of.basis === "measured" ? "tag" : "tag medium"}>{of.label_ar}</span>
      <br />
      المصدر: <bdi>{of.source_ar}</bdi>
      {of.method_ar ? <>. الطريقة: {of.method_ar}</> : null}
      {inputs.map(([k, v]) => (
        <span key={k}>، {ESTIMATE_INPUTS[k]} <Latin>{String(v)}</Latin></span>
      ))}
    </>
  );
}

/** قائمة لم تُحصر ليست قائمة فارغة. */
function Items({ of }: { of: string[] | null }) {
  if (of === null) return <span className="tag medium">لم تُحصر</span>;
  if (of.length === 0) return <>لا شيء</>;
  return <bdi>{of.join("، ")}</bdi>;
}

const documents = (s: ProcedureStep) => s.documents?.map((d) => (d.holder_ar ? `${d.name_ar} (لدى ${d.holder_ar})` : d.name_ar)) ?? null;
const fields = (s: ProcedureStep) => s.data_fields?.map((d) => (d.source_ar ? `${d.name_ar} (من ${d.source_ar})` : d.name_ar)) ?? null;
const approvals = (s: ProcedureStep) =>
  s.approvals?.map((a) => `${a.approver_ar} (${a.decides === null ? "أثرها غير محدد" : a.decides ? "تتخذ قراراً" : "لا تتخذ قراراً"})`) ?? null;

function Steps({ doc }: { doc: ProcedureDoc }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {["الخطوة", "المنفذ والنوع", "زمن المعالجة", "زمن الانتظار", "التكرار", "المستندات", "الموافقات", "البيانات"].map((h) => (
              <th key={h} scope="col">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {doc.steps.map((s) => (
            <tr key={s.step_no}>
              <th scope="row"><Latin>{s.step_no}</Latin>. <bdi>{s.title_ar ?? "بلا اسم"}</bdi></th>
              <td>{s.performer_ar ?? "غير محدد"}، {s.step_type_ar ?? "نوعها غير محدد"}</td>
              <td><Tagged of={s.processing_minutes} /></td>
              <td><Tagged of={s.waiting_minutes} /></td>
              <td><Tagged of={s.repetitions} /></td>
              <td><Items of={documents(s)} /></td>
              <td><Items of={approvals(s)} /></td>
              <td><Items of={fields(s)} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Freeze({ doc, onDone }: { doc: ProcedureDoc; onDone: (said: string) => void }) {
  const [read, setRead] = useState(false);
  const { busy, refused, run } = useRefusable();
  if (doc.sop_changed)
    return <p>تغيّر دليل الإجراء بعد حفظ هذه المسودة، فلا تُجمَّد قبل أن يراجعها محررها ويعيد حفظها.</p>;
  return (
    <form
      aria-label="تجميد خط الأساس"
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          await zb.freeze(doc.id, { version: doc.version, content_sha256: doc.content_sha256 });
          onDone(`جُمّدت النسخة رقم ${doc.version}. القياس التالي يفتح نسخة جديدة.`);
        });
      }}
    >
      <p>
        التجميد نهائي لهذه النسخة: كل ما في الجدول أعلاه، بنواقصه وتقديراته، يصير مرجع الفرز وقياس الأثر ولا يُعدَّل بعده.
        ولا يجمّدها من شارك في تحريرها.
      </p>
      <label className="choice">
        <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} />
        قرأت النسخة رقم {doc.version} كاملة كما هي معروضة
      </label>
      <button type="submit" disabled={busy || !read}>جمّد النسخة رقم {doc.version}</button>
      <Refusal of={refused} />
    </form>
  );
}

/** مسودة وكيل من خطوة اعتُمد تحويلها: مواصفتها من المصادر المسجلة، والمجال يختاره إنسان. */
function StartAgent({ decision }: { decision: string }) {
  const reference = useLoad(studio.reference);
  const [domain, setDomain] = useState("");
  const { busy, refused, run } = useRefusable();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          const made = await studio.create({ source: "agent_spec", decision_id: decision, domain });
          navigate(withQuery("/studio", { build: made.id }));
        });
      }}
    >
      <Loadable of={reference}>
        {(r) => (
          <Select label="مجال الوكيل" value={domain} onChange={setDomain} empty="اختر المجال" required
            options={r.domains.map((d) => [d.id, d.has_team ? d.name_ar : `${d.name_ar} (لا مهارات معتمدة له بعد)`])} />
        )}
      </Loadable>
      <button type="submit" disabled={busy || !domain}>ابدأ مسودة وكيل لهذه الخطوة</button>
      <Refusal of={refused} />
    </form>
  );
}

const latestTriage = async (id: string): Promise<Triage | null> => {
  try {
    return await zb.triage(id);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
};

function Paths({ doc, version, info }: { doc: ProcedureDoc; version: number; info: SessionInfo }) {
  const { id } = doc;
  const triage = useLoad(useCallback(() => latestTriage(id), [id]));
  // الفرز يحمل رقم الخطوة وحده؛ واسمها من النسخة نفسها إن كانت المعروضة.
  const titleOf = (t: Triage, no: number) =>
    (t.baseline_version === doc.version && doc.steps.find((s) => s.step_no === no)?.title_ar) || "";
  return (
    <section aria-label="مسارات الخطوات">
      <h4>مسارات الخطوات</h4>
      {triage.data === null && !triage.loading && !triage.error ? <p>لم يُفرز هذا الإجراء بعد.</p> : null}
      <Loadable of={triage}>
        {(t) => t ? (
          <>
            {t.baseline_version !== version ? <p>هذا الفرز على خط أساس أقدم من آخر نسخة مجمّدة، فلا يبدأ منه وكيل.</p> : null}
            <ul>
              {t.steps.map((s) => (
                <li key={s.step_no}>
                  الخطوة <Latin>{s.step_no}</Latin> <bdi>{titleOf(t, s.step_no)}</bdi>:{" "}
                  {s.decision ? <>{labelOf(ZB_PATHS, s.decision.path)}، {labelOf(DECISION_STATUS, s.decision.status)}</> : "بلا مسار: مدخلات ناقصة أو لا ينطبق عليها مسار"}
                  {s.decision?.path === "agentic_handoff" && s.decision.status === "approved" && t.baseline_version === version
                    && canForTenant(info, "studio.design") ? <StartAgent decision={s.decision.id} /> : null}
                </li>
              ))}
            </ul>
            {t.steps.some((s) => s.decision?.status === "pending") ? (
              <p>المسارات المقترحة يبتّ فيها مراجع من <Link to="/approvals">صندوق الاعتماد</Link>.</p>
            ) : null}
          </>
        ) : null}
      </Loadable>
    </section>
  );
}

function ProcedurePanel({ id, info, onChanged }: { id: string; info: SessionInfo; onChanged: () => void }) {
  const loaded = useLoad(useCallback(() => zb.procedure(id), [id]));
  const [notice, setNotice] = useState<string | null>(null);
  return (
    <section className="note" aria-label="خط أساس الإجراء">
      <Loadable of={loaded}>
        {(doc) => {
          const frozen = doc.versions.filter((v) => v.status === "frozen").at(-1);
          return (
            <>
              <p>
                النسخة <Latin>{doc.version}</Latin>:{" "}
                {doc.frozen_at ? <>مجمّدة منذ <bdi>{formatDateTime(doc.frozen_at)}</bdi></> : "مسودة لم تُجمَّد"}. بصمتها{" "}
                <Latin>{doc.content_sha256.slice(0, 12)}</Latin>.
              </p>
              <p>الحجم السنوي: <Tagged of={doc.annual_volume} /></p>
              <Steps doc={doc} />
              {doc.status === "draft" ? (
                canForTenant(info, "zb.baseline.freeze") ? (
                  <Freeze key={doc.content_sha256} doc={doc}
                    onDone={(said) => {
                      setNotice(said);
                      loaded.reload();
                      onChanged();
                    }} />
                ) : <p>يجمّدها مراجع لم يحررها.</p>
              ) : null}
              {frozen ? <Paths doc={doc} version={frozen.version} info={info} /> : null}
            </>
          );
        }}
      </Loadable>
      {notice ? <Status>{notice}</Status> : null}
    </section>
  );
}

export function ZbProcedures({ info }: { info: SessionInfo }) {
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  const page = useLoad(useCallback(() => zb.procedures(offset), [offset]));
  return (
    <section aria-labelledby="procedures-title">
      <h2 id="procedures-title">الإجراءات وخط أساسها</h2>
      <Loadable of={page}>
        {({ items, total, limit }) => (
          <>
            {total === 0 ? <p>لا إجراء محصوراً في نطاقك بعد.</p> : null}
            <ul className="cards">
              {items.map((p) => {
                const last = p.versions.at(-1);
                return (
                  <li key={p.id} className="panel">
                    <h3><Latin>{p.code}</Latin> <bdi>{p.title_ar}</bdi></h3>
                    <p>
                      {last?.status === "draft" ? <>مسودة <Latin>{last.version}</Latin> لم تُجمَّد</> : <>آخر نسخة مجمّدة <Latin>{last?.version}</Latin></>}
                    </p>
                    <p className="actions">
                      <button type="button" aria-expanded={open === p.id} aria-label={`خط أساس ${p.title_ar ?? p.code}`}
                        onClick={() => setOpen(open === p.id ? null : p.id)}>
                        {open === p.id ? "أغلق" : "افتح خط الأساس"}
                      </button>
                    </p>
                    {open === p.id ? <ProcedurePanel id={p.id} info={info} onChanged={page.reload} /> : null}
                  </li>
                );
              })}
            </ul>
            <Pager total={total} limit={limit} offset={offset} onMove={setOffset} />
          </>
        )}
      </Loadable>
    </section>
  );
}
