/**
 * تحرير مسودة الإطار ونشرها (C3، T-117). من يحرر المسودة أو يقبل بنداً منها لا ينشرها (Q-260): الخادم
 * يحكم، والشاشة تقول ذلك قبل الفعل لا بعد رفضه. النشر يقفل النسخة، فلا زر له بلا إقرار بمراجعتها.
 */
import { useState } from "react";
import { frameworks } from "../api/frameworks";
import type { FrameworkNode, NodeBody, VersionView } from "../api/frameworks";
import { useAction } from "../components/async";
import { Select, TextArea } from "../components/pickers";
import { Field, Latin } from "../components/ui";
import { NODE_FIELDS, NODE_KINDS, OBLIGATIONS } from "../labels";

const SOURCE = ["weight_reference", "weight_edition", "weight_page"];
const text = (value: string | number | null | undefined) => String(value ?? "");

const valuesOf = (n: FrameworkNode | null, parent: string): Record<string, string> => ({
  title_ar: text(n?.title_ar), title_en: text(n?.title_en), kind: n?.kind ?? "subcriterion",
  parent_code: n ? text(n.parent_code) : parent, ordinal: text(n?.ordinal), clause_ref: text(n?.clause_ref),
  intent_ar: text(n?.intent_ar), obligation: text(n?.obligation), results_periods: text(n?.results_periods_required.join(", ")),
  weight: text(n?.weight), weight_reference: text(n?.weight_source?.reference_id),
  weight_edition: text(n?.weight_source?.edition), weight_page: text(n?.weight_source?.page),
});

/** ما تغيّر وحده. تغيير الوزن يرسل مصدره كما كُتب: صفحة الوزن القديم ليست مصدر الجديد. */
function changes(before: Record<string, string>, now: Record<string, string>): NodeBody {
  const keys = Object.keys(now).filter((k) => now[k] !== before[k] || (SOURCE.includes(k) && now.weight !== before.weight));
  return Object.fromEntries(keys.map((k) => {
    const value = now[k] ?? "";
    return [k, k === "results_periods" ? value.split(/[,،]/).map((p) => p.trim()).filter(Boolean) : value];
  }));
}

export function NodeForm({ view, node, parent = "", onDone }: {
  view: VersionView;
  /** ``null``: بند جديد تحت ``parent``. */
  node: FrameworkNode | null;
  parent?: string;
  onDone: () => void;
}) {
  const before = valuesOf(node, parent);
  const [now, setNow] = useState(before);
  const [code, setCode] = useState("");
  const { busy, run, outcome } = useAction();
  const iso = view.framework.framework_type === "iso_standard";
  const set = (key: string) => (value: string) =>
    setNow((v) => ({ ...v, [key]: value, ...(key === "weight" ? Object.fromEntries(SOURCE.map((s) => [s, ""])) : {}) }));
  const field = (key: string, more: object = {}) => (
    <Field key={key} label={NODE_FIELDS[key] ?? key} value={now[key] ?? ""} onChange={(e) => set(key)(e.target.value)} {...more} />
  );
  const body = changes(before, now);
  const title = node ? `تعديل البند ${node.code}` : parent ? `بند جديد تحت ${parent}` : "بند جديد";
  return (
    <form className="panel" aria-label={title}
      onSubmit={(e) => {
        e.preventDefault();
        void run(async () => {
          if (node) await frameworks.updateNode(node.id, body);
          else await frameworks.addNode(view.framework.id, { ...body, kind: now.kind ?? "", parent_code: now.parent_code ?? "", code });
          onDone();
          return null;
        });
      }}>
      <h4>{title}</h4>
      {node ? null : <Field label="الرمز" latin required maxLength={20} value={code} onChange={(e) => setCode(e.target.value)} />}
      {field("title_ar", { required: true })}
      <div className="filters">
        {field("title_en", { latin: true })}
        <Select label={NODE_FIELDS.kind ?? ""} value={now.kind ?? ""} onChange={set("kind")} options={Object.entries(NODE_KINDS)} />
        <Select label={NODE_FIELDS.parent_code ?? ""} value={now.parent_code ?? ""} onChange={set("parent_code")} empty="بلا بند أعلى"
          options={view.nodes.filter((n) => n.id !== node?.id).map((n) => [n.code, `${n.code} · ${n.title_ar}`])} />
        {field("ordinal", { inputMode: "numeric" })}
        {field("clause_ref", { latin: true })}
        <Select label={NODE_FIELDS.obligation ?? ""} value={now.obligation ?? ""} onChange={set("obligation")} empty="غير محدد" options={Object.entries(OBLIGATIONS)} />
        {field("results_periods", { latin: true, hint: "سنوات أو أرباع بينها فاصلة، مثل 2024, 2025-Q2" })}
      </div>
      <TextArea label={iso ? "إرشاد المنصة" : (NODE_FIELDS.intent_ar ?? "")} value={now.intent_ar ?? ""} onChange={set("intent_ar")} maxLength={2000}
        {...(iso ? { hint: "إرشاد بصياغتك. لا تنسخ نص المواصفة." } : {})} />
      {iso ? null : (
        <fieldset>
          <legend>الوزن ومصدره</legend>
          <div className="filters">
            {field("weight", { inputMode: "decimal", hint: "تغييره يمحو مصدره، فاكتب مصدر الوزن الجديد." })}
            {field("weight_reference", { latin: true })}
            {field("weight_edition")}
            {field("weight_page", { inputMode: "numeric" })}
          </div>
        </fieldset>
      )}
      <button type="submit" disabled={busy || (node !== null && Object.keys(body).length === 0)}>{busy ? "جارٍ الحفظ…" : "حفظ البند"}</button>{" "}
      <button type="button" className="link-button" onClick={onDone}>إغلاق</button>
      {outcome}
    </form>
  );
}

