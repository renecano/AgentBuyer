// ESLint (8.2): JS recomendado + typescript-eslint con información de tipos + reglas de
// hooks de React. Ninguna regla se apaga en bloque: si una línea necesita una excepción,
// va con eslint-disable-next-line y el porqué al lado.
import js from "@eslint/js";
import reactHooks from "eslint-plugin-react-hooks";
import globals from "globals";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["dist", "node_modules", "coverage", "e2e/.dist", "playwright-report", "test-results"] },
  {
    files: ["**/*.{ts,tsx}"],
    extends: [js.configs.recommended, ...tseslint.configs.recommendedTypeChecked],
    languageOptions: {
      ecmaVersion: 2022,
      globals: { ...globals.browser },
      parserOptions: {
        projectService: true,
        tsconfigRootDir: import.meta.dirname,
      },
    },
    plugins: { "react-hooks": reactHooks },
    rules: {
      ...reactHooks.configs.recommended.rules,
    },
  },
  {
    // Tests y su soporte corren en Node (vitest.config.ts: environment "node").
    files: ["src/**/*.test.ts", "src/test/**/*.ts", "*.config.ts", "e2e/**/*.{ts,mjs}"],
    languageOptions: { globals: { ...globals.node } },
  },
);
