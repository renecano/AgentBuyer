# Fase 8 — Dependencias, CI, calidad estática y mandato firmado v2

Esta fase dejó el proyecto sobre dependencias vigentes y sin vulnerabilidades conocidas, con un CI que revisa estilo, tipos, cobertura y la cadena de suministro. Además, cerró la decisión P-18: el presupuesto mensual ahora se firma.

- **Dependencias:** Vite 8, Vitest 5, Starlette 1.x y PyJWT 2.15. `npm audit` y `pip-audit` quedan en cero. Python se prueba en 3.13 y 3.14, Node en 24 y 26.
- **Calidad estática:** ruff (con las reglas de bandit), mypy gradual con módulos estrictos, ESLint con las reglas de hooks de React, y umbrales de cobertura en los dos lados.
- **Mandato firmado v2 (P-18):** la persona puede firmar un presupuesto mensual. v1 sigue verificando. Una escalación aprobada por la persona envía recibo, igual que una compra aprobada sola.

Rama `fase-8-infra`, PR #6. Tests al cierre: **1017 pytest + 275 Vitest**, CI verde en las seis tareas. Decisiones aplicadas: P-18, resuelta por René el 18 dic 2026.

| Commit | Paso |
|---|---|
| `1e3c3dc` | 8.1 Dependencias y CI modernos |
| `47b2745` | 8.2 Calidad estática y cadena de suministro |
| `eacaa60` | 8.2 Arreglo del CI (`run_demo.py` ejecutable) |
| `45d3c0d` | 8.3 Mandato firmado v2 con presupuesto mensual; recibo de escalación |

## Hallazgos corregidos

| Hallazgo | Paso | Test |
|---|---|---|
| 16 vulnerabilidades conocidas en 4 paquetes Python, entre ellas 10 de Starlette 0.52 y una de PyJWT, la librería de los tokens de sesión | 8.1 | Job `dependency audit` (`pip-audit`) |
| 8 vulnerabilidades npm, 3 de ellas críticas (tinypool, que llegaba por Vitest 3) | 8.1 | Job `dependency audit` (`npm audit`) |
| `/verify` podía llegar al firewall y a la reserva con un APPROVE sin monto válido. Ahora rechaza antes, y cada paso vuelve a rechazar por su cuenta | 8.2 | `tests/test_integration_verify.py::test_an_engine_approve_without_a_valid_amount_is_rejected_before_buying` |
| `price_below` comparaba contra un límite inválido | 8.2 | `engine/tests/test_evaluator.py::test_price_below_with_an_invalid_limit_never_passes` |
| Jinja se configuraba con autoescape implícito. Ahora es explícito, y un test fija que el texto plano no se escapa | 8.2 | `tests/test_receipts.py` |
| El transporte HTTP de la demo aceptaba cualquier esquema antes de `urlopen` | 8.2 | `tests/test_demo_scripts.py` |
| Cargas de React que actualizaban estado después de desmontar o de cambiar de cuenta: una respuesta tardía de la cuenta A podía pisar la de B | 8.2 | ESLint (`react-hooks`), verificado en el navegador |
| El presupuesto mensual existía en el engine, pero ningún mandato firmado podía declararlo | 8.3 | `tests/test_mandate_v2.py` |
| Una escalación aprobada por la persona no enviaba recibo | 8.3 | `tests/test_receipts.py::test_an_approved_escalation_emails_the_owner_with_the_real_data` |

## Mandato firmado v2 (P-18)

- **Spec:** `agentbuyer:mandate:v2`, en Python (`mandate/mandate_message.py`) y TS (`frontend/src/lib/mandateMessage.ts`).
  - Es v1 más `constraints.monthly_budget`, que es opcional y se escribe como `max_amount_per_purchase` (número o texto decimal).
  - Se firma como `monthly_budget_cents`, un entero mayor que 0 en la moneda del mandato.
  - `null` y `0` se rechazan: para no tener presupuesto, se omite el campo.
  - D-17 sigue en ambas versiones, así que un v1 que declara presupuesto se rechaza con 422.
- **Vectores:** `shared/mandate_signing_vectors_v2.json` trae 5 vectores y 11 inválidos, firmados con la llave del RFC 8032. Los leen pytest y Vitest, y los dos lados producen los mismos bytes y las mismas firmas. Un v2 sin presupuesto es, byte a byte, el v1 con otro `purpose`.
- **Versiones:**
  - El `purpose` va dentro de los bytes firmados y también en el cuerpo de `POST /mandates`. Sin `purpose`, el mandato es v1.
  - El documento guardado conserva el `purpose`. Uno guardado antes del 8.3, que no lo tiene, se lee como v1 y verifica sin migrar.
  - Una firma v1 nunca verifica como v2, ni al revés: ni al crear ni en `/verify`.
- **Presupuesto agotado:** la compra siguiente no se aprueba sola y no consume nada. El veredicto es **ESCALATE**: decide la persona. Es la semántica del 5.2 para todo límite del engine, y hay un test de que la persona puede aprobar por encima del presupuesto a propósito. En el navegador, la persona la rechaza y queda REJECTED.
- **Mes:** es el mes calendario UTC, el mismo que ya aplicaba el engine. Las pruebas usan un reloj inyectado, sin esperas, y cubren el mismo mes hasta su último segundo y el cambio al mes siguiente.
- **Recibo de escalación:**
  - Al escalar, `/verify` guarda en el evento del ledger los datos del recibo: comercio, nombre, moneda, descripción y URL de la oferta. El agente ahora firma `merchant_name` dentro del intento.
  - Al aprobar, `approve_escalation` envía el recibo al **dueño verificado** después de la transacción. Si el SMTP falla, la decisión no se deshace.
  - El recibo dice que lo aprobó la persona: "you approved this purchase when Saturday asked for your review".
  - Una escalación registrada antes del 8.3 no tiene esos datos: se aprueba, pero no se inventa un recibo.

