/** توجيه صغير فوق History API (بلا مكتبة توجيه). */
import { useMemo, useSyncExternalStore } from "react";

const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

export function navigate(to: string, options: { replace?: boolean } = {}): void {
  if (options.replace) window.history.replaceState(null, "", to);
  else window.history.pushState(null, "", to);
  listeners.forEach((listener) => listener());
}

export function usePathname(): string {
  return useSyncExternalStore(subscribe, () => window.location.pathname);
}

/** معاملات الاستعلام: معرّفات العرض وحدها (إطار، دليل، مسودة)، فلا نص مستخدم في العنوان. */
export function useQuery(): URLSearchParams {
  const search = useSyncExternalStore(subscribe, () => window.location.search);
  return useMemo(() => new URLSearchParams(search), [search]);
}

/** مسار باستعلام مما له قيمة. */
export function withQuery(path: string, params: Record<string, string | null | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) if (value) query.set(key, value);
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

/** الرمز من الـ fragment (``/invite#<token>``) دون تعديل العنوان (قراءة نقية). */
export function readFragment(): string {
  return decodeURIComponent(window.location.hash.replace(/^#/, ""));
}

/** يمحو الـ fragment أو الاستعلام من العنوان والسجل (``history.replaceState``) فلا يبقى الرمز فيهما. */
export function clearUrlSecrets(): void {
  window.history.replaceState(null, "", window.location.pathname);
}

/** الانتقال إلى مزود الهوية (HTTPS فقط). منفصل ليُستبدل في الاختبارات. */
export const external = {
  assign(url: string): void {
    window.location.assign(url);
  },
};
