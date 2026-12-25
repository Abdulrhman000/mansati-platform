/**
 * اختيار المشرف بالاسم (Q-351 البند 2). القائمة ممن يقبل الخادم موافقته على وحدة العضو: معرّف واسم وحدهما.
 * فتحها كشف أسماء يُدقَّق، فلا تُقرأ إلا حين يفتح القارئ موضعها.
 */
import { useCallback } from "react";
import { studio } from "../api/studio";
import type { Person } from "../api/studio";
import { Loadable, useLoad } from "./async";
import { Select } from "./pickers";

export function SupervisorSelect({ unit, value, onChange, without, empty = "اختر المشرف", required, hint }: {
  unit: string | null;
  value: string;
  onChange: (id: string) => void;
  /** من لا يصح مشرفاً هنا بفصل المهام (طالب بناء دراسة). */
  without?: string;
  empty?: string;
  required?: boolean;
  hint?: string;
}) {
  const people = useLoad(useCallback(() => studio.supervisors(unit), [unit]));
  return (
    <Loadable of={people}>
      {({ items }) => {
        const shown = items.filter((p) => p.id !== without);
        return shown.length === 0 ? (
          <p>لا مستخدم آخر تشمل صلاحيته الإشراف هنا. يضيفها مدير النظام من شاشة المستخدمين.</p>
        ) : (
          <Select label="المشرف البشري" value={value} onChange={onChange} empty={empty} {...(required ? { required } : {})}
            options={shown.map((p) => [p.id, twin(shown, p)])} {...(hint ? { hint } : {})} />
        );
      }}
    </Loadable>
  );
}

/** اسمان متطابقان يفرّق بينهما أول المعرّف. */
const twin = (all: Person[], p: Person) =>
  all.some((o) => o.id !== p.id && o.name_ar === p.name_ar) ? `${p.name_ar} (${p.id.slice(0, 8)})` : p.name_ar;

/** أسماء المؤهلين الآن لكل وحدة من ``units``، بمفتاح ``الوحدة:المعرّف``. */
export async function eligibleNames(units: (string | null)[]): Promise<Map<string, string>> {
  const places = [...new Set(units)];
  const lists = await Promise.all(places.map((u) => studio.supervisors(u)));
  return new Map(places.flatMap((u, i) => (lists[i]?.items ?? []).map((p) => [`${u ?? ""}:${p.id}`, p.name_ar])));
}
