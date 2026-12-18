import { expect, type Locator, type Page } from "@playwright/test";

/** Correo único por prueba, en un dominio reservado (R13). */
export function uniqueEmail(label: string): string {
  return `e2e.${label}.${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}@example.com`;
}

/** Errores de consola y excepciones de la página: una prueba los afirma vacíos al final. */
export function collectPageErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(String(error)));
  return errors;
}

export type Session = { token: string; email: string };

/**
 * Login por código (modo desarrollo: el backend devuelve code_demo y la UI ofrece
 * "Use it"). Devuelve el token emitido, leído de la respuesta REAL de /auth/email/verify,
 * para consultar después la API como esa persona (p. ej. /ledger/verify).
 */
export async function signInWithDevCode(page: Page, email: string): Promise<Session> {
  // Los datos de contacto se piden una vez; al cambiar de correo ya están completos.
  const document = page.getByPlaceholder("ID or passport number");
  if (await document.isVisible()) {
    await document.fill("E2E-ID-0001");
    await page.getByPlaceholder("+00 000 000 0000").fill("+52 000 000 0000");
  }
  const emailInput = page.getByPlaceholder("you@example.com");
  await emailInput.fill(email);
  await page.getByRole("button", { name: "Send sign-in code" }).click();
  await page.getByRole("button", { name: "Use it" }).first().click();
  const verified = page.waitForResponse((response) => /\/auth\/email\/check$/.test(response.url()) && response.request().method() === "POST");
  await page.getByRole("button", { name: "Verify code" }).click();
  const response = await verified;
  expect(response.status()).toBe(200);
  const body = (await response.json()) as { access_token: string };
  await expect(page.getByText(`Signed in as ${email}`)).toBeVisible();
  return { token: body.access_token, email };
}

export function deviceCard(page: Page): Locator {
  return page.locator("section[aria-labelledby='device-key-title']");
}

/** Registra la llave Ed25519 no extraíble de este navegador (step-up con code_demo). */
export async function registerDevice(page: Page): Promise<string> {
  const card = deviceCard(page);
  await card.getByRole("button", { name: "Register this device" }).click();
  await card.getByRole("button", { name: "Use it" }).click();
  await card.getByRole("button", { name: "Confirm and register" }).click();
  await expect(card.locator(".verify-chip")).toHaveText("REGISTERED");
  const keyLine = await card.getByText(/^Key ID /).innerText();
  return keyLine.replace(/^Key ID /, "").split(".")[0];
}

/** Firma el mandato con los valores del asistente (y, si se pide, un presupuesto mensual). */
export async function signMandate(page: Page, options: { monthlyBudgetUsd?: number } = {}): Promise<void> {
  await page.getByRole("button", { name: "Next →" }).click();
  if (options.monthlyBudgetUsd !== undefined) {
    await page.getByLabel("Monthly budget in USD (optional)").fill(String(options.monthlyBudgetUsd));
  }
  await page.getByRole("button", { name: "Next →" }).click();
  await page.getByRole("button", { name: "SIGN & AUTHORIZE SATURDAY" }).click();
  await expect(page.locator(".app-nav")).toBeVisible({ timeout: 30_000 });
}

export function verdict(page: Page): Locator {
  return page.locator(".verification-panel .verdict");
}

/** Corre al agente y devuelve el veredicto que muestra el panel (ya no "VERIFYING"). */
export async function runAgentAndReadVerdict(page: Page): Promise<string> {
  await page.getByRole("button", { name: "RUN AGENT" }).click();
  await expect(verdict(page)).toHaveText(/^(APPROVED|REJECTED|NEEDS APPROVAL)$/, { timeout: 60_000 });
  return verdict(page).innerText();
}
