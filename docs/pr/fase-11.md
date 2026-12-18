# Fase 11 — E2E con Playwright

El flujo completo de AgentBuyer se prueba de punta a punta en un **Chromium real**, con
WebCrypto Ed25519 nativo e IndexedDB real. Corre contra el backend real (uvicorn sobre una base nueva) y el
frontend compilado. Además queda escrito el humo de navegador que se correrá **en vivo en la
Fase 9B**. Hoy el CI lo ejecuta contra el staging de docker compose en modo producción.

Rama `fase-11-e2e`. Tests al cierre: **1105 pytest + 279 Vitest + 4 E2E**, y el humo de navegador
(4 pruebas, una solo con buzón).

## Qué entra

- **`frontend/playwright.config.ts`**, con dos modos:
  - Por defecto (`npm run e2e`) levanta `frontend/e2e/backend.mjs` y el bundle con `vite preview`.
    `backend.mjs` arranca uvicorn con una base SQLite nueva en un directorio temporal, en modo
    desarrollo para recibir el código sin buzón, con ofertas demo rotuladas, sin OpenAI y sin heredar
    secretos ni `.env` de quien lo corre.
  - Con `E2E_SMOKE_URL` (`npm run e2e:smoke`) no levanta nada y prueba un despliegue que ya está arriba.
- **`e2e/flow.spec.ts`**: el recorrido completo, en este orden:
  1. Login.
  2. Registro del dispositivo con step-up.
  3. Firma del mandato con presupuesto mensual.
  4. Compra **aprobada**, con el aviso y los rótulos de demo.
  5. Segunda compra **escalada** por el presupuesto mensual y aprobada por la persona (D-21).
  6. Oferta trampa de la demo guiada, **rechazada** por el firewall por equivalente de efectivo.
  7. Revocación del mandato.
  8. Compra **rechazada**.
  9. Auditoría sin etiquetas crudas.
  10. `GET /ledger/verify` válido.
  11. Ningún error de consola.
- **`e2e/session.spec.ts`**:
  - Al recargar se vuelve al login sin sesión, sin aviso y sin errores.
  - Una sesión vencida suelta el mandato abierto y muestra el aviso. El reloj se adelanta con
    `page.clock`, sin esperas reales.
  - Dos personas en el mismo navegador: la segunda no ve ni usa la llave de la primera y registra
    la suya. En el servidor cada una tiene solo la propia, y la primera recupera la suya al volver.
- **`e2e/smoke.spec.ts`** (el humo para 9B):
  - Sin buzón es **de solo lectura**: no crea nada ni manda correos. Comprueba:
    - `/health` y la fuente de ofertas;
    - 401 anónimos;
    - CORS solo para el origen del frontend;
    - las cabeceras de seguridad de `nginx.conf`;
    - que el bundle apunte a este API;
    - el fallback de la SPA.
  - Con Mailpit hace además el flujo completo con el código que llega por correo, en modo producción.
- **CI**:
  - Job nuevo `e2e`, aparte, que no bloquea a los rápidos.
  - Paso nuevo en `docker-staging`: el humo de navegador contra el staging.
  - Si algo falla, el reporte y las trazas se suben como artefacto (`upload-artifact` fijado por SHA).
- **`docs/DEPLOY.md`**: sección 10 (humo de navegador), paso 4b del staging local y una línea en el
  checklist de producción.
- **`tests/test_deploy_config.py`**: toda acción de todo workflow debe estar fijada por SHA de commit, y
  el CI corre el E2E y el humo de navegador. Esto último está probado con mutaciones del workflow.

## Desvío del texto del plan (registrado en la bitácora)

El plan decía «oferta trampa **escalada**». Desde la 4.2/5.3 la trampa de la demo (una gift card,
equivalente de efectivo) la **rechaza** el firewall semántico. Así quedó verificado en navegador en la
4.2 y la 7.2. El E2E afirma el comportamiento real y cubre la escalación con decisión humana donde el
producto la usa: el presupuesto mensual (D-21).

## Verificación

- **Mutaciones del producto que el E2E detecta: 6/6.** Cada una rompe una garantía; entre paréntesis,
  cómo falló el E2E:
  - IndexedDB sin dueño, la llave queda compartida entre personas (el caso de dos personas falla);
  - sin expiración proactiva de la sesión;
  - ofertas demo sin rotular;
  - el firewall deja de ver el equivalente de efectivo;
  - revocar no frena la compra (el E2E ve APPROVED);
  - el presupuesto mensual no escala.

  Quitar **una sola** capa de la revocación (`api/verify.py`) sobrevive, porque la reserva atómica
  (`core/mandate_store.reserve_purchase`) vuelve a comprobar el estado. Es defensa en profundidad y el
  E2E afirma resultados, no capas. Con las dos capas quitadas, el E2E falla.
- **Estabilidad.** La primera versión del recorrido falló 1 de cada 3 corridas: la demo avanza sola a
  los 15 s y el cartel del acto se oculta a los 4,5 s. El E2E ahora pausa la demo y avanza con
  «Next act», que está deshabilitado mientras un acto ejecuta. Después: `--repeat-each 3` → 12/12.
- **Humo contra el staging local** (Windows 11, Docker Desktop):
  - Flujo completo con correo: 4/4.
  - Solo lectura: 3 pasan y el flujo completo se omite.
  - Falla, como debe, si se espera `web` cuando la fuente es `demo` y si el bundle apunta a otro API.
- `ruff`, `mypy`, ESLint, `tsc -b` (con el nuevo `tsconfig.e2e.json`) y build: limpios.

## Límites y pendientes

- El humo **en vivo** está escrito, pero se ejecuta en la 9B: no hay URL pública todavía.
- En vivo, el flujo completo con un buzón real sigue siendo `scripts/staging_smoke.py`. El humo de
  navegador en vivo es de solo lectura a propósito.
- El E2E de desarrollo usa `AUTH_DEV_MODE` para recibir el código. El login por correo de verdad en
  navegador lo cubre el humo contra el staging (CI) en modo producción.
- La trampa se alcanza por la demo guiada, que es el único camino de la UI. La búsqueda real con
  OpenAI no se prueba en el E2E: no hay llave, y un E2E no debe gastar.
