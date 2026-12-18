# Fase 7 — Higiene final y retiro del teatro restante

Esta fase sacó del producto todo lo que simulaba en vez de hacer:

- **Fuera:** webhooks sin autenticación, un inbox que leía el Gmail del proyecto, un recibo con datos inventados, un mandato "semilla" sellado por el servidor, una segunda línea de verificación completa (la "estricta") con su catálogo de vuelos inventado, y un script de demo con "✅" fijos.
- **Unificado:** el idioma (la API ya responde en inglés y React no traduce con regex) y el logging (estructurado, con request id y sin datos personales).

Rama `fase-7-higiene`. Tests al cierre: **939 pytest + 243 Vitest**, CI verde. Decisiones aplicadas: P-06, P-07, P-08, P-11, P-12 y P-17 (esta última la resolvió René durante la fase).

| Commit | Paso |
|---|---|
| `c175c02` | 7.1 Webhooks, inbox y recibo |
| `1471d6a` | 7.2 Sin seed, demo real y legado fuera |
| `0fdb85b` | 7.3 Logging, idioma y limpieza |

## Hallazgos de seguridad corregidos

| Hallazgo | Paso | Test |
|---|---|---|
| `POST /webhooks/stripe` y `/webhooks/travel-provider` **no tenían autenticación**: cualquiera escribía eventos `settlement_completed` en el ledger, y el de viajes enviaba correos a la dirección que recibiera | 7.1 | `tests/test_internal_endpoints_auth.py::test_demo_routes_retired_in_7_1_are_gone` |
| El recibo metía la descripción de la oferta (texto del LLM) **sin escapar** en el HTML del correo | 7.1 | `tests/test_receipts.py::test_offer_text_is_escaped_in_the_html` |
| El recibo iba a `human.email`, un campo que manda el cliente **sin firmar**; ahora va al dueño verificado | 7.1 | `tests/test_receipts.py::test_an_agent_purchase_emails_the_verified_owner_with_the_real_data` |
| `GET /mandates` devolvía **todos los mandatos del sistema** a cualquier usuario autenticado, con `payment_token` ajenos | 7.2 | `tests/test_react_line_guarantees.py::test_listing_mandates_shows_only_your_own` |
| El resolvedor de disputas daba "compra verificada y aprobada" **a cargo del titular** para un intento **rechazado** | 7.2 | `tests/test_react_line_guarantees.py::test_a_purchase_that_was_never_approved_protects_the_cardholder` |
| `POST /mandates/{id}/reset` (P-17) renovaba un mandato agotado con solo una sesión, sin la firma del dispositivo | 7.2 | `tests/test_react_line_guarantees.py::test_the_mandate_reset_route_no_longer_exists` |
| El envío del OTP escribía el **email completo** en el log | 7.3 | `tests/test_hygiene.py::test_auth_flows_log_no_email_code_token_or_signature` |
| `GET /audit/verify` era anónimo y chocaba con `GET /audit/{mandate_id}` | 7.3 | `tests/test_hygiene.py::test_ledger_verification_needs_a_session_and_no_longer_collides` |

## Qué se retiró y qué lo reemplaza

| Retirado | Por qué | Lo que queda |
|---|---|---|
| Webhooks, `approve-exception`, inbox y `send-ticket` (P-06, P-07) | Teatro: pagos y aprobaciones simuladas, lectura del Gmail | Recibo como servicio interno disparado por la compra (`core/notifications.send_purchase_receipt`, plantilla Jinja2 con autoescape) |
| Recibo con PNR, vuelo "a 3 días", `mch_vuelaya`/`FLT-COR-130` fijos, "TOTAL PAID", "Fiscal receipt" | Datos inventados | Datos reales de la compra y aviso honesto: AgentBuyer todavía no mueve dinero |
| Línea estricta: `core/verify.py`, `engine/state.py`, `core/dispute.py`, `core/merchant.py`, `mandate/issue.py`, `mandate/adversarial_tests.py`, `/purchases/execute`, `/merchant/catalog`, `/merchant/flights` (P-08) | Segunda vía de verificación que ya no recibía mandatos | La línea del producto (`api/verify.py`). Sus garantías sin equivalente se portaron antes de borrarla: `tests/test_react_line_guarantees.py` |
| `aegis_core.py`, `mandate/intelligent_issuer.py`, token HMAC de consola (P-08) | Demos de consola fuera del flujo | `run_demo.py`: recorrido real que sale en verde o en rojo según la API |
| Seed `shared/seed_mandates.json` y `kind = system_seal` (P-11) | El servidor sellaba un mandato que nadie firmó | `scripts/bootstrap_demo.py` (solo `AUTH_DEV_MODE=true`); migración 0003: solo firmantes humanos en la base |
| `engine/llm_judge.py`, `sign_payload`/`verify_signature` | Código muerto en el producto | — (los tests que fabrican firmas legadas usan `tests/legacy_signing.py`) |
| ~120 regex de traducción en `presentation.ts` (P-12) | Cada texto nuevo del backend llegaba en español | El backend responde en inglés; `tests/test_hygiene.py::test_the_api_answers_in_english` lo vigila |

