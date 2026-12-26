/** يشغّل علم الديوان لاختبار واحد: السطر نفسه الذي في ``index.html``. */
import { afterEach, beforeEach } from "vitest";
import { SHELL_META } from "../diwan/flag";

export function withDiwan(): void {
  let meta: HTMLMetaElement;
  beforeEach(() => {
    meta = document.createElement("meta");
    meta.name = SHELL_META;
    meta.content = "diwan";
    document.head.append(meta);
    window.scrollTo = () => undefined; // jsdom بلا تمرير
  });
  afterEach(() => meta.remove());
}
