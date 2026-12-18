import { expect, test } from "@playwright/test";
import {
  collectPageErrors,
  registerDevice,
  runAgentAndReadVerdict,
  signInWithDevCode,
  signMandate,
  uniqueEmail,
  verdict,
} from "./helpers";

const API = `http://127.0.0.1:${process.env.E2E_API_PORT ?? "18100"}`;

// Recorrido completo del plan (11.1) con Chromium real: login → registrar el dispositivo →
// firmar el mandato → compra aprobada → compra que supera el presupuesto mensual ESCALADA y
// aprobada por la persona (D-21) → oferta trampa atrapada → revocar → compra rechazada →
// cadena del ledger válida.
//
// La trampa (escenario "trap_offer", acto 4 de la demo) la RECHAZA el firewall semántico:
// un equivalente de efectivo (gift card) no se escala, se veta (diseño desde 4.2/5.3). La
// escalación con decisión humana se recorre con el presupuesto mensual, que es donde el
// producto la usa.
test("full journey: sign, buy, escalate over budget, catch the trap, revoke, blocked, ledger intact", async ({ page, request }) => {
  const errors = collectPageErrors(page);
  const email = uniqueEmail("journey");
  await page.goto("/");

  const session = await signInWithDevCode(page, email);
  const keyId = await registerDevice(page);
  expect(keyId).toMatch(/^key_/);
  await signMandate(page, { monthlyBudgetUsd: 200 });

  // Búsqueda: ofertas de demostración, rotuladas como tales (nunca se presentan como reales).
  await expect(page.locator(".empty-copy").first()).toContainText("demo flights");
  expect(await runAgentAndReadVerdict(page)).toBe("APPROVED");
  await expect(page.getByTestId("demo-notice")).toBeVisible();
  await expect(page.locator(".demo-badge").first()).toBeVisible();
  await expect(page.getByText("✓ Purchase recorded — see it in My purchases")).toBeVisible();

  // Segunda compra: no cabe en el presupuesto mensual → la persona decide (D-21).
  expect(await runAgentAndReadVerdict(page)).toBe("NEEDS APPROVAL");
  await expect(page.getByText("⚠ Escalated — nothing is approved silently. You decide:")).toBeVisible();
  await page.getByRole("button", { name: "✓ APPROVE" }).click();
  await expect(page.getByText("✅ You approved the purchase — recorded")).toBeVisible();
  await expect(verdict(page)).toHaveText("APPROVED");

  // Oferta trampa: la demo guiada pide al servidor el escenario "trap_offer" (acto 4).
  // START DEMO firma un mandato NUEVO en el asistente (P-17) y vuelve a Mission Control.
  await page.getByRole("button", { name: "▶ START DEMO" }).click();
  // Acto 1 (en el asistente): pausa para el presentador; → continúa.
  const playback = page.getByRole("complementary", { name: "Demo playback controls" });
  for (let attempt = 0; attempt < 120 && !(await playback.isVisible()); attempt += 1) {
    if (await page.getByText("Presenter pause — press Space or → to continue.").isVisible()) await page.keyboard.press("ArrowRight");
    await page.waitForTimeout(250);
  }
  // Actos 2–4 con los controles de reproducción. "Next act" está deshabilitado mientras un
  // acto ejecuta su acción real; la demo se PAUSA para que su avance automático (15 s) no
  // se adelante a la prueba (el cartel del acto se oculta solo y no sirve para sincronizar).
  const nextAct = playback.getByRole("button", { name: "Next act" });
  await expect(playback.getByText("Act 2 of 5")).toBeVisible();
  await expect(nextAct).toBeEnabled({ timeout: 60_000 });
  await playback.getByRole("button", { name: "Ⅱ" }).click();
  await expect(playback.getByRole("button", { name: "▶" })).toBeVisible();
  await nextAct.click();
  await expect(playback.getByText("Act 3 of 5")).toBeVisible();
  await expect(nextAct).toBeEnabled({ timeout: 60_000 });
  await nextAct.click();
  await expect(playback.getByText("Act 4 of 5")).toBeVisible();
  await expect(nextAct).toBeEnabled({ timeout: 60_000 });
  await page.getByRole("button", { name: "STOP DEMO" }).click();
  await expect(verdict(page)).toHaveText("REJECTED");
  await expect(page.locator(".check-fail").filter({ hasText: /cash equivalent/i }).first()).toBeVisible();

  // Revocar y volver a intentar: la compra se rechaza.
  await page.getByRole("button", { name: "REVOKE MANDATE" }).click();
  await expect(page.getByRole("button", { name: "MANDATE REVOKED" })).toBeVisible();
  expect(await runAgentAndReadVerdict(page)).toBe("REJECTED");

  // Auditoría: lo ocurrido queda registrado, sin etiquetas internas crudas.
  await page.getByRole("button", { name: "Audit", exact: true }).click();
  const audit = page.locator("main, body").first();
  await expect(audit).toContainText("Mandate revoked by the authorizing person.");
  await expect(audit).toContainText("Demo scenario 'trap_offer'");
  await expect(audit).not.toContainText("human_review");

  // La cadena del ledger verifica (GET /ledger/verify, con la sesión de esta persona).
  const ledger = await request.get(`${API}/ledger/verify`, { headers: { Authorization: `Bearer ${session.token}` } });
  expect(ledger.status()).toBe(200);
  const integrity = (await ledger.json()) as { valid: boolean; total_blocks: number };
  expect(integrity.valid).toBe(true);
  expect(integrity.total_blocks).toBeGreaterThan(5);

  expect(errors).toEqual([]);
});
