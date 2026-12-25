/**
 * قواعد تصفير البيروقراطية (C25، T-203-cont): استيراد ملف الأداة، وحسابه كاملاً، ثم اعتماده من شخص آخر.
 * الفروق والأعداد وأسماء الحقول من الخادم؛ لا يُحسب هنا شيء.
 */
import { useState } from "react";
import type { SessionInfo } from "../api/identity";
import { zb } from "../api/zb";
import type { Review } from "../api/zb";
import { Loadable, useAction, useLoad } from "../components/async";
import { Field, Latin } from "../components/ui";
import { can, canForTenant } from "../permissions";
import { formatDateTime } from "../strings";
import { PlatformUpdate } from "./ZbPlatform";
import { ZbProcedures } from "./ZbProcedures";
import { ChangesTable, ToolAccountView } from "./ZbRules";

function ImportForm({ review, onDone }: { review: Review; onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const { busy, run, outcome } = useAction();
  const { latest } = review;
  const open = latest?.status === "draft" ? latest.version : null;
  return (
    <form className="panel" aria-label="استيراد ملف الأداة"
      onSubmit={(e) => {
        e.preventDefault();
        if (!file) return;
        if (open !== null && !window.confirm(`المسودة رقم ${open} لم تُعتمد بعد، وقيم الملف ستُكتب فوق قيمها. هل تتابع؟`)) return;
        void run(async () => {
          try {
            const made = await zb.importTool(file, latest?.content_sha256 ?? null);
            return `حُفظت المسودة رقم ${made.version}. لا تسري قبل أن يعتمدها مراجع لم يحررها.`;
          } finally {
            onDone();
          }
        });
      }}>
      <h2>استيراد ملف الأداة</h2>
      <p>يُقرأ الملف ولا تُنفَّذ معادلاته، ويُحفظ ما يُستورد منه مسودة. القواعد السارية لا تتغير بالاستيراد.</p>
      <Field label="ملف الأداة (Excel)" type="file" accept=".xlsx" required
        onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <button type="submit" disabled={busy || !file}>{busy ? "جارٍ الاستيراد…" : "استيراد"}</button>
      {outcome}
    </form>
  );
}

function Approval({ review, onDone }: { review: Review; onDone: () => void }) {
  const { latest } = review;
  const importNo = review.import?.import_no ?? null;
  const shown = `${latest?.content_sha256}:${importNo}`;
  // الإقرار لما هو معروض وحده: مسودة أخرى أو ملف آخر يلغيه.
  const [read, setRead] = useState<string | null>(null);
  const { busy, run, outcome } = useAction();
  if (latest === null) return null;
  const draft = latest.status === "draft";
  return (
    <section className="panel" aria-labelledby="approval-title">
      <h2 id="approval-title">الاعتماد</h2>
      {!draft ? <p>لا مسودة تنتظر الاعتماد.</p> : latest.edited_by_reader ? (
        <p>شاركت في تحرير هذه المسودة، فيعتمدها مراجع غيرك.</p>
      ) : (
        <form aria-label="اعتماد المسودة"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              try {
                await zb.approve({ version: latest.version, content_sha256: latest.content_sha256, import_no: importNo });
                return `اعتُمدت النسخة رقم ${latest.version}، وهي السارية الآن.`;
              } finally {
                onDone();
              }
            });
          }}>
          <p>
            <label>
              <input type="checkbox" checked={read === shown} onChange={(e) => setRead(e.target.checked ? shown : null)} />{" "}
              قرأت الحساب المعروض أعلاه كاملاً، وأعتمد هذه القواعد لجهتي
            </label>
          </p>
          <button type="submit" disabled={busy || read !== shown}>
            {busy ? "جارٍ الاعتماد…" : `اعتماد المسودة رقم ${latest.version}`}
          </button>
        </form>
      )}
      {outcome}
    </section>
  );
}

function Account({ review }: { review: Review }) {
  const { latest, in_force: ours } = review;
  if (latest === null)
    return <p>لا قواعد لجهتك بعد. يبدأ العمل باستيراد ملف الأداة، ثم اعتماد مسودته.</p>;
  const draft = latest.status === "draft";
  return (
    <>
      <p>
        {ours ? (
          <>النسخة السارية: <Latin>{ours.version}</Latin>{ours.approved_at ? `، اعتُمدت ${formatDateTime(ours.approved_at)}` : ""}.</>
        ) : "لا نسخة سارية بعد."}{" "}
        {draft ? <>المسودة رقم <Latin>{latest.version}</Latin> <span className="tag medium">تنتظر الاعتماد</span></> : null}
      </p>
      {draft ? (
        <ChangesTable rows={review.changes}
          title={ours ? `ما يتغير عن النسخة السارية (رقم ${ours.version})` : "ما يختلف عن قواعد المنصة (لا نسخة سارية بعد)"}
          before={ours ? "السارية" : "المنصة"} after="المسودة" none="لا قيمة تتغير." />
      ) : null}
      {draft && ours === null ? null : (
        <ChangesTable rows={review.from_platform} title={`ما يخالف قواعد المنصة (نسختها ${review.platform_version})`}
          before="المنصة" after={draft ? "المسودة" : "السارية"} none="القيم كلها كما في المنصة." />
      )}
      {review.import ? <ToolAccountView account={review.import} /> : <p>هذه النسخة لم تُستورد من ملف.</p>}
    </>
  );
}

export function ZeroBureaucracy({ info }: { info: SessionInfo }) {
  const reads = canForTenant(info, "zb.procedure.read");
  const manages = canForTenant(info, "zb.ruleset.manage");
  const review = useLoad(zb.review, reads);
  const notice = useLoad(zb.platform, manages);
  const again = () => {
    review.reload();
    if (manages) notice.reload();
  };
  return (
    <>
      <h1>تصفير البيروقراطية</h1>
      {can(info, "zb.procedure.read") ? <ZbProcedures info={info} /> : null}
      <h2>قواعد الفرز</h2>
      {!reads ? <p>تُقرأ القواعد بصلاحية على الجهة كلها، ومنحك على نطاق أضيق.</p> : (
        <>
          {manages ? <Loadable of={notice}>{(data) => <PlatformUpdate notice={data} onDone={again} />}</Loadable> : null}
          <Loadable of={review}>
            {(data) => (
              <>
                {manages ? <ImportForm review={data} onDone={again} /> : null}
                <Account review={data} />
                {canForTenant(info, "zb.ruleset.approve") ? <Approval review={data} onDone={again} /> : null}
              </>
            )}
          </Loadable>
        </>
      )}
    </>
  );
}