## Cambios de contrato (a propósito)

- **Rutas retiradas** (404/405): `/inbox/messages`, `/notifications/send-ticket`, `/purchases/{id}/approve-exception`, `/webhooks/*`, `/purchases/execute`, `/merchant/catalog`, `/merchant/flights` y `/mandates/{id}/reset`.
- **`GET /audit/verify` pasa a `GET /ledger/verify`**, y exige sesión.
- **`GET /mandates`** devuelve registros `{mandate, live_state}` solo del usuario (un admin ve todos). Un registro ilegible se omite y queda en el log, en vez de tumbar la lista.
- **Textos de la API, del ledger y de los logs en inglés.**
- **Respuestas:** toda respuesta trae `X-Request-ID`.
- **Ya no hay mandatos precargados.** `run_demo.py` y los tests crean mandatos firmados por el camino real.
- **React:**
  - "▶ START DEMO" en Mission Control vuelve al wizard, y el acto 1 firma un mandato **nuevo**.
  - "↻ RESET VIEW" pasa a ser "↻ CLEAR VIEW", que solo limpia la vista.
  - Los estados pausado y vencido se muestran como tales; antes aparecían como "LOADING".

## Límites conocidos

- **Presupuesto mensual sin declarante.** El mecanismo existe y está probado (almacén y engine), pero ningún mandato vivo puede declararlo: la spec firmada v1 no lo incluye (D-17). Hace falta una spec v2.
- **Historial en español.** Los eventos del ledger escritos antes del 7.3 siguen en español; el ledger es append-only y no se reescribe. No afecta a ninguna base desplegada, porque todavía no hay ninguna.
- **Sin ESLint todavía.** Las dependencias de los `useEffect` se revisaron a mano; la calidad estática con herramientas es el 8.2.
- **Recibo de aprobaciones humanas.** Un recibo solo sale de las compras del agente. Una escalación aprobada por la persona no envía recibo; queda como pendiente.

## Prueba de mutación

| Paso | Mutaciones | Resultado |
|---|---|---|
| 7.1 | 8 | Todas detectadas |
| 7.2 | 7 | Todas detectadas. Dos sobrevivieron al principio y revelaron tests débiles, que se corrigieron |
| 7.3 | 8 | Todas detectadas |

Los dos tests débiles del 7.2:

- El `CHECK` del tipo de firmante lo tapaba el `NOT NULL` de `key_id`.
- El caso en rojo de `run_demo.py` fallaba en un paso anterior al que debía probar.

## Verificación en navegador (Chromium headless, modo autónomo)

- **Rutas retiradas:** 404 en el servidor real. El recibo se renderiza en Chromium y el `<script>` de la oferta se ve como texto.
- **Botones de Mission Control:**
  - "CLEAR VIEW" no toca contadores.
  - "START DEMO" firma un mandato nuevo, y los actos 2 a 5 dan APPROVE, APPROVE, REJECT y REJECT.
  - El navegador no hace ninguna llamada a `/reset` ni a `/verify`.
- **UI sin español:** el escaneo del texto visible encontró dos avisos que el análisis estático no vio, más el título de Mission Control y `lang="es"`; todos corregidos.
- **Request id:** 18 de 18 respuestas traen `X-Request-ID`, y `/ledger/verify` anónimo responde 401.
- **Recorridos de siempre:** el flujo completo y la demo de 5 actos salen bien, sin errores de consola.
