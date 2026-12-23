/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// لا CDN ولا اتصال خارجي: كل الأصول من الحزمة نفسها، والـ API على الأصل نفسه خلف nginx (Q-51).
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  build: {
    outDir: "dist",
    sourcemap: false,
    // لا سكربت مضمّن في index.html، فتكفي CSP بـ script-src 'self'.
    modulePreload: { polyfill: false },
  },
  server: {
    // للاختبار وحده: فحص المطابقة يقرأ مصدر الأدوار والأغراض والعقود. خادم التطوير لا يخرج عن web/.
    fs: { allow: mode === "test" ? [".", "../app", "../config", "../docs/architecture/03-data-contracts"] : ["."] },
    proxy: { "/api": { target: "http://127.0.0.1:8000", rewrite: (p) => p.replace(/^\/api/, "") } },
  },
  test: {
    environment: "jsdom",
    // أصل HTTPS ليقبل jsdom cookies ``__Host-`` كما في المتصفح.
    environmentOptions: { jsdom: { url: "https://mansati.localhost/" } },
    globals: true,
    // حارس من التعليق لا مقياس أداء: أطول اختبار 1.8 ث وحده و 5.6 ث في المجموعة كاملة بالتغطية (Q-339).
    testTimeout: 20_000,
    setupFiles: ["src/test/setup.ts"],
    restoreMocks: true,
    css: true,
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/test/**", "src/main.tsx", "src/**/*.test.{ts,tsx}"],
      reporter: ["text-summary", "text"],
      // هدف DoD (CLAUDE.md §4): ≥ 90%.
      thresholds: { lines: 90, statements: 90, functions: 90, branches: 85 },
    },
  },
}));
