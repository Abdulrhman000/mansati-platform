/** الاستوديو (C22، DS-03.R008، DS-09.R001): المسودات بمراحلها، وبدء مسودة، ومتابعتها إلى النشر. */
import { useState } from "react";
import type { SessionInfo } from "../api/identity";
import { studio } from "../api/studio";
import { Loadable, useLoad } from "../components/async";
import { Status } from "../components/ui";
import { BUILD_SOURCES, BUILD_STATUS, labelOf } from "../labels";
import { navigate, useQuery, withQuery } from "../nav";
import { canForTenant } from "../permissions";
import { formatDateTime } from "../strings";
import { BuildPanel } from "./StudioBuild";
import { StudioCreate } from "./StudioCreate";

/** حد صفحة الخادم؛ ما قبلها يُفتح من مصدره. */
const PAGE = 50;

export function Studio({ info }: { info: SessionInfo }) {
  const reads = canForTenant(info, "studio.read");
  const builds = useLoad(studio.builds, reads);
  const reference = useLoad(studio.reference, reads);
  const [creating, setCreating] = useState(false);
  const chosen = useQuery().get("build");
  const show = (id: string | null) => navigate(withQuery("/studio", { build: id }));
  if (!reads)
    return (
      <>
        <h1>الاستوديو</h1>
        <p>قراءة مسودات الفرق لمدير النظام ومالك المعيار والمراجع بنطاق الجهة، ولمشرف العضو مسودته.</p>
        {chosen ? <BuildPanel key={chosen} id={chosen} info={info} onDone={() => undefined} /> : null}
      </>
    );
  return (
    <>
      <h1>الاستوديو</h1>
      <p className="hint">يبني فريق وكلاء من مصدر مسجل إلى النشر. كل خطوة قرار إنسان، ولا يعمل وكيل قبل اكتمال الموافقات.</p>
      {canForTenant(info, "studio.design") ? (
        <>
          <p className="actions">
            <button type="button" aria-expanded={creating} onClick={() => setCreating(!creating)}>مسودة جديدة</button>
          </p>
          {creating ? (
            <Loadable of={reference}>
              {(r) => (
                <StudioCreate info={info} reference={r}
                  onDone={(id) => {
                    setCreating(false);
                    builds.reload();
                    show(id);
                  }} />
              )}
            </Loadable>
          ) : null}
        </>
      ) : null}
      <h2>المسودات</h2>
      <Loadable of={builds}>
        {(items) => {
          const known = items.some((b) => b.id === chosen);
          return (
            <>
              {items.length === 0 ? <p>لا مسودة بعد.</p> : null}
              {items.length === PAGE ? <Status>{`يُعرض أحدث ${PAGE} مسودة.`}</Status> : null}
              <ul className="cards">
                {items.map((b) => (
                  <li key={b.id} className="panel">
                    <h3><bdi>{b.charter.goal_ar}</bdi></h3>
                    <p>
                      {labelOf(BUILD_STATUS, b.status)}، {labelOf(BUILD_SOURCES, b.source)}، {b.charter.domain_name_ar}، آخر تعديل{" "}
                      <bdi>{formatDateTime(b.updated_at)}</bdi>
                    </p>
                    <p>المرحلة الحالية: {b.stages.find((s) => s.state === "current" || s.state === "rejected")?.name_ar ?? "اكتملت"}</p>
                    <p className="actions">
                      <button type="button" aria-expanded={chosen === b.id} aria-label={`افتح: ${b.charter.goal_ar}`}
                        onClick={() => show(chosen === b.id ? null : b.id)}>
                        {chosen === b.id ? "أغلق" : "افتح"}
                      </button>
                    </p>
                    {chosen === b.id ? <BuildPanel id={b.id} info={info} onDone={builds.reload} /> : null}
                  </li>
                ))}
              </ul>
              {chosen && !known ? <BuildPanel key={chosen} id={chosen} info={info} onDone={builds.reload} /> : null}
            </>
          );
        }}
      </Loadable>
    </>
  );
}
