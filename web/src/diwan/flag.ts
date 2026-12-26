/**
 * علم هيكل الديوان: سطر ``mansati-shell`` في ``index.html``، ويضبطه ``WEB_SHELL`` عند تشغيل حاوية الويب.
 * ما لم يكن ``diwan`` يبقى الهيكل القديم.
 */
export const SHELL_META = "mansati-shell";

export const diwanOn = (): boolean =>
  document.querySelector<HTMLMetaElement>(`meta[name="${SHELL_META}"]`)?.content === "diwan";
