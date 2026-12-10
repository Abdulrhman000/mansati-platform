/** توجيه صغير فوق History API (بلا مكتبة توجيه). */
import { useSyncExternalStore } from "react";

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