## Cambios de contrato (a propósito)

- **`POST /mandates`** acepta `purpose` (v1 o v2). El wizard firma v2 siempre.
- **`GET /mandates` y `GET /mandates/{id}`** traen `month_usage: {month, uses, spent_cents}`, lo que se usó y gastó en el mes UTC en curso. Es lo que el engine compara con el presupuesto.
- **React:**
  - El wizard ofrece "Monthly budget (optional)", vacío por defecto. La confirmación dice el presupuesto o "with no monthly budget".
  - Mission Control tiene la casilla "THIS MONTH (UTC)", con "$240 of $240" o "$120 · no budget".
  - My purchases tiene la casilla "SPENT THIS MONTH (UTC)".
- **Recibo:** misma plantilla y otra frase cuando la compra la aprobó la persona.
- **CI:** seis tareas: `ruff + mypy`, pytest con cobertura en 3.13 y 3.14, frontend (lint, build y cobertura) en Node 24 y 26, y `dependency audit`. Las actions van fijadas por SHA y Dependabot está configurado.

## Límites conocidos

- **Componentes React sin tests unitarios.** Están al 0 % de cobertura. Los cubren las verificaciones en el navegador y, desde la Fase 11, el E2E. Los umbrales de Vitest son la cobertura real medida, redondeada hacia abajo.
- **`scripts/verify_ledger.py` aparece al 0 %:** corre como subproceso y la cobertura no lo ve.
- **Node 26 solo se verifica en el CI.** En local hay Node 24.
- **El badge de Python del README dice 3.13.** El README se reescribe en la Fase 12.
- **Escalaciones anteriores al 8.3 sin recibo.** No hay ninguna base desplegada todavía, así que no afecta a datos reales.
- **Etiqueta `human_review`.** Tras una decisión humana, el panel de verificación muestra el nombre crudo de la regla. El problema ya existía antes de la fase y queda anotado como pendiente.

## Prueba de mutación

| Paso | Mutaciones | Resultado |
|---|---|---|
| 8.1 | DeprecationWarning tratada como error | Detectada |
| 8.2 | ESLint (setState en un efecto), ruff (default mutable), mypy (`TypeGuard[str]`), umbrales de cobertura (pytest y Vitest), autoescape, esquema http(s), guarda de monto y de `price_below` | Todas detectadas. La de autoescape `default=True` sobrevivía al principio, y se agregó el test que la mata |
| 8.3 | 15 en Python y 5 en TS | Todas detectadas |

Las 15 mutaciones de Python del 8.3:

- v2 acepta el presupuesto sin firmarlo, v1 acepta presupuesto, la reconstrucción ignora el presupuesto guardado, presupuesto 0 aceptado.
- Un mandato sin `purpose` se lee como v2, el alta ignora el `purpose` del cuerpo, el payload firma siempre v1, cualquier `purpose` vale, el `purpose` no se guarda.
- Sin recibo, recibo que dice "lo aprobó Saturday", escalación sin datos de recibo, recibo enviado a `human.email`.
- Engine sin presupuesto, `month_usage` de por vida en lugar del mes.

Las 5 de TS: firma siempre v1, presupuesto aceptado sin firmar, v1 con presupuesto, el wizard firma v1, el cuerpo no declara la versión.

## Verificación en navegador (Chromium headless, modo autónomo)

- **8.1:** el dev server de Vite 8 y el bundle de producción (`vite preview`). El flujo completo funciona. En la demo de 5 actos, los actos 2 a 5 dan APPROVE, APPROVE, REJECT y REJECT. La UI no tiene textos en español, 18 de 18 respuestas traen `X-Request-ID`, y no hay errores de consola.
- **8.2:**
  - REFRESH de My purchases y de Audit funciona.
  - Un 401 muestra el aviso y el wizard vuelve al paso 1.
  - Otra cuenta en el mismo navegador ve su llave en REQUIRED y no ve el mandato de la primera.
  - Los carteles de la demo aparecen, y el del acto se oculta solo a los ~4,4 s.
- **8.3:**
  - Se firma un v2 con presupuesto de 240 y el cuerpo lleva `purpose` v2 y `monthly_budget: "240"`.
  - Mission Control muestra "$0 of $240". Con dos compras APPROVED pasa a "$120 of $240" y luego a "$240 of $240".
  - La tercera compra da NEEDS APPROVAL, con el check "Monthly budget" en rojo: "240 spent + 120 exceeds the monthly budget of 240". La persona la rechaza (DECLINE) y queda REJECTED.
  - My purchases muestra "$240 of $240". No hay textos en español ni errores de consola.
  - Los recorridos del 7.2 y del 8.2 siguen saliendo bien.

## CI replicado en limpio

Desde `git archive HEAD`, en un venv nuevo de Python 3.13 con `requirements-dev.txt`: `pip check`, ruff, `ruff format --check`, mypy y pytest con cobertura (umbral de 89 %). Después, `npm ci`, lint, build y Vitest con cobertura. Por último, `pip-audit` y `npm audit`. Los resultados están en la bitácora del cierre (`docs/PLAN.md`, sección 18).
