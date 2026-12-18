import { defineConfig } from "vitest/config";

// Tests unitarios de la lógica sin UI (canonicalización, almacén de llaves, enrolamiento,
// mensaje firmado). Corren en Node: trae WebCrypto con Ed25519 nativo, y
// fake-indexeddb (src/test/setup.ts) pone un IndexedDB en memoria.
export default defineConfig({
  test: {
    environment: "node",
    include: ["src/**/*.test.ts"],
    setupFiles: ["./src/test/setup.ts"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      exclude: ["src/**/*.test.ts", "src/test/**", "src/vite-env.d.ts"],
      reporter: ["text-summary", "text"],
      // 8.2: umbrales = cobertura REAL medida al fijarlos (redondeada hacia abajo), no
      // una meta inventada. Bajar de aquí rompe el CI. Los componentes React no tienen
      // tests unitarios (corren en Node, sin DOM): los cubre el recorrido de navegador
      // y, desde la Fase 11, el E2E con Playwright.
      thresholds: {
        statements: 31,
        branches: 22,
        functions: 29,
        lines: 31,
      },
    },
  },
});
