/**
 * سجل الأدلة (``/evidence``، T-106): القائمة ومرشحاتها، وما ينتظر المراجعة (``?view=review``)، وتعارض
 * الأرقام (``?view=conflicts``)، وأقفال الفترات (``?view=locks``)، ومؤشر جديد (``?view=kpi``)، ودليل واحد (``?item=``). الخادم يقصر كل قائمة على نطاق القارئ.
 */
import { useCallback, useState } from "react";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { Loadable, useLoad } from "../components/async";
import { EvidenceLink, FrameworkSelect, Pager, Select, useFrameworks } from "../components/pickers";
import { Latin, Link } from "../components/ui";
import { EVIDENCE_KIND, EVIDENCE_STATUS, REVIEW_REASONS, countingState, labelOf } from "../labels";
import { useQuery, withQuery } from "../nav";
import { can } from "../permissions";
import { Conflicts } from "./Conflicts";
import { EvidenceItem } from "./EvidenceItem";
import { EvidenceForm } from "./EvidenceForm";
import { KpiForm } from "./Kpi";
import { Locks } from "./Locks";

const SHOW: [string, string, Record<string, string>][] = [
  ["needs_review", "يحتاج مراجعة", { needs_review: "1" }],
  ["submitted", "ينتظر البت", { status: "submitted" }],
  ["suspended", "موقوف لتغيّر بنده", { suspended: "1" }],
  ["disputed", "موقوف لتعارض رقمه", { disputed: "1" }],
  ["counted", "محتسب", { counted: "1" }],
  ["draft", "مسودة", { status: "draft" }],
  ["rejected", "مرفوض", { status: "rejected" }],
];

function EvidenceList({ initial, framework }: { initial: string; framework: string }) {
  const [show, setShow] = useState(initial);
  const [offset, setOffset] = useState(0);
  const [shownFramework, setShownFramework] = useState(framework);
  if (shownFramework !== framework) {
    setShownFramework(framework);
    setOffset(0);
  }
  const page = useLoad(
    useCallback(
      () =>
        excellence.evidenceList({
          framework_id: framework,
          offset: String(offset),
          // لكل مرفق دورته ومراجعته، فلا يُخفى إلا من القائمة العامة.
          ...(SHOW.find(([key]) => key === show)?.[2] ?? { root: "1" }),
        }),
      [framework, offset, show],
    ),
  );
  return (
    <>
      <Select label="المعروض" value={show} empty="كل الأدلة" options={SHOW.map(([key, name]) => [key, name])}
        onChange={(value) => { setShow(value); setOffset(0); }} />
      <Loadable of={page}>
        {({ items, total, limit }) =>
          total === 0 ? (
            <p>لا أدلة بهذا الوصف في نطاقك.</p>
          ) : (
            <>
              <div className="scroll">
                <table>
                  <caption>
                    الأدلة في نطاقك: <Latin>{total}</Latin>
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col">الدليل</th>
                      <th scope="col">المعيار</th>
                      <th scope="col">النوع</th>
                      <th scope="col">الحالة</th>
                      <th scope="col">الاحتساب</th>
                      <th scope="col">ما يحتاج مراجعة</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map((e) => (
                      <tr key={e.evidence.id}>
                        <th scope="row">
                          <EvidenceLink id={e.evidence.id}>
                            <bdi>{e.evidence.title_ar}</bdi>
                          </EvidenceLink>
                        </th>
                        <td>
                          <Latin>{e.criterion_key}</Latin>
                        </td>
                        <td>{labelOf(EVIDENCE_KIND, e.evidence.kind)}</td>
                        <td>{labelOf(EVIDENCE_STATUS, e.evidence.status)}</td>
                        <td>{countingState(e)}</td>
                        <td>{e.review.map((r) => labelOf(REVIEW_REASONS, r.reason)).join("، ") || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager total={total} limit={limit} offset={offset} onMove={setOffset} />
            </>
          )
        }
      </Loadable>
    </>
  );
}

export function Evidence({ info }: { info: SessionInfo }) {
  const query = useQuery();
  const view = query.get("view");
  const item = query.get("item");
  const conflict = query.get("conflict");
  const frameworks = useFrameworks(info);
  const [framework, setFramework] = useState(query.get("framework") ?? "");
  const [version, setVersion] = useState(0);

  if (!can(info, "evidence.read"))
    return (
      <>
        <h1>الأدلة والمؤشرات</h1>
        <p>قراءة الأدلة لمالك المعيار ومساهم الأدلة والمراجع، كل في نطاقه. دورك الحالي لا يشملها.</p>
      </>
    );
  const onConflicts = view === "conflicts" || conflict !== null;
  return (
    <>
      <nav aria-label="أقسام الأدلة" className="tabs">
        <Link to="/evidence" current={!view && !item && !onConflicts}>
          الأدلة
        </Link>
        <Link to={withQuery("/evidence", { view: "review" })} current={view === "review"}>
          ما ينتظر المراجعة
        </Link>
        <Link to={withQuery("/evidence", { view: "conflicts" })} current={onConflicts}>
          تعارض الأرقام
        </Link>
        <Link to={withQuery("/evidence", { view: "locks" })} current={view === "locks"}>
          أقفال الفترات
        </Link>
        {can(info, "evidence.submit") ? (
          <Link to={withQuery("/evidence", { view: "kpi" })} current={view === "kpi"}>
            مؤشر جديد
          </Link>
        ) : null}
      </nav>
      {item ? (
        <EvidenceItem key={item} id={item} info={info} />
      ) : onConflicts ? (
        <Conflicts id={conflict} info={info} />
      ) : view === "locks" ? (
        <Locks info={info} />
      ) : view === "kpi" && can(info, "evidence.submit") ? (
        <>
          <h1>مؤشر جديد</h1>
          <p>لكل قيمة مصدر: ملف معتمد تظهر فيه. تُراجع السلسلة وتُعتمد كأي دليل.</p>
          <KpiForm info={info} />
        </>
      ) : (
        <>
          <h1>{view === "review" ? "أدلة تنتظر المراجعة" : "الأدلة والمؤشرات"}</h1>
          {view === "review" ? (
            <p>
              أدلة تغيّر نص بنودها أو حُذف أو حل بديل محل أصلها. ما تغيّر نص بنده لا يُحتسب حتى يؤكد مراجع
              غير رافعه أنه ما زال يثبت البند.
            </p>
          ) : null}
          <FrameworkSelect of={frameworks} value={framework} onChange={setFramework} empty="كل الأطر" />
          <EvidenceList key={`${view ?? ""}:${version}`} framework={framework}
            initial={view === "review" ? "needs_review" : ""} />
          {can(info, "evidence.submit") && view !== "review" ? (
            <EvidenceForm info={info} onDone={() => setVersion((n) => n + 1)} />
          ) : null}
        </>
      )}
    </>
  );
}
