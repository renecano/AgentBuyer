# Fase 9A — Preparación del despliegue sin cuentas

AgentBuyer queda listo para desplegarse en cuanto haya cuentas. Ya existe una imagen de
producción del backend, que el CI construye y prueba en modo producción en cada PR. El
ensayo de producción corre en local con el correo de verdad. Las piezas que faltaban
para operar en serio ya están: el tope global de gasto, la llave persistente del agente
y un modo sin OpenAI que nunca presenta una demo como búsqueda real. El despliegue en
vivo es la Fase 9B y depende de cuentas que el proyecto aún no tiene.

Rama `fase-9a-preparacion`, PR #27. Tests al cierre: **1079 pytest (cobertura 90,03 %) + 279 Vitest**. CI verde en sus siete tareas, incluida la nueva `docker-staging`. Decisiones aplicadas: P-16 (20 corridas por usuario y día; tope global de 200 por día, configurable), D-21 y D-22.

| Commit | Paso |
|---|---|
| `fa1a84a` | 9A Preparación de producción sin cuentas |
| `7fcb495` | 9A Arreglo del CI: humo en proceso (cobertura) y cliente del humo en el job de Docker |

## Qué entra

- **Imagen del backend** (`Dockerfile`):
  - Multi-stage, sobre `python:3.13-slim` fijada por digest.
  - Corre como uid 10001; el sistema de archivos es de solo lectura salvo `/data`.
  - Healthcheck sobre `/health`.
  - Al arrancar migra la base y verifica el ledger. Si falta un secreto obligatorio, no arranca.
- **Staging local** (`deploy/staging/docker-compose.yml`):
  - La API en modo producción, nginx sirviendo `frontend/dist` y Mailpit como capturador SMTP.
  - Secretos generados en la sesión de quien lo corre, nunca en archivos.
  - Puertos solo en loopback.
- **Humo de caja negra** (`scripts/staging_smoke.py`). Recorre, en este orden:
  1. Login con el código recibido por correo.
  2. Registro del dispositivo con step-up por correo y prueba de posesión.
  3. Mandato v2 firmado; uno alterado se rechaza.
  4. Compra.
  5. Recibo por correo.
  6. Frontera de `/verify`.
  7. Revocar y comprobar el bloqueo.
  8. Verificación del ledger.

  Corre en tres sitios: en el CI contra la imagen, en pytest en proceso y en 9B contra el despliegue real.
- **Tope global (P-16)** en `/agent/run`. El tope de todas las cuentas y la cuota del usuario se deciden en una sola transacción; al agotarse responde 429 con `Retry-After`, y el mensaje dice cuál de los dos límites se acabó.
- **Llave del agente persistente** (`AGENT_SIGNING_KEY`): obligatoria fuera de desarrollo. Se genera con `scripts/generate_agent_key.py` y se rota según `docs/DEPLOY.md`.
- **Modo sin OpenAI** (`OFFER_SOURCE`). Las ofertas de demostración van rotuladas en la UI, en la corrida, en el ledger (`offer_source`) y en el recibo. Con llave, la búsqueda es real.
- **`SMTP_SECURITY`**: `ssl`, `starttls` o `none`. `none` solo se acepta hacia un capturador local.
- **`docs/DEPLOY.md`**, agnóstico de proveedor: variables, secretos, disco, CORS, rotación, checklist, opciones de host, DNS y staging local.

## Hallazgos corregidos

