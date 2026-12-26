/**
 * الفاتح والداكن: إعداد الجهاز حتى يختار المستخدم، ويبقى اختياره ما بقيت النافذة (sessionStorage؛ ليس سراً).
 * السمة على ``<html>``، فتشمل صفحة الدخول أيضاً.
 */
import { useCallback, useLayoutEffect, useState, useSyncExternalStore } from "react";

export type Theme = "light" | "dark";
export const THEME_KEY = "mansati.theme";

// قد لا توفرها بيئة العرض، والفاتح عندئذ هو الأصل.
const device = () => window.matchMedia?.("(prefers-color-scheme: dark)");

function watchDevice(changed: () => void): () => void {
  const query = device();
  query?.addEventListener("change", changed);
  return () => query?.removeEventListener("change", changed);
}

const deviceTheme = (): Theme => (device()?.matches ? "dark" : "light");

function chosenBefore(): Theme | null {
  const saved = window.sessionStorage.getItem(THEME_KEY);
  return saved === "light" || saved === "dark" ? saved : null;
}

/** يضع سمات الديوان على الوثيقة ما دام ``on``، ولا يلمسها بغيره. */
export function useTheme(on: boolean): { theme: Theme; toggle: () => void } {
  const byDevice = useSyncExternalStore(watchDevice, deviceTheme);
  const [chosen, setChosen] = useState(chosenBefore);
  const theme = chosen ?? byDevice;
  useLayoutEffect(() => {
    if (!on) return;
    const { dataset } = document.documentElement;
    dataset.shell = "diwan";
    dataset.theme = theme;
    return () => {
      delete dataset.shell;
      delete dataset.theme;
    };
  }, [on, theme]);
  const toggle = useCallback(() => {
    const next = theme === "dark" ? "light" : "dark";
    window.sessionStorage.setItem(THEME_KEY, next);
    setChosen(next);
  }, [theme]);
  return { theme, toggle };
}