/** إجراءات بند في المسودة: تعديله، وفرع تحته، وقبول المقترح، وحذفه بتأكيد. */
export function NodeActions({ view, node, onChanged }: { view: VersionView; node: FrameworkNode; onChanged: () => void }) {
  const [open, setOpen] = useState<"edit" | "add" | "delete" | null>(null);
  const { busy, run, outcome } = useAction();
  const done = () => { setOpen(null); onChanged(); };
  const act = (action: () => Promise<unknown>) => void run(async () => { await action(); done(); return null; });
  const pending = node.review_status === "pending";
  return (
    <>
      <p className="actions">
        {pending ? <button type="button" disabled={busy} onClick={() => act(() => frameworks.reviewNode(node.id))}>قبول البند <Latin>{node.code}</Latin></button> : null}
        <button type="button" onClick={() => setOpen("edit")}>تعديل <Latin>{node.code}</Latin></button>
        <button type="button" onClick={() => setOpen("add")}>إضافة تحت <Latin>{node.code}</Latin></button>
        <button type="button" onClick={() => setOpen("delete")}>حذف <Latin>{node.code}</Latin></button>
      </p>
      {open === "edit" ? <NodeForm view={view} node={node} onDone={done} /> : null}
      {open === "add" ? <NodeForm view={view} node={null} parent={node.code} onDone={done} /> : null}
      {open === "delete" ? (
        <div className="note" role="group" aria-label={`حذف البند ${node.code}`}>
          <p>يُحذف البند من هذه المسودة وحدها، ولا يمس نسخة منشورة.</p>
          <button type="button" disabled={busy} onClick={() => act(() => frameworks.deleteNode(node.id))}>تأكيد الحذف</button>{" "}
          <button type="button" className="link-button" onClick={() => setOpen(null)}>تراجع</button>
        </div>
      ) : null}
      {outcome}
    </>
  );
}

const WHY_NOT: Record<string, string> = {
  editor: "عملت على هذه النسخة (فتحتها أو استوردتها أو عدّلتها أو قبلت بنداً منها)، فلا تنشرها. يراجعها وينشرها مستخدم آخر له صلاحية النشر.",
  no_grant: "نشر النسخة لمن له صلاحية النشر على الجهة.",
};

/** ما يمنع النشر، ومن ينشر. الزر لمن يسمح له الخادم وحده، ونسخته برقمها. */
export function Publish({ view, manage, onPublished }: { view: VersionView; manage: boolean; onPublished: () => void }) {
  const [read, setRead] = useState(false);
  const { busy, run, outcome } = useAction();
  const { publishing, publish_issues: issues } = view;
  const no = view.version.version_no;
  return (
    <section className="panel" aria-labelledby="publish-title">
      <h3 id="publish-title">نشر النسخة {no}</h3>
      {issues.length ? (
        <>
          <p>لا تُنشر النسخة حتى يُعالج:</p>
          <ul>{issues.map((i, n) => <li key={n}>{i.message}</li>)}</ul>
        </>
      ) : <p>لا مانع في محتوى النسخة.</p>}
      {publishing.reason ? <p>{WHY_NOT[publishing.reason]}</p> : null}
      {publishing.allowed ? (
        <>
          {manage ? <p className="hint">إن عدّلت بنداً أو قبلته هنا صرت من محرري النسخة، فلا تنشرها.</p> : null}
          <p>
            <label>
              <input type="checkbox" checked={read} onChange={(e) => setRead(e.target.checked)} /> راجعت بنود النسخة {no} كلها، وأعلم أن النشر
              يقفلها
            </label>
          </p>
          <button type="button" disabled={busy || !read || issues.length > 0}
            onClick={() => void run(async () => { await frameworks.publish(view.framework.id, no); onPublished(); return null; })}>
            {busy ? "جارٍ النشر…" : "نشر النسخة"}
          </button>
        </>
      ) : null}
      {outcome}
    </section>
  );
}

/** ملف القالب: ينشئ إطاراً، أو يستبدل مسودته، أو يفتح نسخة جديدة لإطار منشور. لا ينشر. */
export function ImportFramework({ onDone }: { onDone: (frameworkId: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const { busy, run, outcome } = useAction();
  return (
    <details>
      <summary>استيراد إطار من ملف Excel</summary>
      <form aria-label="استيراد إطار"
        onSubmit={(e) => {
          e.preventDefault();
          if (!file) return;
          void run(async () => {
            const done = await frameworks.importFile(file);
            onDone(done.framework_id);
            const skipped = done.ignored_sheets.length ? ` أوراق لم تُقرأ: ${done.ignored_sheets.join("، ")}.` : "";
            return `اكتمل الاستيراد في مسودة النسخة ${done.version.version_no}. عدد البنود: ${done.nodes}.${skipped}`;
          });
        }}>
        <p>إن كان للإطار مسودة قائمة استبدلها الملف كلها. ومنه وحده تُسجل متطلبات الأدلة والمسطرة.</p>
        <Field label="ملف الإطار" type="file" accept=".xlsx" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button type="submit" disabled={busy || !file}>{busy ? "جارٍ الاستيراد…" : "استيراد"}</button>
        {outcome}
      </form>
    </details>
  );
}
