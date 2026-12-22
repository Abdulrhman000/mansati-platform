/**
 * دليل واحد: بياناته، وهل يُحتسب ولماذا، وما ينتظره من إنسان. البت بفصل المهام: من رفع الدليل لا يبت
 * فيه ولا يؤكد مراجعته. الدليل المعتمد لا يُسحب؛ من يراه غير صالح يرفع له مالك المعيار بديلاً (Q-304).
 */
import { useCallback, useState } from "react";
import type { ReactNode } from "react";
import { excellence } from "../api/excellence";
import type { EvidenceDetail, EvidenceEntry, KpiSeries, ReviewFlag } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { EvidenceLink, TextArea, useFrameworks } from "../components/pickers";
import { Latin, Link, Status } from "../components/ui";
import { EVIDENCE_KIND, EVIDENCE_STATUS, KPI_UNITS, NODE_FIELDS, REVIEW_REASONS, countingState, labelOf } from "../labels";
import { can, canForTenant } from "../permissions";
import { EvidenceForm } from "./EvidenceForm";
import { KpiMethodology, KpiValues } from "./Kpi";

/** قيمة حقل بند كما تُقرأ: نص، أو قائمة متطلبات بأوصافها، أو فترات. */
function fieldText(value: unknown): ReactNode {
  if (value === null || value === undefined || value === "") return "غير محدد";
  if (Array.isArray(value))
    return value.length === 0 ? (
      "لا شيء"
    ) : (
      <ul>
        {value.map((v, n) => (
          <li key={n}>
            <bdi>{typeof v === "object" && v !== null && "description_ar" in v ? String(v.description_ar) : String(v)}</bdi>
          </li>
        ))}
      </ul>
    );
  if (typeof value === "object") return <Latin>{JSON.stringify(value)}</Latin>;
  return <bdi>{String(value)}</bdi>;
}

