/**
 * التصدير (T-113): المسودات المعتمدة (Word) وجدول الفجوات (Excel). الخادم يعيد فحص كل دليل ورقم
 * وقت التصدير، ويرفض الملف كله إن خالف بند ويسمّيه؛ والشاشة تعرض رفضه كما هو.
 */
import { useCallback, useState } from "react";
import { excellence } from "../api/excellence";
import type { DraftEntry } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { saveFile } from "../components/download";
import { FrameworkSelect, useFrameworks } from "../components/pickers";
import { Latin } from "../components/ui";
import { DOCUMENT_TYPES } from "../labels";
import { can } from "../permissions";
import { formatDateTime } from "../strings";

const saved = (name: string) => `نُزّل الملف ${name}.`;

export function GapsExport({ framework, info }: { framework: string; info: SessionInfo }) {
  const { busy, run, outcome } = useAction();
  if (!can(info, "export.create")) return null;
  return (
    <>
      <button type="button" disabled={busy}
        onClick={() =>
          void run(async () => saved(await saveFile(`/frameworks/${framework}/exports/gaps`, {}, "gaps.xlsx")))
        }>
        {busy ? "جارٍ تجهيز الملف…" : "تنزيل الفجوات والأدلة (Excel)"}
      </button>
      {outcome}
    </>
  );
}

/** أحدث معتمدة لكل بند: الملف لا يحمل مسودتين لبند واحد. القائمة من الأحدث. */
export function newestPerNode(items: DraftEntry[]): string[] {
  const seen = new Map<string, string>();
  for (const d of items) if (!d.invalidated && !seen.has(d.node_id)) seen.set(d.node_id, d.id);
  return [...seen.values()];
}

function Choose({ framework, items }: { framework: string; items: DraftEntry[] }) {
  const { busy, run, outcome } = useAction();
  const [chosen, setChosen] = useState(() => new Set(newestPerNode(items)));
  if (items.length === 0) return <p>لا مسودة معتمدة على هذا الإطار في نطاقك.</p>;
  const toggle = (id: string) =>
    setChosen((old) => {
      const next = new Set(old);
      if (!next.delete(id)) next.add(id);
      return next;
    });
  return (
    <>
      <fieldset>
        <legend>المسودات المعتمدة</legend>
        {items.map((d) => (
          <p key={d.id}>
            <label>
              <input type="checkbox" checked={chosen.has(d.id)} disabled={d.invalidated} onChange={() => toggle(d.id)} />{" "}
              <Latin>{d.node_code}</Latin> · <bdi>{d.node_title_ar}</bdi>،{" "}
              {DOCUMENT_TYPES[d.document_type]?.label ?? d.document_type}
              {d.reviewed_at ? <>، اعتُمدت في <bdi>{formatDateTime(d.reviewed_at)}</bdi></> : null}
              {d.invalidated ? "، أبطلها تغيير السوق" : null}
            </label>
          </p>
        ))}
      </fieldset>
      <button type="button" disabled={busy || chosen.size === 0}
        onClick={() =>
          void run(async () =>
            saved(await saveFile(`/frameworks/${framework}/exports/drafts`, { draft_ids: [...chosen] }, "drafts.docx")),
          )
        }>
        {busy ? "جارٍ تجهيز الملف…" : "تنزيل المختار (Word)"}
      </button>
      {outcome}
    </>
  );
}

export function DraftsExport({ info }: { info: SessionInfo }) {
  const frameworks = useFrameworks(info);
  const [framework, setFramework] = useState("");
  const approved = useLoad(useCallback(() => excellence.approvedDrafts(framework), [framework]), framework !== "");
  if (!can(info, "export.create")) return null;
  return (
    <section aria-labelledby="export-title" className="panel">
      <h2 id="export-title">تصدير المسودات المعتمدة</h2>
      <p className="hint">مسودة واحدة لكل بند. يُفحص كل دليل ورقم وقت التصدير، فإن خالف بند رُفض الملف وسُمّي البند.</p>
      <FrameworkSelect of={frameworks} value={framework} onChange={setFramework} />
      {framework ? (
        <Loadable of={approved}>{(items) => <Choose key={framework} framework={framework} items={items} />}</Loadable>
      ) : null}
    </section>
  );
}
