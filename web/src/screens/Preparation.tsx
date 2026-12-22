/**
 * تقدير الإعداد لنظام النجوم (Q-311): حصة كل محور لنوع قناة بعدد أسئلته المنطبقة. تقدير لا وزن رسمي،
 * فالوسم ونوع القناة والأساس مع كل عرض، ولا درجة ولا نجوم متوقعة.
 */
import { useCallback, useState } from "react";
import { frameworks } from "../api/frameworks";
import type { EstimateRow, VersionView } from "../api/frameworks";
import { Loadable, useLoad } from "../components/async";
import { Select } from "../components/pickers";
import { Latin } from "../components/ui";

/** 1,2,3,5 ← "1-3, 5". */
export function ranges(numbers: number[]): string {
  const out: [number, number][] = [];
  for (const n of numbers) {
    const last = out.at(-1);
    if (last && n === last[1] + 1) last[1] = n;
    else out.push([n, n]);
  }
  return out.map(([a, b]) => (a === b ? String(a) : `${a}-${b}`)).join(", ");
}

function Cells({ row }: { row: EstimateRow }) {
  return (
    <>
      <td><Latin>{row.questions_applicable}</Latin> من <Latin>{row.questions_total}</Latin></td>
      <td><Latin>{row.estimated_share_percent}%</Latin></td>
    </>
  );
}

function Shares({ framework, no, channel }: { framework: string; no: number; channel: string }) {
  const found = useLoad(useCallback(() => frameworks.preparation(framework, no, channel), [framework, no, channel]));
  return (
    <Loadable of={found}>
      {({ label_ar, channel_type, basis, reference, axes }) => (
        <>
          <p>{basis.rule_ar}</p>
          <p>
            الأساس: <Latin>{basis.questions_applicable}</Latin> من <Latin>{basis.questions_total}</Latin> سؤالاً تنطبق على {channel_type.title_ar}،
            {" "}من <bdi>{reference.title_ar}</bdi>، طبعة <bdi>{reference.edition}</bdi>. رموز القنوات في الصفحة <Latin>{basis.legend_page}</Latin>،
            والمعادلة في الصفحة <Latin>{basis.formula_page}</Latin>.
          </p>
          <div className="scroll">
            <table>
              <caption>{label_ar}: {channel_type.title_ar}</caption>
              <thead>
                <tr>{["المحور", "الأسئلة المنطبقة", "الحصة المقدّرة", "أرقام الأسئلة", "صفحات الدليل"].map((h) => <th key={h} scope="col">{h}</th>)}</tr>
              </thead>
              {axes.map((axis) => (
                <tbody key={axis.code}>
                  <tr>
                    <th scope="rowgroup"><Latin>{axis.code}</Latin> <bdi>{axis.title_ar}</bdi></th>
                    <Cells row={axis} />
                    <td>مجموع محاوره الفرعية</td>
                    <td><Latin>{axis.page}</Latin></td>
                  </tr>
                  {axis.sub_axes.map((sub) => (
                    <tr key={sub.code}>
                      <th scope="row"><Latin>{sub.code}</Latin> <bdi>{sub.title_ar}</bdi></th>
                      <Cells row={sub} />
                      <td><Latin>{ranges(sub.questions) || "—"}</Latin></td>
                      <td><Latin>{ranges(sub.pages) || "—"}</Latin></td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
        </>
      )}
    </Loadable>
  );
}

export function Preparation({ view }: { view: VersionView }) {
  const [channel, setChannel] = useState("");
  const offered = view.preparation_estimate;
  if (!offered) return null;
  return (
    <section className="panel" aria-labelledby="preparation-title">
      <h3 id="preparation-title">تقدير الإعداد حسب نوع القناة</h3>
      <p><strong>{offered.label_ar}</strong></p>
      {offered.unavailable_ar ? <p>{offered.unavailable_ar}</p> : (
        <>
          <Select label="نوع القناة" value={channel} empty="اختر نوع القناة" onChange={setChannel}
            options={offered.channel_types.map((c): [string, string] => [c.id, c.title_ar])} />
          {channel ? <Shares framework={view.framework.id} no={view.version.version_no} channel={channel} /> : null}
        </>
      )}
    </section>
  );
}
