/** قائمة بصفحات الخادم: الأولى بحالاتها، وما بعدها يُضم بطلب المستخدم. لا عدد إجمالي لأن الخادم لا يعيده. */
import { useCallback, useState } from "react";
import type { PageOf } from "../api/work";
import { useLoad } from "../components/async";

/** أكثر ما يُقرأ تلقائياً من قائمة واحدة، كي لا تفتح شاشة عشرات الطلبات `[تقدير]`. */
const AUTO_PAGES = 4;

export async function readPages<T>(page: (cursor: string | null) => Promise<PageOf<T>>): Promise<PageOf<T>> {
  const all: PageOf<T> = { items: [], next_cursor: null };
  for (let n = 0; n < AUTO_PAGES; n++) {
    const got = await page(all.next_cursor);
    all.items.push(...got.items);
    all.next_cursor = got.next_cursor;
    if (!got.next_cursor) break;
  }
  return all;
}

/** ``page`` ثابتة المرجع. إعادة تحميل الأولى تُسقط ما ضُم بعدها، فلا يبقى قديم بجانب جديد. */
export function usePaged<T>(page: (cursor: string | null) => Promise<PageOf<T>>) {
  const first = useLoad(useCallback(() => page(null), [page]));
  const [added, setAdded] = useState<{ to: PageOf<T>; items: T[]; next: string | null } | null>(null);
  const base = first.data;
  const mine = added && added.to === base ? added : null;
  const list = base && {
    items: mine ? [...base.items, ...mine.items] : base.items,
    next: mine ? mine.next : base.next_cursor,
  };
  const more = async () => {
    if (!base || !list?.next) return;
    const got = await page(list.next);
    setAdded({ to: base, items: [...(mine?.items ?? []), ...got.items], next: got.next_cursor });
  };
  return { ...first, data: list, more };
}
