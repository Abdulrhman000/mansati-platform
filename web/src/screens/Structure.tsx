/**
 * الهيكل المؤسسي (C2، T-117): استيراد ملفه لمدير النظام، وعرضه شجرة بوظائفها. من منحته إدارة يختار
 * وحدته. أسماء الأشخاص يحجبها الخادم عمن لا يملك قراءتها.
 */
import { useCallback, useState } from "react";
import { organization } from "../api/organization";
import type { Graph, ImportResult, Position, Sop, Unit } from "../api/organization";
import type { SessionInfo } from "../api/identity";
import { Loadable, useAction, useLoad } from "../components/async";
import { Select, useUnits } from "../components/pickers";
import { Field, Latin, Status } from "../components/ui";
import { ORG_ENTITIES, UNIT_LEVELS, labelOf } from "../labels";
import { can, canForTenant } from "../permissions";
import { Sops, UnitDetails } from "./StructureDetails";

function Counts({ result }: { result: ImportResult }) {
  const rows = Object.entries(ORG_ENTITIES).flatMap(([key, name]) => {
    const c = result[key as keyof typeof ORG_ENTITIES];
    return c && c.created + c.updated > 0 ? [{ name, ...c }] : [];
  });
  return (
    <>
      {rows.length === 0 ? <p>لا فرق بين الملف والهيكل المسجل.</p> : (
      <table>
        <caption>نتيجة آخر استيراد</caption>
        <thead>
          <tr>{["الكيان", "جديد", "معدّل"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name}>
              <th scope="row">{r.name}</th>
              <td><Latin>{r.created}</Latin></td>
              <td><Latin>{r.updated}</Latin></td>
            </tr>
          ))}
        </tbody>
      </table>
      )}
      {result.raci_marked ? <p>تعيينات RACI تنتظر المراجعة بعد التغيير: <Latin>{result.raci_marked}</Latin></p> : null}
      {result.ignored_sheets.length ? (
        <p>أوراق لم تُقرأ لأن اسمها غير معروف: <bdi>{result.ignored_sheets.join("، ")}</bdi></p>
      ) : null}
    </>
  );
}

