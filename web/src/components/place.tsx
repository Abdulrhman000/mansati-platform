/** أين يوضع الدليل أو المؤشر: الإطار وبنده ومتطلبه ووحدته، من نطاق من يرفع. */
import { useCallback, useState } from "react";
import { excellence } from "../api/excellence";
import type { SessionInfo } from "../api/identity";
import { useQuery } from "../nav";
import { byUnitOnly, can } from "../permissions";
import { Loadable, useLoad } from "./async";
import { FrameworkSelect, NodeSelect, Select, useFrameworks, useUnits } from "./pickers";

/** ``replaces``: لبديل دليل قائم، فالبند ومتطلبه منه ولا يُختار إلا الوحدة. */
export function usePlace(info: SessionInfo, replaces = false) {
  const query = useQuery();
  const frameworks = useFrameworks(info);
  const units = useUnits(info);
  const [framework, setFramework] = useState(query.get("framework") ?? "");
  const readiness = useLoad(
    useCallback(() => excellence.readiness(framework), [framework]),
    !replaces && framework !== "",
  );
  const [node, setNode] = useState(query.get("node") ?? "");
  const [requirement, setRequirement] = useState(query.get("requirement") ?? "");
  const [chosenUnit, setUnit] = useState("");
  // منحته على إدارات وحدها: الخادم لا يقبل منه دليلاً بلا وحدة.
  const unitNeeded = !replaces && byUnitOnly(info, "evidence.submit");
  const unit = chosenUnit || (unitNeeded && units.length === 1 ? (units[0]?.[0] ?? "") : "");
  const nodes = (readiness.data?.nodes ?? []).filter((n) => can(info, "evidence.submit", n.criterion_key));
  const place = nodes.find((n) => n.node_id === node);

  const nodeFields = replaces ? null : (
    <>
      <FrameworkSelect of={frameworks} value={framework}
        onChange={(id) => { setFramework(id); setNode(""); setRequirement(""); }} />
      {framework ? (
        <Loadable of={readiness}>
          {() =>
            nodes.length === 0 ? (
              <p>لا بند في نطاقك يقبل رفع دليل في هذا الإطار.</p>
            ) : (
              <NodeSelect nodes={nodes} value={node} onChange={(id) => { setNode(id); setRequirement(""); }} />
            )
          }
        </Loadable>
      ) : null}
      {place?.requirements.length ? (
        <Select label="متطلب الدليل" value={requirement} onChange={setRequirement} empty="بلا متطلب محدد"
          hint="دليل بلا متطلب محدد لا يغطي متطلباً في حساب الجاهزية."
          options={place.requirements.map((r) => [r.requirement_id, r.description_ar])} />
      ) : null}
    </>
  );
  const unitField = units.length ? (
    <Select label={unitNeeded ? "الوحدة" : "الوحدة (اختياري)"} value={unit} onChange={setUnit}
      required={unitNeeded} options={units}
      empty={replaces ? "وحدة الدليل الأصل" : unitNeeded ? "اختر الوحدة" : "بلا وحدة"} />
  ) : null;
  return {
    nodeFields,
    unitField,
    ready: replaces || (place !== undefined && (!unitNeeded || unit !== "")),
    /** حقول الخادم؛ الفارغ منها يُحذف عند الإرسال. */
    fields: { unit_id: unit, ...(replaces ? {} : { subcriterion_id: node, requirement_id: place ? requirement : "" }) },
  };
}

/** بلا الحقول الفارغة: الخادم يفرق بين غياب الحقل وقيمة فارغة. */
export const filled = (fields: Record<string, string>): Record<string, string> =>
  Object.fromEntries(Object.entries(fields).filter(([, value]) => value !== ""));
