/**
 * الأطر (C3، T-117): النسخ ونص بنودها والفرق بينها، والتحرير والنشر لمن يملكهما. من نطاقه معيار يقرأ
 * معياره من المنشور وحده؛ الخادم لا يذكر له مسودة، والشاشة لا تطلبها.
 */
import { useCallback, useState } from "react";
import { excellence } from "../api/excellence";
import type { Framework, FrameworkVersion } from "../api/excellence";
import { frameworks } from "../api/frameworks";
import type { VersionView } from "../api/frameworks";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { ChangeTable } from "../components/changes";
import { NodeTree } from "../components/nodes";
import { Select } from "../components/pickers";
import { Latin, Link } from "../components/ui";
import { FRAMEWORK_TYPES, NODE_FIELDS, VERSION_ORIGIN, VERSION_STATUS, labelOf } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { ACTION_ROLES, canForTenant } from "../permissions";
import { formatDateTime } from "../strings";
import { ImportFramework, NodeActions, NodeForm, Publish } from "./FrameworkEdit";
import { Preparation } from "./Preparation";

const ISO = "iso_standard";

function Versions({ of, shown }: { of: Framework; shown: number }) {
  return (
    <div className="scroll">
      <table>
        <caption>نسخ الإطار</caption>
        <thead>
          <tr>{["النسخة", "الحالة", "المصدر", "تاريخ النشر"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {of.versions.map((v) => (
            <tr key={v.version_no}>
              <th scope="row">
                <Link to={withQuery("/frameworks", { framework: of.id, version: String(v.version_no) })} current={v.version_no === shown}>
                  النسخة {v.version_no}
                </Link>
              </th>
              <td>{labelOf(VERSION_STATUS, v.status)}</td>
              <td>{v.origin ? labelOf(VERSION_ORIGIN, v.origin) : "—"}</td>
              <td>{v.published_at ? <bdi>{formatDateTime(v.published_at)}</bdi> : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function References({ of }: { of: VersionView["references"] }) {
  if (of.length === 0) return null;
  return (
    <>
      <h3>مراجع النسخة</h3>
      <ul>
        {of.map((r) => (
          <li key={`${r.reference_id}:${r.edition}`}>
            <bdi>{r.title_ar ?? r.reference_id}</bdi>
            {r.edition ? <>، طبعة <bdi>{r.edition}</bdi></> : null}
            {[r.applicability_ar, ...r.warnings.map((w) => w.message_ar)].filter(Boolean).map((text) => (
              <p key={text} className="hint">{text}</p>
            ))}
          </li>
        ))}
      </ul>
    </>
  );
}

function Compare({ of }: { of: Framework }) {
  const numbers = of.versions.map((v) => v.version_no);
  const [from, setFrom] = useState(numbers.at(-2) ?? 0);
  const [to, setTo] = useState(numbers.at(-1) ?? 0);
  const found = useLoad(useCallback(() => frameworks.diff(of.id, from, to), [of.id, from, to]), from !== to);
  const options = numbers.map((n): [string, string] => [String(n), `النسخة ${n}`]);
  return (
    <details>
      <summary>الفرق بين نسختين</summary>
      <div className="filters">
        <Select label="من" value={String(from)} onChange={(v) => setFrom(Number(v))} options={options} />
        <Select label="إلى" value={String(to)} onChange={(v) => setTo(Number(v))} options={options} />
      </div>
      {from === to ? <p>اختر نسختين مختلفتين.</p> : null}
      <Loadable of={found}>
        {({ added, removed, changed, rubric_changed, renamed }) => (
          <>
            {added.length + removed.length + changed.length + Object.keys(renamed).length === 0 && !rubric_changed ? <p>لا فرق بين النسختين.</p> : null}
            {([["بنود أُضيفت", added], ["بنود حُذفت", removed]] as const).map(([title, rows]) =>
              rows.length ? (
                <section key={title} aria-label={title}>
                  <h3>{title}</h3>
                  <ul>{rows.map((n) => <li key={n.code}><Latin>{n.code}</Latin> <bdi>{n.title_ar}</bdi></li>)}</ul>
                </section>
              ) : null,
            )}
            {Object.entries(renamed).map(([field, { from: a, to: b }]) => (
              <p key={field}>اسم الإطار{field === "name_en" ? " بالإنجليزية" : ""}: من «<bdi>{a ?? "بلا اسم"}</bdi>» إلى «<bdi>{b ?? "بلا اسم"}</bdi>»</p>
            ))}
            {rubric_changed ? <p>تغيّرت {NODE_FIELDS.rubric} العامة.</p> : null}
            {changed.map((c) => (
              <ChangeTable key={c.code} change={c} caption={<>ما تغيّر في البند <Latin>{c.code}</Latin></>} />
            ))}
          </>
        )}
      </Loadable>
    </details>
  );
}

function NewVersion({ of, onDone }: { of: Framework; onDone: () => void }) {
  const { busy, run, outcome } = useAction();
  return (
    <>
      <p>المنشور مقفل. لتعديله افتح نسخة جديدة منه، وينشرها مستخدم غيرك.</p>
      <button type="button" disabled={busy}
        onClick={() => void run(async () => { await frameworks.newVersion(of.id); onDone(); return null; })}>
        فتح نسخة جديدة
      </button>
      {outcome}
    </>
  );
}

function Whole({ of, no, manage, onListed, onEdited }: { of: Framework; no: number; manage: boolean; onListed: () => void; onEdited: () => void }) {
  const [adding, setAdding] = useState(false);
  const view = useLoad(useCallback(() => frameworks.version(of.id, no), [of.id, no]));
  const edited = () => { view.reload(); onEdited(); };
  return (
    <section aria-labelledby="version-title">
      <h2 id="version-title">النسخة {no}</h2>
      <Loadable of={view}>
        {(data) => (
          <>
            <p>
              <bdi>{data.version.name_ar}</bdi>، <Latin>{of.code}</Latin>، {labelOf(FRAMEWORK_TYPES, data.framework.framework_type)}،{" "}
              {labelOf(VERSION_STATUS, data.version.status)}
            </p>
            {data.framework.framework_type === ISO ? <p className="hint">بنود المواصفة بأرقامها وعناوينها، والإرشاد معها بصياغة المنصة. نص المواصفة في نسختك المرخصة منها.</p> : null}
            {data.version.status === "draft" ? (
              <Publish view={data} manage={manage} onPublished={() => { view.reload(); onListed(); }} />
            ) : null}
            <Preparation view={data} />
            <h3>البنود</h3>
            <NodeTree nodes={data.nodes} iso={data.framework.framework_type === ISO}
              extra={manage && data.version.status === "draft" ? (node) => <NodeActions view={data} node={node} onChanged={edited} /> : undefined} />
            {manage && data.version.status === "draft" ? (
              adding ? <NodeForm view={data} node={null} onDone={() => { setAdding(false); edited(); }} /> : (
                <button type="button" onClick={() => setAdding(true)}>إضافة بند في الأعلى</button>
              )
            ) : null}
            <References of={data.references} />
          </>
        )}
      </Loadable>
    </section>
  );
}

function Criterion({ of, no, code }: { of: Framework; no: number; code: string }) {
  const view = useLoad(useCallback(() => frameworks.criterion(of.id, no, code), [of.id, no, code]));
  return (
    <section aria-label={`المعيار ${code}`}>
      <Loadable of={view}>
        {({ nodes }) => <NodeTree nodes={nodes} iso={of.framework_type === ISO} />}
      </Loadable>
    </section>
  );
}

/** من منحته معيار: معاييره في هذا الإطار، من النسخة المنشورة المختارة. */
function Mine({ info, of, no }: { info: SessionInfo; of: Framework; no: number }) {
  const codes = [...new Set(info.roles
    .filter((g) => g.scope_kind === "criterion" && ACTION_ROLES["framework.read"].includes(g.role) && g.scope_id.startsWith(`${of.code}:`))
    .map((g) => g.scope_id.slice(of.code.length + 1)))];
  return (
    <>
      <h2>معاييرك في النسخة {no}</h2>
      {codes.length === 0 ? <p>لا معيار لك في هذا الإطار، ونص البنود لمن منحته على المعيار أو على الجهة.</p> : null}
      {codes.map((code) => <Criterion key={code} of={of} no={no} code={code} />)}
    </>
  );
}

export function Frameworks({ info }: { info: SessionInfo }) {
  const query = useQuery();
  const [imports, setImports] = useState(0); // الاستيراد يستبدل المسودة المعروضة برقمها نفسه
  const whole = canForTenant(info, "framework.read");
  const [edits, setEdits] = useState(0); // الفرق المعروض قُرئ قبل التحرير
  const manage = canForTenant(info, "framework.manage");
  const loaded = useLoad(excellence.frameworks);
  const open = (id: string) => navigate(withQuery("/frameworks", { framework: id }), { replace: true });
  const latest = (f: Framework) => f.versions.at(-1) as FrameworkVersion;
  return (
    <>
      <h1>الأطر</h1>
      {manage ? <ImportFramework onDone={(id) => { setImports((n) => n + 1); loaded.reload(); open(id); }} /> : null}
      <Loadable of={loaded}>
        {(list) => {
          const chosen = list.find((f) => f.id === query.get("framework"));
          const version = chosen?.versions.find((v) => String(v.version_no) === query.get("version")) ?? (chosen && latest(chosen));
          return (
            <>
              {list.length === 0 ? <p>{whole ? "لا أطر في هذه الجهة بعد." : "لا إطار منشوراً في هذه الجهة بعد."}</p> : (
                <Select label="الإطار" value={chosen?.id ?? ""} empty="اختر الإطار"
                  onChange={open}
                  options={list.map((f) => [f.id, `${latest(f).name_ar} (${f.code})`])} />
              )}
              {chosen && version ? (
                <>
                  <Versions of={chosen} shown={version.version_no} />
                  {whole && chosen.versions.length > 1 ? <Compare key={`${chosen.id}:${chosen.versions.length}:${imports}:${edits}`} of={chosen} /> : null}
                  {manage && latest(chosen).status === "published" ? <NewVersion key={chosen.id} of={chosen} onDone={() => { loaded.reload(); open(chosen.id); }} /> : null}
                  {whole ? <Whole key={`${chosen.id}:${version.version_no}:${imports}`} of={chosen} no={version.version_no} manage={manage} onListed={loaded.reload} onEdited={() => setEdits((n) => n + 1)} /> : <Mine info={info} of={chosen} no={version.version_no} />}
                </>
              ) : null}
            </>
          );
        }}
      </Loadable>
    </>
  );
}
