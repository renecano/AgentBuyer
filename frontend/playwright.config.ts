import { defineConfig, devices } from "@playwright/test";

// Fase 11: E2E con Chromium real (WebCrypto Ed25519 nativo, IndexedDB real).
//
// Dos modos:
// - Por defecto ("e2e"): levanta el backend REAL (e2e/backend.mjs: uvicorn, base nueva,
//   modo desarrollo, ofertas demo) y el frontend COMPILADO servido con `vite preview`.
// - Humo ("smoke"), si hay E2E_SMOKE_URL: no levanta nada; prueba un despliegue ya
//   arriba (staging local con docker compose, o la URL en vivo en la Fase 9B).
//   Ver e2e/smoke.spec.ts.
const smokeUrl = process.env.E2E_SMOKE_URL;
const apiPort = process.env.E2E_API_PORT ?? "18100";
const webPort = process.env.E2E_WEB_PORT ?? "4173";
const webOrigin = `http://127.0.0.1:${webPort}`;
const apiOrigin = `http://127.0.0.1:${apiPort}`;

export default defineConfig({
  testDir: "e2e",
  // Cada prueba crea su propia persona (correo único); aun así el backend es uno solo y el
  // orden de los recorridos largos importa para leer los fallos: un worker.
  workers: 1,
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 120_000,
  expect: { timeout: 15_000 },
  reporter: process.env.CI ? [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]] : [["list"]],
  outputDir: "test-results",
  use: {
    ...devices["Desktop Chrome"],
    viewport: { width: 1400, height: 1000 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: smokeUrl
    ? [{ name: "smoke", testMatch: /smoke\.spec\.ts/, use: { baseURL: smokeUrl } }]
    : [{ name: "e2e", testIgnore: /smoke\.spec\.ts/, use: { baseURL: webOrigin } }],
  webServer: smokeUrl
    ? undefined
    : [
        {
          command: "node e2e/backend.mjs",
          url: `${apiOrigin}/health`,
          env: { E2E_API_PORT: apiPort, E2E_WEB_ORIGIN: webOrigin },
          reuseExistingServer: false,
          timeout: 60_000,
          stdout: "pipe",
          stderr: "pipe",
        },
        {
          // Build propio en e2e/.dist (no pisa frontend/dist, que usa el staging).
          command: `npx vite build --outDir e2e/.dist --emptyOutDir && npx vite preview --outDir e2e/.dist --host 127.0.0.1 --port ${webPort} --strictPort`,
          url: webOrigin,
          env: { VITE_API_BASE: apiOrigin },
          reuseExistingServer: false,
          timeout: 120_000,
        },
      ],
});
