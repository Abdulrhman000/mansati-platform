import js from "@eslint/js";
import jsxA11y from "eslint-plugin-jsx-a11y";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "coverage", "node_modules"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.strict, jsxA11y.flatConfigs.strict],
    languageOptions: { globals: globals.browser },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
      // لا تخزين للأسرار في المتصفح: الجلسة cookie فقط (T-011).
      "no-restricted-globals": ["error", "localStorage"],
      "no-restricted-properties": [
        "error",
        { object: "window", property: "localStorage", message: "لا أسرار في localStorage" },
      ],
    },
  },
);