/** النص قبل التغيير وبعده، ليحكم المراجع على البند الجديد لا على ذاكرته. */
function Changes({ info, entry, flag }: { info: SessionInfo; entry: EvidenceEntry; flag: ReviewFlag }) {
  const frameworks = useFrameworks(info);
  const code = entry.criterion_key.split(":")[0];
  // نصوص النسخ وفروقها بنطاق الجهة؛ من نطاقه معيار يقرأ أسماء الأطر وحدها.
  const framework = canForTenant(info, "framework.read") ? frameworks.list.find((f) => f.code === code)?.id : undefined;
  const { from_version_no: from, to_version_no: to } = flag;
  const node = entry.evidence.subcriterion_id;
  const compared = useLoad(
    useCallback(async () => {
      if (!framework || from === undefined || to === undefined) return null;
      const [version, diff] = await Promise.all([
        excellence.version(framework, to),
        excellence.diff(framework, from, to),
      ]);
      const place = version.nodes.find((n) => n.id === node);
      return { code: place?.code, change: diff.changed.find((c) => c.code === place?.code) };
    }, [framework, from, to, node]),
    framework !== undefined,
  );
  const fields = flag.changed_fields ?? [];
  if (!compared.data?.change)
    return (
      <p>
        الحقول التي تغيّرت: {fields.map((f) => labelOf(NODE_FIELDS, f)).join("، ") || "غير مسجلة"}.{" "}
        {compared.loading || frameworks.loading ? "جارٍ تحميل النصين…" : "تعذر عرض النصين هنا؛ راجع البند في نسخة الإطار الجديدة قبل التأكيد."}
      </p>
    );
  const { change } = compared.data;
  return (
    <div className="scroll">
      <table>
        <caption>
          ما تغيّر في البند <Latin>{change.code}</Latin> بين النسختين <Latin>{from}</Latin> و <Latin>{to}</Latin>
        </caption>
        <thead>
          <tr>
            <th scope="col">الحقل</th>
            <th scope="col">قبل</th>
            <th scope="col">بعد</th>
          </tr>
        </thead>
        <tbody>
          {change.fields.map((f) => (
            <tr key={f}>
              <th scope="row">{labelOf(NODE_FIELDS, f)}</th>
              <td>{fieldText(change.from[f])}</td>
              <td>{fieldText(change.to[f])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Review({ info, entry, onChanged }: { info: SessionInfo; entry: EvidenceDetail; onChanged: (done: string) => void }) {
  const { busy, run, outcome } = useAction();
  const [read, setRead] = useState(false);
  const { evidence } = entry;
  const mine = evidence.submitted_by === info.user_id;
  const confirmable = entry.review.some((r) => r.reason !== "source_replaced");
  const reviewer = can(info, "evidence.approve", entry.criterion_key);
  return (
    <section aria-labelledby="review-title" className="panel">
      <h2 id="review-title">ينتظر مراجعة إنسان</h2>
      {entry.review.map((flag, n) => (
        <div key={n}>
          <p>{labelOf(REVIEW_REASONS, flag.reason)}.</p>
          {flag.reason === "changed" ? <Changes info={info} entry={entry} flag={flag} /> : null}
        </div>
      ))}
      {entry.suspended ? <p>الدليل ما زال معتمداً، لكنه لا يُحتسب حتى تُؤكد صلاحيته للنص الجديد.</p> : null}
      {evidence.status !== "approved" || !confirmable ? null : !reviewer ? (
        <p>يؤكده مراجع في نطاق هذا المعيار، غير من رفع الدليل.</p>
      ) : mine ? (
        <p>رفعت هذا الدليل، فيؤكده مراجع غيرك.</p>
      ) : (
        <>
          <p>
            <label>
              <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} />{" "}
              {entry.review.some((r) => r.reason === "changed")
                ? "قرأت ما تغيّر، والدليل ما زال يثبت البند."
                : "راجعت الدليل، وما زال صالحاً في السجل."}
            </label>
          </p>
          <button type="button" disabled={busy || !read}
            onClick={() =>
              void run(async () => {
                await excellence.confirmReview(evidence.id);
                onChanged("أُكدت المراجعة.");
                return null;
              })
            }>
            تأكيد المراجعة
          </button>
          <p className="hint">
            إن لم يعد الدليل صالحاً فلا تؤكده: يبقى خارج الاحتساب، ويرفع مالك المعيار بديلاً له.
          </p>
        </>
      )}
      {outcome}
    </section>
  );
}

function Decision({ info, entry, onChanged }: { info: SessionInfo; entry: EvidenceDetail; onChanged: (done: string) => void }) {
  const { busy, run, outcome } = useAction();
  const [reason, setReason] = useState("");
  const { evidence, criterion_key: key } = entry;
  const act = (action: () => Promise<unknown>, done: string) =>
    void run(async () => {
      await action();
      onChanged(done);
      return null;
    });
  let body: ReactNode;
  if (evidence.status === "draft") {
    const sender = entry.linked_from_id ? "evidence.link" : evidence.replaces_id ? "evidence.replace" : "evidence.submit";
    // الإرسال يقفل القيم، فسلسلة بلا قيمة تُرسل لا سبيل إلى إكمالها.
    body = !can(info, sender, key) ? (
      <p>الدليل مسودة لم يرسلها صاحبها بعد.</p>
    ) : entry.kpi_series?.values.length === 0 ? (
      <p>أضف قيمة واحدة على الأقل، ثم أرسل السلسلة إلى المراجعة. القيم تُقفل بالإرسال.</p>
    ) : (
      <button type="button" disabled={busy}
        onClick={() => act(() => excellence.submit(evidence.id), "أُرسل الدليل إلى المراجعة.")}>
        إرسال إلى المراجعة
      </button>
    );
  } else if (!can(info, "evidence.approve", key)) body = <p>يبت فيه مراجع في نطاق هذا المعيار.</p>;
  else if (evidence.submitted_by === info.user_id) body = <p>رفعت هذا الدليل، فيبت فيه مراجع غيرك.</p>;
  else
    body = (
      <>
        <button type="button" disabled={busy}
          onClick={() => {
            if (window.confirm(`اعتماد «${evidence.title_ar}»؟`))
              act(() => excellence.approve(evidence.id), "اعتُمد الدليل.");
          }}>
          اعتماد
        </button>
        <form aria-label="رفض الدليل"
          onSubmit={(e) => {
            e.preventDefault();
            act(() => excellence.reject(evidence.id, reason.trim()), "رُفض الدليل.");
          }}>
          <TextArea label="سبب الرفض" value={reason} onChange={setReason} maxLength={1000} required
            hint="يراه من رفع الدليل." />
          <button type="submit" disabled={busy || !reason.trim()}>
            رفض
          </button>
        </form>
      </>
    );
  return (
    <section aria-labelledby="decision-title" className="panel">
      <h2 id="decision-title">الإجراء المطلوب</h2>
      {evidence.status === "draft" || evidence.status === "submitted" ? body : <p>لا إجراء معلقاً.</p>}
      {outcome}
    </section>
  );
}

function Series({ series }: { series: KpiSeries }) {
  const unit = labelOf(KPI_UNITS, series.unit);
  return (
    <section aria-labelledby="series-title">
      <h2 id="series-title">قيم المؤشر</h2>
      <p>
        <bdi>{series.name_ar}</bdi> · وحدة القياس: {unit}
        {series.target ? (
          <>
            {" "}
            · المستهدف: <Latin>{series.target}</Latin>
          </>
        ) : null}
        {series.baseline ? (
          <>
            {" "}
            · خط الأساس: <Latin>{series.baseline.value}</Latin> (<Latin>{series.baseline.period}</Latin>)
          </>
        ) : null}
      </p>
      <p>
        {series.methodology ? (
          <>
            طريقة الحساب: <bdi>{series.methodology.formula_ar}</bdi>. المصدر:{" "}
            <bdi>{series.methodology.source_ar}</bdi>.
          </>
        ) : (
          "طريقة الحساب ومصدر البيانات غير موثقين."
        )}
      </p>
      <table>
        <caption>القيم بفتراتها</caption>
        <thead>
          <tr>
            <th scope="col">الفترة</th>
            <th scope="col">القيمة</th>
            <th scope="col">مصدرها</th>
          </tr>
        </thead>
        <tbody>
          {series.values.map((v) => (
            <tr key={v.period}>
              <th scope="row">
                <Latin>{v.period}</Latin>
              </th>
              <td>
                <Latin>{v.value}</Latin>
              </td>
              <td>
                <EvidenceLink id={v.source_evidence_item_id} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Facts({ entry }: { entry: EvidenceDetail }) {
  const { evidence } = entry;
  const rows: [string, ReactNode][] = [
    ["الحالة", labelOf(EVIDENCE_STATUS, evidence.status)],
    ["الاحتساب", countingState(entry)],
    ["المعيار", <Latin key="k">{entry.criterion_key}</Latin>],
    ["النوع", labelOf(EVIDENCE_KIND, evidence.kind)],
    ["تاريخ الدليل", evidence.evidence_date ? <Latin key="d">{evidence.evidence_date}</Latin> : "غير محدد"],
  ];
  if (evidence.description_ar) rows.push(["الوصف", <bdi key="t">{evidence.description_ar}</bdi>]);
  if (evidence.file)
    rows.push(
      ["اسم الملف", <bdi key="f">{evidence.file.original_name}</bdi>],
      ["بصمة الملف", <Latin key="h">{evidence.file.sha256}</Latin>],
    );
  if (evidence.rejection_reason_ar) rows.push(["سبب الرفض", <bdi key="r">{evidence.rejection_reason_ar}</bdi>]);
  if (entry.locked) rows.push(["القفل", "فترته مقفلة؛ لا يتغير إلا ببديل مُدقَّق"]);
  if (evidence.replaces_id) rows.push(["بديل عن", <EvidenceLink key="o" id={evidence.replaces_id} />]);
  if (evidence.superseded_by) rows.push(["حل محله", <EvidenceLink key="s" id={evidence.superseded_by} />]);
  if (evidence.parent_evidence_id) rows.push(["مرفق في", <EvidenceLink key="p" id={evidence.parent_evidence_id} />]);
  return (
    <dl className="facts">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function EvidenceItem({ id, info }: { id: string; info: SessionInfo }) {
  const loaded = useLoad(useCallback(() => excellence.evidence(id), [id]));
  const [notice, setNotice] = useState<string | null>(null);
  const changed = (done: string) => {
    setNotice(done);
    loaded.reload();
  };
  return (
    <Loadable of={loaded}>
      {(entry) => {
        const { evidence } = entry;
        const replaceable =
          evidence.status === "approved" && !evidence.superseded_by && !evidence.parent_evidence_id && evidence.kind === "file";
        // الخادم يقبل المنهجية في كل حالة حية لم تُقفل فترتها، والقيم في المسودة وحدها.
        const editable =
          can(info, "evidence.submit", entry.criterion_key) && evidence.status !== "rejected" &&
          !evidence.superseded_by && !entry.locked;
        return (
          <>
            <h1>
              <bdi>{evidence.title_ar}</bdi>
            </h1>
            {notice ? <Status>{notice}</Status> : null}
            <Facts entry={entry} />
            {entry.disputed ? (
              <p>
                رقم هذا الدليل محل تعارض، فلا يُستخدم قبل الحسم.{" "}
                <Link to="/evidence?view=conflicts">افتح التعارضات</Link>
              </p>
            ) : null}
            {entry.review.length ? <Review info={info} entry={entry} onChanged={changed} /> : null}
            <Decision info={info} entry={entry} onChanged={changed} />
            {entry.kpi_series ? <Series series={entry.kpi_series} /> : null}
            {entry.kpi_series && editable && evidence.status === "draft" ? (
              <KpiValues series={entry.kpi_series} onChanged={changed} />
            ) : null}
            {entry.kpi_series && editable ? (
              <KpiMethodology info={info} series={entry.kpi_series} onChanged={changed} />
            ) : null}
            {entry.sub_evidence.length ? (
              <section aria-labelledby="sub-title">
                <h2 id="sub-title">المرفقات</h2>
                <ul>
                  {entry.sub_evidence.map((s) => (
                    <li key={s.evidence.id}>
                      <EvidenceLink id={s.evidence.id}>
                        <bdi>{s.evidence.title_ar}</bdi>
                      </EvidenceLink>{" "}
                      ({labelOf(EVIDENCE_STATUS, s.evidence.status)})
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}
            {replaceable && can(info, "evidence.replace", entry.criterion_key) ? (
              <EvidenceForm info={info} replaces={evidence} onDone={loaded.reload} />
            ) : null}
          </>
        );
      }}
    </Loadable>
  );
}
