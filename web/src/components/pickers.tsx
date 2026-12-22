/** اختيار الإطار والبند والوحدة، وروابط الأدلة. الإطار المختار في العنوان (``?framework=``) بين الشاشات. */
import { useId } from "react";
import type { ReactNode, Ref } from "react";
import { excellence } from "../api/excellence";
import type { Framework, ReadinessNode } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { withQuery } from "../nav";
import { can, canForTenant, ownUnits } from "../permissions";
import { useLoad } from "./async";
import { Latin, Link } from "./ui";

export function Select({
  label,
  value,
  onChange,
  options,
  empty,
  hint,
  required,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: [value: string, label: string][];
  /** نص الخيار الفارغ؛ بلا نص لا خيار فارغاً. */
  empty?: string;
  hint?: string;
  required?: boolean;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} required={required} onChange={(e) => onChange(e.target.value)}
        aria-describedby={hint ? `${id}-hint` : undefined}>
        {empty === undefined ? null : <option value="">{empty}</option>}
        {options.map(([key, name]) => (
          <option key={key} value={key}>
            {name}
          </option>
        ))}
      </select>
      {hint ? (
        <p id={`${id}-hint`} className="hint">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export function TextArea({
  label,
  value,
  onChange,
  maxLength,
  hint,
  required,
  rows = 3,
  ref,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  maxLength: number;
  hint?: string;
  required?: boolean;
  rows?: number;
  ref?: Ref<HTMLTextAreaElement>;
}) {
  const id = useId();
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea ref={ref} id={id} dir="auto" rows={rows} value={value} maxLength={maxLength} required={required}
        aria-describedby={hint ? `${id}-hint` : undefined} onChange={(e) => onChange(e.target.value)} />
      {hint ? (
        <p id={`${id}-hint`} className="hint">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

export const publishedVersion = (f: Framework) =>
  f.versions.filter((v) => v.status === "published").at(-1);

/** الأطر المنشورة. من نطاقه معيار أو إدارة يرد له الخادم أسماء المنشور وحده. */
export function useFrameworks(info: SessionInfo) {
  const allowed = can(info, "framework.published.read");
  const loaded = useLoad(excellence.frameworks, allowed);
  const list = (loaded.data ?? []).filter((f) => publishedVersion(f));
  return { ...loaded, list };
}

export function FrameworkSelect({
  of,
  value,
  onChange,
  empty = "اختر الإطار",
}: {
  of: ReturnType<typeof useFrameworks>;
  value: string;
  onChange: (id: string) => void;
  empty?: string;
}) {
  if (of.data && of.list.length === 0) return <p>لا إطار منشوراً في هذه الجهة بعد.</p>;
  return (
    <Select label="الإطار" value={value} onChange={onChange} empty={of.loading ? "جارٍ التحميل…" : empty}
      options={of.list.map((f) => [f.id, publishedVersion(f)?.name_ar ?? f.code])}
      {...(of.error ? { hint: "تعذر تحميل قائمة الأطر." } : {})} />
  );
}

export function NodeSelect({
  nodes,
  value,
  onChange,
}: {
  nodes: ReadinessNode[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <Select label="البند" value={value} onChange={onChange} empty="اختر البند" required
      options={nodes.map((n) => [n.node_id, `${n.code} · ${n.title_ar}`])} />
  );
}

/** وحدات الهيكل لمن يقرؤه، ولمن منحته إدارة وحدته وما تحتها. حتى تصل الأسماء، أو إن تعذرت، وحدات منحه. */
export function useUnits(info: SessionInfo): [string, string][] {
  const mine = ownUnits(info);
  const loaded = useLoad(excellence.units, canForTenant(info, "org.read") || mine.length > 0);
  if (loaded.data) return loaded.data.units.map((u) => [u.id, u.name_ar]);
  return mine.map((id) => [id, `إدارتي (${id.slice(0, 8)})`]);
}

/** معرّف طويل بأول ثماني خانات، معزولاً اتجاهياً. */
export function ShortId({ id }: { id: string }) {
  return <Latin>{id.slice(0, 8)}</Latin>;
}

export function EvidenceLink({ id, children }: { id: string; children?: ReactNode }) {
  return (
    <Link to={withQuery("/evidence", { item: id })}>
      {children ?? (
        <>
          دليل <ShortId id={id} />
        </>
      )}
    </Link>
  );
}

export function Pager({
  total,
  limit,
  offset,
  onMove,
}: {
  total: number;
  limit: number;
  offset: number;
  onMove: (offset: number) => void;
}) {
  if (total <= limit) return null;
  return (
    <nav aria-label="صفحات القائمة">
      <button type="button" disabled={offset === 0} onClick={() => onMove(Math.max(0, offset - limit))}>
        السابق
      </button>
      <button type="button" disabled={offset + limit >= total} onClick={() => onMove(offset + limit)}>
        التالي
      </button>
      <span>
        <Latin>
          {offset + 1}–{Math.min(offset + limit, total)}
        </Latin>{" "}
        من <Latin>{total}</Latin>
      </span>
    </nav>
  );
}