function ImportForm({ onDone }: { onDone: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [entity, setEntity] = useState("units");
  const [result, setResult] = useState<ImportResult | null>(null);
  const { busy, run, outcome } = useAction();
  const csv = file !== null && /\.csv$/i.test(file.name);
  return (
    <form className="panel" aria-label="استيراد الهيكل"
      onSubmit={(e) => {
        e.preventDefault();
        if (!file) return;
        setResult(null);
        void run(async () => {
          setResult(await organization.importFile(file, csv ? entity : null));
          onDone();
          return "اكتمل الاستيراد.";
        });
      }}>
      <h2>استيراد الهيكل</h2>
      <p>
        ملف Excel بأوراق: {Object.values(ORG_ENTITIES).join("، ")}. أو ملف CSV لكيان واحد. يُستورد الملف كله
        أو لا يُستورد منه شيء، وما غاب عنه يبقى كما هو.
      </p>
      <Field label="الملف" type="file" accept=".xlsx,.csv" required onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      {csv ? <Select label="محتوى ملف CSV" value={entity} onChange={setEntity} options={Object.entries(ORG_ENTITIES)} /> : null}
      <button type="submit" disabled={busy || !file}>
        {busy ? "جارٍ الاستيراد…" : "استيراد"}
      </button>
      {outcome}
      {result ? <Counts result={result} /> : null}
    </form>
  );
}

/** ما تحتاجه كل وحدة في الشجرة، بمعرّف الوحدة أو الوظيفة. */
interface Shown {
  below: ReadonlyMap<string | null, Unit[]>;
  posts: ReadonlyMap<string | null, Position[]>;
  names: ReadonlyMap<string, string[]>;
  sops: ReadonlyMap<string | null, Sop[]>;
  titles: ReadonlyMap<string, string>;
}

function Branch({ unit, shown, depth }: { unit: Unit; shown: Shown; depth: number }) {
  const { below, posts, names, sops, titles } = shown;
  const own = posts.get(unit.id) ?? [];
  const under = below.get(unit.id) ?? [];
  return (
    <li>
      <details open={depth === 0}>
        <summary>
          <bdi>{unit.name_ar}</bdi> ({labelOf(UNIT_LEVELS, unit.level)}، <Latin>{unit.code}</Latin>)
          {unit.status === "inactive" ? "، غير نشطة" : null}
        </summary>
        {own.length ? (
          <ul aria-label={`وظائف ${unit.name_ar}`}>
            {own.map((p) => (
              <li key={p.id}>
                <bdi>{p.title_ar}</bdi>: <bdi>{names.get(p.id)?.join("، ") ?? "شاغرة"}</bdi>
              </li>
            ))}
          </ul>
        ) : <p className="hint">لا وظائف مسجلة لهذه الوحدة.</p>}
        <UnitDetails unit={unit.id} name={unit.name_ar} sops={sops.get(unit.id) ?? []} positions={titles} />
        {under.length ? (
          <ul>
            {under.map((u) => <Branch key={u.id} unit={u} shown={shown} depth={depth + 1} />)}
          </ul>
        ) : null}
      </details>
    </li>
  );
}

function group<T>(rows: T[], key: (row: T) => string | null): Map<string | null, T[]> {
  const out = new Map<string | null, T[]>();
  for (const row of rows) out.set(key(row), [...(out.get(key(row)) ?? []), row]);
  return out;
}

function Tree({ graph, sops }: { graph: Graph; sops: Sop[] }) {
  if (graph.units.length === 0) return <p>لا وحدات في هذا الهيكل بعد.</p>;
  const known = new Set(graph.units.map((u) => u.id));
  // أصل خارج المعروض (شجرة وحدة، أو أصل غير نشط) يجعل الوحدة رأساً، فلا تختفي.
  const below = group(graph.units, (u) => (u.parent_id && known.has(u.parent_id) ? u.parent_id : null));
  const posts = group(graph.positions, (p) => p.unit_id);
  const titles = new Map(graph.positions.map((p) => [p.id, p.title_ar]));
  const waiting = sops.filter((s) => s.needs_review > 0);
  const names = new Map<string, string[]>();
  for (const p of graph.people) if (p.position_id) names.set(p.position_id, [...(names.get(p.position_id) ?? []), p.name_ar]);
  const shown: Shown = { below, posts, names, titles, sops: group(sops, (s) => s.unit_id) };
  return (
    <>
      <Status>
        الوحدات: <Latin>{graph.units.length}</Latin>، والوظائف: <Latin>{graph.positions.length}</Latin>، والأشخاص:{" "}
        <Latin>{graph.people.length}</Latin>
      </Status>
      {graph.masked ? <p className="hint">أسماء الأشخاص محجوبة عن دورك وتظهر نجوماً.</p> : null}
      {waiting.length ? (
        <section aria-labelledby="raci-title" className="panel">
          <h3 id="raci-title">تعيينات RACI تنتظر المراجعة</h3>
          <p>تغيّر البناء تحتها، فراجع من ينفذ ومن يُساءل. تزول العلامة حين تُستورد خطوات الإجراء بمصفوفتها.</p>
          <Sops rows={waiting} positions={titles} />
        </section>
      ) : null}
      <ul>
        {(below.get(null) ?? []).map((u) => <Branch key={u.id} unit={u} shown={shown} depth={0} />)}
      </ul>
    </>
  );
}

function Browse({ info }: { info: SessionInfo }) {
  const whole = canForTenant(info, "org.read");
  const units = useUnits(info);
  const [picked, setRoot] = useState("");
  const root = picked || (whole ? "" : (units[0]?.[0] ?? ""));
  const [inactive, setInactive] = useState(false);
  const graph = useLoad(
    useCallback(async () => {
      const [data, sops] = await Promise.all([organization.graph(root, inactive), organization.sops(root, inactive)]);
      return { data, sops };
    }, [root, inactive]),
    whole || root !== "",
  );
  if (!whole && units.length === 0) return <p>قراءة الهيكل بمنحة على الجهة أو على إدارة. منحتك على معيار، فلا تشمله.</p>;
  return (
    <section aria-labelledby="tree-title">
      <h2 id="tree-title">الوحدات ووظائفها</h2>
      <Select label="اعرض" value={root} onChange={setRoot} options={units} {...(whole ? { empty: "الهيكل كله" } : {})} />
      <p>
        <label>
          <input type="checkbox" checked={inactive} onChange={(e) => setInactive(e.target.checked)} /> أظهر الوحدات غير
          النشطة
        </label>
      </p>
      <Loadable of={graph}>{({ data, sops }) => <Tree key={root} graph={data} sops={sops} />}</Loadable>
    </section>
  );
}

export function Structure({ info }: { info: SessionInfo }) {
  const [imports, setImports] = useState(0);
  return (
    <>
      <h1>الهيكل والرسم المؤسسي</h1>
      {can(info, "org.import") ? <ImportForm onDone={() => setImports((n) => n + 1)} /> : null}
      <Browse key={imports} info={info} />
    </>
  );
}
