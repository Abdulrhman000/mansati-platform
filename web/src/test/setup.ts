import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";
import { setCsrfToken } from "../api/client";

afterEach(() => {
  cleanup();
  setCsrfToken(null);
  window.sessionStorage.clear();
  document.cookie = "__Host-mansati_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; Secure";
  window.history.replaceState(null, "", "/");
});
