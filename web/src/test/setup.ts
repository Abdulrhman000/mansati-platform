import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";
import { setCsrfToken } from "../api/client";

// مهلة انتظار ظهور العنصر؛ الثانية الافتراضية تفشل حين يكون الجهاز مشغولاً (Q-342). ما لا يظهر يفشل كما كان.
configure({ asyncUtilTimeout: 10_000 });

afterEach(() => {
  cleanup();
  setCsrfToken(null);
  window.sessionStorage.clear();
  document.cookie = "__Host-mansati_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; Secure";
  window.history.replaceState(null, "", "/");
});