| Hallazgo | Test |
|---|---|
| La llave del agente cambiaba en cada reinicio. Además, el servidor creaba una llave para cualquier `agent_id` que nombrara un mandato y firmaba como ese agente | `tests/test_fase9a.py::test_outside_dev_the_server_only_signs_as_its_own_agent`, `::test_a_mandate_for_another_agent_gets_409_and_spends_no_quota` |
| Sin un tope global, muchas cuentas juntas podían sumar un gasto ilimitado en OpenAI | `tests/test_fase9a.py::test_global_cap_stops_every_user_with_a_clear_429` y siguientes |
| Sin `OPENAI_API_KEY`, la demo no tenía ofertas, y la UI prometía "real flights on the web" aunque no fuera a buscar | `tests/test_fase9a.py::test_demo_run_is_labeled_in_the_run_the_ledger_and_the_receipt`; `presentation.test.ts` |
| SMTP solo admitía TLS implícito (465), y la mayoría de los proveedores transaccionales usan STARTTLS (587) | `tests/test_fase9a.py::test_plaintext_capture_never_logs_in_and_starttls_upgrades_before_login` |
| El panel de verificación mostraba la regla cruda `human_review` | `presentation.test.ts` ("labels the human review check…") |
| El backend respondía "Agente autorizado." en español (R14) | `tests/test_fase9a.py::test_every_check_detail_is_in_english` |
| `displayName` ponía en mayúscula inicial cada palabra de las frases que empiezan con un id ("Vuelaya Matches The Offer'S Domain") | `presentation.test.ts` ("title-cases only whole ids…") |
| El aviso de compra decía "Payment approved", pero AgentBuyer no mueve dinero (R12). Ahora dice "Purchase authorized" | Verificado en el navegador |

## Evidencia

**Mutaciones: 19/19 detectadas** (15 Python y 4 TypeScript):
- transacciones separadas para las dos cuotas, tope global ausente y global sin devolver;
- llave efímera fuera de dev y arranque sin llave;
- `auto` resuelto siempre a `web`; ledger, corrida y recibo sin el rótulo demo;
- `web` sin llave y SMTP en claro hacia cualquier host; STARTTLS sin TLS;
- detalle en español y bandera demo perdida en una escalación;
- copy, etiqueta y `displayName` en la UI.

**Staging local** (Windows 11, Docker Desktop 29.1.3 ya instalado, que se arrancó y no se instaló; 8 CPU, 4 GB para Docker):
- `up --build --wait` tarda 42 s.
- El humo pasa 10/10. El primer `/health` tarda unos 2 s por la resolución de `localhost` en Windows; con `127.0.0.1` el retraso desaparece.
- Tras un reinicio, los datos persisten (8 eventos, cadena verificada).
- La imagen no arranca sin `JWT_SECRET`, sin `AGENT_SIGNING_KEY`, con `OFFER_SOURCE=web` sin llave, ni con SMTP en claro hacia un host público.
- La imagen pesa 308 MB.

**Navegador** (Chromium contra el staging):
1. Login con el código leído del capturador. No hay botón "Use it": no existe `code_demo`.
2. Dispositivo registrado con el código de step-up que llegó por correo.
3. Mandato firmado. La compra sale APPROVED con el aviso "Demo mode" y el rótulo "Demo offer" en las 3 ofertas.
4. El recibo "DEMO OFFER" llega al capturador.
5. Revocar → REJECTED.
6. Audit sin `human_review` ni textos en español. Sin errores de consola.

**Réplica limpia del CI** (`git archive` + venv nuevo de Python 3.13):
- pip check, ruff, format y mypy limpios.
- 1079 pytest con 90,03 % de cobertura.
- `npm ci`, lint y build sin errores; 279 Vitest con cobertura.
- pip-audit y npm audit limpios.

## Límites y decisiones propias

- **Sin Node en ninguna imagen.** La imagen de `node:24-slim` tenía 9 días, y eso viola la regla de 14. El frontend se compila fuera (en el CI con `setup-node`) y se sirve como estático, que es además como se despliega en producción.
- **Sin el agente de prueba `agt_test`.** Fuera de desarrollo el servidor solo firma como `agt_saturday`, el agente que nombra el wizard. Cinco tests de integración usaban `agt_test` y ahora usan el agente de la plataforma: fue un cambio de fixtures, no de aserciones.
- **La suite sigue en el camino web, con la red simulada.** Solo la decisión de la fuente de ofertas "cree" que hay llave; el firewall semántico ve la configuración real, sin llave. Los dos caminos tienen tests propios.
- **Ofertas demo deterministas.** Salen de los comercios del mandato, con precios relativos a su límite (78 %, 90 % y 115 %), en dólares enteros y en dominios `*.example`. Pasan por las mismas reglas (firma, `/verify`, presupuesto): una demo no tiene atajos.
- **Lo no verificado aquí:**
  - un SMTP real con STARTTLS (está probado con un doble);
  - el despliegue en un host;
  - el comportamiento con `OFFER_SOURCE=web` y una llave real (sin llave de OpenAI).

  Las tres cosas quedan para 9B.
