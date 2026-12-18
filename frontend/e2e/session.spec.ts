import { expect, test } from "@playwright/test";
import { collectPageErrors, deviceCard, registerDevice, signInWithDevCode, signMandate, uniqueEmail } from "./helpers";

const API = `http://127.0.0.1:${process.env.E2E_API_PORT ?? "18100"}`;
const SESSION_EXPIRED = "Your session expired. Sign in again with a new email code.";

// La sesión vive solo en memoria (AuthProvider): recargar es volver a iniciar sesión.
test("reloading returns to sign-in without errors and without leaking the old session", async ({ page }) => {
  const errors = collectPageErrors(page);
  await page.goto("/");
  await signInWithDevCode(page, uniqueEmail("reload"));
  await registerDevice(page);
  await signMandate(page);
  await expect(page.getByRole("button", { name: "RUN AGENT" })).toBeVisible();

  await page.reload();
  await expect(page.getByRole("button", { name: "Send sign-in code" })).toBeVisible();
  await expect(page.locator(".app-nav")).toHaveCount(0);
  await expect(page.getByText(/^Signed in as /)).toHaveCount(0);
  // Recargar no es una caída de sesión: no hay aviso de expiración.
  await expect(page.getByText(SESSION_EXPIRED)).toHaveCount(0);
  expect(errors).toEqual([]);
});

// Expiración proactiva: al vencer el token, la UI suelta el mandato y vuelve al login con
// el aviso, sin esperar a que la persona pulse algo que ya no funcionaría. El reloj del
// navegador se adelanta con page.clock (sin esperas reales, R15).
test("an expired session drops the open mandate and shows the notice", async ({ page }) => {
  const errors = collectPageErrors(page);
  await page.clock.install();
  await page.goto("/");
  await signInWithDevCode(page, uniqueEmail("expiry"));
  await registerDevice(page);
  await signMandate(page);
  await expect(page.getByRole("button", { name: "RUN AGENT" })).toBeVisible();

  await page.clock.fastForward("02:00:00");
  await expect(page.getByText(SESSION_EXPIRED).first()).toBeVisible();
  await expect(page.getByRole("button", { name: "RUN AGENT" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Send sign-in code" })).toBeVisible();
  expect(errors).toEqual([]);
});

// Dos personas en el mismo navegador: la llave no extraíble se guarda por dueño. La segunda
// no ve ni puede firmar con la llave de la primera; tiene que registrar la suya.
test("a second person in the same browser neither sees nor uses the first person's key", async ({ page, request }) => {
  const errors = collectPageErrors(page);
  const first = uniqueEmail("first");
  const second = uniqueEmail("second");
  await page.goto("/");

  const firstSession = await signInWithDevCode(page, first);
  const firstKey = await registerDevice(page);

  await page.getByRole("button", { name: "Use another email" }).click();
  const secondSession = await signInWithDevCode(page, second);
  const card = deviceCard(page);
  await expect(card.getByRole("button", { name: "Register this device" })).toBeVisible();
  await expect(card.locator(".verify-chip")).not.toHaveText("REGISTERED");
  await expect(card.getByText(firstKey)).toHaveCount(0);
  // Sin llave propia no se puede avanzar a firmar.
  await expect(page.getByRole("button", { name: "Next →" })).toBeDisabled();

  const secondKey = await registerDevice(page);
  expect(secondKey).not.toBe(firstKey);
  await signMandate(page);
  await expect(page.getByRole("button", { name: "RUN AGENT" })).toBeVisible();

  // En el servidor, cada persona solo tiene su propia llave.
  const keysOf = async (token: string) => {
    const response = await request.get(`${API}/keys`, { headers: { Authorization: `Bearer ${token}` } });
    expect(response.status()).toBe(200);
    return ((await response.json()) as { keys: { key_id: string }[] }).keys.map((key) => key.key_id);
  };
  expect(await keysOf(firstSession.token)).toEqual([firstKey]);
  expect(await keysOf(secondSession.token)).toEqual([secondKey]);

  // Y la primera persona, al volver, encuentra SU llave en este navegador (no la de la segunda).
  await page.reload();
  await signInWithDevCode(page, first);
  await expect(deviceCard(page).locator(".verify-chip")).toHaveText("REGISTERED");
  await expect(deviceCard(page).getByText(`Key ID ${firstKey}.`, { exact: false })).toBeVisible();
  expect(errors).toEqual([]);
});
