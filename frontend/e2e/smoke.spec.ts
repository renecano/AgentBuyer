import { expect, test, type APIRequestContext } from "@playwright/test";
import { collectPageErrors, deviceCard, runAgentAndReadVerdict, signMandate } from "./helpers";

// Humo de un despliegue YA ARRIBA (Fase 11; se ejecuta en vivo en la Fase 9B).
//
//   E2E_SMOKE_URL=https://app.tu-dominio E2E_SMOKE_API_URL=https://api.tu-dominio \
//   [E2E_SMOKE_EXPECT_SOURCE=web] [E2E_SMOKE_MAILPIT_URL=http://127.0.0.1:18025] \
//   npm run e2e:smoke
//
// Sin E2E_SMOKE_MAILPIT_URL el humo es de SOLO LECTURA: no inicia sesión, no pide códigos
// ni crea nada (no deja basura en producción ni manda correos). Con un capturador Mailpit
// (staging local con docker compose) recorre además el flujo completo con el código que
// llega por correo de verdad, en modo producción.
const API = (process.env.E2E_SMOKE_API_URL ?? "").replace(/\/+$/, "");
const WEB = (process.env.E2E_SMOKE_URL ?? "").replace(/\/+$/, "");
const EXPECT_SOURCE = process.env.E2E_SMOKE_EXPECT_SOURCE;
const MAILPIT = process.env.E2E_SMOKE_MAILPIT_URL?.replace(/\/+$/, "");

test.beforeAll(() => {
  if (!API) throw new Error("E2E_SMOKE_API_URL is required for the smoke (the API's public URL).");
});

test("the API is up and refuses anonymous access", async ({ request }) => {
  const health = await request.get(`${API}/health`);
  expect(health.status()).toBe(200);

  const source = await request.get(`${API}/agent/offer-source`);
  expect(source.status()).toBe(200);
  const { source: offerSource } = (await source.json()) as { source: string };
  expect(["web", "demo"]).toContain(offerSource);
  if (EXPECT_SOURCE) expect(offerSource).toBe(EXPECT_SOURCE);

  for (const path of ["/mandates", "/keys", "/ledger/verify", "/audit"]) {
    const response = await request.get(`${API}${path}`);
    expect(response.status(), `${path} without a session`).toBe(401);
  }
  // /verify es solo para servicios: sin credencial, nunca se evalúa una compra.
  const verify = await request.post(`${API}/verify`, { data: {} });
  expect(verify.status()).toBe(401);
});

test("CORS answers the web origin and nobody else", async ({ request }) => {
  const preflight = (origin: string) =>
    request.fetch(`${API}/auth/email/start`, {
      method: "OPTIONS",
      headers: { Origin: origin, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type" },
    });
  const allowed = await preflight(WEB);
  expect(allowed.headers()["access-control-allow-origin"]).toBe(WEB);
  const foreign = await preflight("https://attacker.example");
  expect(foreign.headers()["access-control-allow-origin"]).toBeUndefined();
});

test("the web app loads with its security headers, talks to this API and shows sign-in", async ({ page }) => {
  const errors = collectPageErrors(page);
  const scripts: Promise<string>[] = [];
  page.on("response", (response) => {
    if (response.request().resourceType() === "script" && response.ok()) scripts.push(response.text());
  });
  const document = await page.goto("/");
  expect(document?.status()).toBe(200);
  const headers = document?.headers() ?? {};
  // Las mismas cabeceras que deploy/staging/nginx.conf, en cualquier host (docs/DEPLOY.md).
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");

  await expect(page.getByRole("button", { name: "Send sign-in code" })).toBeVisible();
  // El bundle se compiló apuntando a ESTA API (VITE_API_BASE), no a localhost.
  const bundle = (await Promise.all(scripts)).join("\n");
  expect(bundle.includes(API), `the bundle must be built with VITE_API_BASE=${API}`).toBe(true);

  // Una ruta interna de la SPA no da 404 (fallback a index.html).
  const deep = await page.goto("/audit");
  expect(deep?.status()).toBe(200);
  expect(errors).toEqual([]);
});

// ── Flujo completo, solo con un capturador de correo (staging) ──

type MailpitMessage = { ID: string; Subject: string };

async function waitForMail(request: APIRequestContext, to: string, subject: string, seen: Set<string>): Promise<string> {
  for (let attempt = 0; attempt < 60; attempt += 1) {
    const search = await request.get(`${MAILPIT}/api/v1/search`, { params: { query: `to:"${to}"` } });
    const { messages } = (await search.json()) as { messages: MailpitMessage[] };
    const found = messages.find((message) => message.Subject === subject && !seen.has(message.ID));
    if (found) {
      seen.add(found.ID);
      const message = await request.get(`${MAILPIT}/api/v1/message/${found.ID}`);
      return ((await message.json()) as { Text: string }).Text;
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error(`No "${subject}" email reached ${to}.`);
}

function sixDigitCode(text: string): string {
  const match = /\b(\d{6})\b/.exec(text);
  if (!match) throw new Error("The email has no six-digit code.");
  return match[1];
}

test("full flow with the code that arrives by email (staging with a mail catcher)", async ({ page, request }) => {
  test.skip(!MAILPIT, "Read-only smoke: set E2E_SMOKE_MAILPIT_URL to run the full flow against a mail catcher.");
  const errors = collectPageErrors(page);
  const email = `smoke.${Date.now().toString(36)}@example.com`;
  const seen = new Set<string>();
  await page.goto("/");

  await page.getByPlaceholder("ID or passport number").fill("SMOKE-ID-0001");
  await page.getByPlaceholder("+00 000 000 0000").fill("+52 000 000 0000");
  await page.getByPlaceholder("you@example.com").fill(email);
  await page.getByRole("button", { name: "Send sign-in code" }).click();
  const login = await waitForMail(request, email, "Your Aegis verification code", seen);
  // Producción: el código solo viaja por correo; la UI no lo ofrece.
  await expect(page.getByRole("button", { name: "Use it" })).toHaveCount(0);
  await page.getByLabel("Sign-in code").fill(sixDigitCode(login));
  await page.getByRole("button", { name: "Verify code" }).click();
  await expect(page.getByText(`Signed in as ${email}`)).toBeVisible();

  const card = deviceCard(page);
  await card.getByRole("button", { name: "Register this device" }).click();
  const stepUp = await waitForMail(request, email, "Confirm a new security key", seen);
  await card.getByLabel("Device confirmation code").fill(sixDigitCode(stepUp));
  await card.getByRole("button", { name: "Confirm and register" }).click();
  await expect(card.locator(".verify-chip")).toHaveText("REGISTERED");

  await signMandate(page);
  expect(await runAgentAndReadVerdict(page)).toBe("APPROVED");
  const receipt = await waitForMail(request, email, "Purchase authorized under your permission", seen);
  if (EXPECT_SOURCE === "demo") {
    await expect(page.getByTestId("demo-notice")).toBeVisible();
    expect(receipt).toContain("DEMO OFFER");
  }

  await page.getByRole("button", { name: "REVOKE MANDATE" }).click();
  await expect(page.getByRole("button", { name: "MANDATE REVOKED" })).toBeVisible();
  expect(await runAgentAndReadVerdict(page)).toBe("REJECTED");
  expect(errors).toEqual([]);
});
