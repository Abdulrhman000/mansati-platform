/**
 * علم هيكل الديوان: سطر ``mansati-shell`` في ``index.html``. ما لم يكن ``diwan`` يبقى الهيكل القديم،
 * والتراجع إعادة السطر كما كان بلا بناء جديد.
 */
export const SHELL_META = "mansati-shell";

export const diwanOn = (): boolean =>
  document.querySelector<HTMLMetaElement>(`meta[name="${SHELL_META}"]`)?.content === "diwan";
