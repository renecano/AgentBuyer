# AgentBuyer — Plan maestro hasta v1.0

> Documento de trabajo. Lo diseñó Claude (chat) con René; cada paso es **un prompt** que René pega en Claude Code.
> Estado tomado del repo el **16 nov 2026**. Si algo de aquí no coincide con el repo real, manda el repo: Claude Code se detiene y lo reporta (regla R2).

---

## 0. Cómo se usa este plan

Cada paso sigue el mismo ciclo:

1. **Decisiones primero.** Si el paso dice `⛔ requiere P-xx`, René decide esa pregunta (sección 4) antes de pegar el prompt y escribe la respuesta en el prompt donde dice `DECISIÓN:`.
2. **René pega el prompt** en Claude Code. Todos los prompts empiezan pidiendo leer este archivo, así que las reglas de la sección 2 aplican siempre aunque el prompt no las repita.
3. **Claude Code trabaja y hace commit** (nunca push).
4. **René verifica** lo que diga la casilla "Verificación de René" (normalmente el navegador) y hace `git push`.
5. **René pega el reporte en el chat**; Claude lo revisa antes de soltar el siguiente paso. Si el reporte trae una decisión nueva o una desviación, se resuelve ahí.

Un paso no se considera hecho hasta que cumple su **Definición de terminado** y el CI está verde.

### 0b. Modo autónomo (vigente desde el 16 nov 2026, paso 3.4 en adelante)

René pidió que Claude Code ejecute el plan completo por su cuenta: hacer los chequeos que antes hacía René, hacer push y seguir con el siguiente paso. Mientras este modo esté vigente, **sustituye** el ciclo de arriba:

1. **Ejecuta los pasos en el orden de la sección 5**, empezando por el primero que no aparezca como hecho en la bitácora (sección 18).
2. **Decisiones:** donde un prompt diga `DECISIÓN: <...>`, usa la resolución de la sección 4 ("Resoluciones vigentes"). Si una situación no la cubre ninguna decisión ni regla, **alto** (ver 0c).
3. **Verificación del navegador:** la casilla "Verificación de René" la ejecuta Claude Code con un navegador real sin interfaz (Playwright + Chromium; instálalo si falta). Levanta backend (`AUTH_DEV_MODE=true`, base temporal) y frontend, recorre los pasos de la casilla y reporta qué hizo y qué vio. Estos guiones de verificación viven fuera del repo (scratchpad) hasta la Fase 11, que formaliza la suite E2E en CI. Lo que exige a una persona (abrir un correo real, el teléfono) se marca como "no verificable sin René".
4. **Commit y push:** al terminar cada paso, con suite y build en verde, commit y `git push` de la rama. Después confirma el estado del CI de ese commit en GitHub (API pública `https://api.github.com/repos/renecano/AgentBuyer/actions/runs?branch=<rama>` o `gh` si existe). CI rojo → arréglalo antes de seguir; si no puedes reproducir el fallo, replica el CI en un entorno limpio (venv Python 3.13 + `pip install -r requirements-dev.txt` + `npm ci`).
5. **Cierre de fase:** replica el CI en entorno limpio, `git merge --no-ff` de la rama a `main` con un mensaje que resuma la fase, push de `main`, confirma CI verde en `main`, y borra la rama local y remota. La siguiente fase sale de `main` actualizado con la rama que indica el plan.
6. **Bitácora:** al terminar cada paso añade una entrada a la sección 18 (fecha, paso, commit, conteos de tests, verificación del navegador, decisiones propias, pendientes) dentro del mismo commit. Es lo que permite retomar en otra sesión.
7. **Reporte a René:** al final de cada fase, y siempre que te detengas, deja un resumen en el formato R10.

### 0c. Condiciones de ALTO (te detienes y esperas a René)

- Hace falta una cuenta, credencial, pago o acción fuera del repo: crear servicios de despliegue, dominios, SMTP real, llaves de OpenAI con gasto, secretos de producción (P-13, P-16 en la parte de cuentas).
- Licencia del código coescrito (P-14): no apliques licencia hasta que René confirme con el equipo original.
- El CI sigue rojo después de dos intentos de arreglo razonados.
- Una decisión de producto que el plan no cubre, o que contradice una D-xx.
- La auditoría de cierre (13.1) encuentra algo crítico o alto abierto.
- Llegar a 9B (despliegue en vivo, requiere cuentas) y antes del tag `v1.0.0` (D-22).
- Cualquier acción irreversible fuera de lo descrito.

**Prohibido siempre:** `git push --force`, reescribir historia publicada, borrar `main`, cambiar configuración del repo en GitHub, commitear secretos o `.env`.

---

## 1. Dónde estamos

> Actualizado en modo autónomo (16 nov 2026). El detalle paso a paso está en la bitácora (sección 18).

| | |
|---|---|
| Rama activa | `fix-busqueda-sin-cuota` |
| `main` | `a8861ce` — Fase 11 (PR #31), CI verde |
| Tests | 1103 pytest + 279 Vitest + 4 E2E (Playwright) + humo de navegador de 4 |

**Hecho:**

- **Fase 1 — Cimiento** y **Fase 2 — Autenticación y autorización** (ver historial de `main`).
- **Fase 3 — Firma del humano** (merge `06df819`, resumen en `docs/pr/fase-3.md`): el titular firma cada mandato en su dispositivo con una llave Ed25519 no extraíble registrada con prueba de posesión; el servidor ya no firma por nadie; revocar una llave deja sin efecto lo firmado (P-01 a); `POST /mandates/create` y `POST /adversarial/run` retirados.
- **Fase 4:** 4.1 — `/agent/run`, `GET /audit`, `/disputes/file`, `GET /disputes` exigen sesión y propiedad (P-04); cuota por usuario en `/agent/run`; `/audit/reset` solo como utilidad de desarrollo (P-05). 4.2 — `/verify` solo para servicios (P-03) con anti-replay, firma del agente y moneda; la demo usa escenarios de `/agent/run` que nunca compran.
- **Fase 5 — Motor de decisión** (merge `0f85984`, resumen en `docs/pr/fase-5.md`): dinero en centavos enteros con moneda; reglas del engine sin huecos (REJECT ante defectos duros, igualdad exacta, gramática fail-closed); verificar y consumir es atómico; presupuesto mensual; un solo cliente LLM con modelo verificado, presupuesto por request y fail-closed; comercio por dominio de la oferta.
- **Fase 6 — Persistencia** (merge `14ed22b`, resumen en `docs/pr/fase-6.md`): SQLite + Alembic; invariantes en la base; ledger append-only en la base con cabeza y verificación al arrancar; anti-replay durable con intentos fechados; decisiones humanas atómicas.
- **Fase 7 — Higiene** (merge `d3aa6dc`, resumen en `docs/pr/fase-7.md`): fuera webhooks, inbox, seed, `system_seal`, la línea estricta y `/mandates/{id}/reset`; recibo real con plantilla segura; demo de punta a punta real; logging con request id y sin PII; API y UI en inglés.
- **Fase 8 — Dependencias, CI y calidad estática** (resumen en `docs/pr/fase-8.md`): Vite 8, Vitest 5, Starlette 1.x, PyJWT 2.15 y audits en cero; CI con ruff, mypy, ESLint, cobertura con umbral, pip-audit, npm audit, actions fijadas por SHA y Dependabot; matriz Python 3.13/3.14 y Node 24/26. P-18: mandato firmado v2 con presupuesto mensual (v1 sigue verificando) y recibo al aprobar una escalación.

**Lo que sigue abierto, comprobado en el repo:**

- OTP, challenges y rate limits en memoria por P-10 (enganche a Redis documentado). La llave del agente es persistente desde el 9A (`AGENT_SIGNING_KEY`).
- README y `docs/` describen el proyecto del hackathon; no hay `LICENSE` (Fase 12, P-14).

---

## 2. Reglas transversales (aplican a TODOS los prompts)

- **R1 — Alcance.** Solo lo que pide el paso. Si encuentras algo roto fuera de alcance, repórtalo; no lo arregles.
- **R2 — Estado real primero.** Antes de tocar nada confirma rama, árbol limpio y los supuestos del prompt (archivos, rutas, números de línea). Si algo difiere, **detente y reporta** antes de improvisar.
- **R3 — Fail-closed.** Ante duda, error, dato faltante o excepción: rechazar. Nunca una degradación silenciosa a otro algoritmo, otro camino o un valor por defecto permisivo.
- **R4 — Nunca debilitar un test para que pase.** Un test solo cambia si el contrato cambia a propósito; en ese caso explica qué cambió y por qué. Si un test pasaba "por la razón equivocada" (verde sin ejercer nada), arréglalo y repórtalo.
- **R5 — Prueba de mutación.** Por cada garantía nueva, rómpela a propósito y confirma que al menos un test falla. Reporta qué rompiste y qué lo detectó. Restaura el código después.
- **R6 — Contrato de React.** `tests/test_frontend_contract.py` en verde, salvo cambio de contrato deliberado y declarado en el prompt.
- **R7 — Suite completa al final.** Backend `python -m pytest -q`; frontend `npm run build` y `npm test` (en `frontend/`). Reporta conteos antes y después.
- **R8 — Dependencias.** Solo las necesarias; Python fijado con `==` en `requirements*.txt`; npm con `package-lock.json` commiteado. Justifica cada dependencia nueva. Instalar lo que el proyecto necesita está permitido.
- **R9 — Commit y push.** Al terminar, un commit con el mensaje que da el prompt. En modo autónomo (0b) también `git push` de la rama y comprobación del CI; fuera de ese modo, sin push.
- **R10 — Formato del reporte.** (1) qué cambió, por archivo; (2) conteos de tests antes/después; (3) decisiones que tomaste por tu cuenta y por qué; (4) lo que NO pudiste verificar; (5) pendientes que descubriste; (6) qué debe verificar René en el navegador.
- **R11 — Pruebas pesadas al final.** Playwright, benchmarks y cargas largas solo en las Fases 10–11.
- **R12 — Honestidad del producto.** Nada en la UI, correos, logs o docs puede prometer una garantía que el código no da. Lo falso se va.
- **R13 — Secretos y PII.** Nunca en código, logs, asuntos de correo ni respuestas. Fixtures con datos obviamente ficticios y dominios reservados (`example.com`).
- **R14 — Texto.** Archivos en UTF-8 (el CI tiene guardia anti-mojibake). Textos visibles al usuario y mensajes de la API en inglés (ver P-12).
- **R15 — Tests herméticos.** Ningún test llama a red ni a OpenAI; relojes inyectables en lugar de esperas reales.

---

## 3. Decisiones ya tomadas (registro)

| ID | Decisión | Por qué |
|---|---|---|
| D-01 | Consolidar en un pipeline confiable sin migrar React entero a la línea estricta | Pasos 7–13 del mapeo rompían el frontend completo; la seguridad no exige unificar los dos contratos |
| D-02 | Email como único mecanismo de login; SMS/Twilio fuera | Una sola historia de autenticación, sin código muerto |
| D-03 | JWT propio (PyJWT, HS256) en lugar de Auth0 | Proyecto de portafolio: demostrar el mecanismo; en producción real se usaría un proveedor (documentar en ADR) |
| D-04 | Tres identidades: `user` (OTP), `admin` (OTP + `ADMIN_EMAILS`, revalidado en cada request), `service` (API key estática ≥16 bytes) | Least privilege; humano vs máquina |
| D-05 | Sesión solo en memoria; recargar = volver al login | Evita exponer el token a XSS vía storage |
| D-06 | Firma del humano: camino (a), llave de software Ed25519 en el navegador | Concepto completo de no-repudio, alcanzable y honesto; WebAuthn queda como siguiente paso documentado |
| D-07 | Solo Ed25519 nativo de WebCrypto, sin respaldo a `@noble` | Todas las llaves no extraíbles por construcción; sin degradación silenciosa |
| D-08 | Registrar llave exige OTP fresco (step-up) | Un token robado solo no basta para enrolar un firmante |
| D-09 | Vitest en el frontend | El frontend no tenía red de tests |
| D-10 | Canonicalización JCS (RFC 8785) con rango de enteros seguros | Bytes idénticos JS/Python, verificados con vectores y fuzz |
| D-11 | Montos firmados en **centavos enteros** | Elimina flotantes del payload firmado (práctica de Stripe/PayPal) |
| D-12 | El seed se trata como "sello de sistema/legado", nunca como llave humana | Registrarlo afirmaría algo falso y ocultaría la distinción sello vs firma |
| D-13 | No-dueño recibe 403 (no 404) | No añade filtración nueva; documentado en código |
| D-14 | Sacar el seed del proyecto al final | Hoy sostiene tests; se reemplaza a propósito (P-11) |
| D-15 | La moneda va **firmada** en el mandato; la v1 solo acepta `USD` | Centavos sin moneda son ambiguos; ampliar monedas exige definir sus decimales (no todas tienen 2) |
| D-16 | `off_session_consent` va firmado **y se aplica**: en `false`, toda compra de un mandato firmado escala a aprobación humana | Es autorización para cobrar sin la persona presente; firmarlo sin aplicarlo sería teatro |
| D-17 | Una clave desconocida en `constraints` se **rechaza** (422), no se ignora | Nada que autorice puede viajar junto al mandato sin estar firmado (`conditions_expression`… no existen; `monthly_budget` no existe en v1 y en v2 va firmado, P-18) |
| D-18 | `expires_at` es obligatorio y posterior a `created_at` (ISO 8601 UTC con `Z`, segundos) | Un mandato firmado sin vencimiento sería una autorización eterna |
| D-19 | La vigencia elegida como fecha vence al **final de ese día en la zona horaria local del navegador**, convertida a UTC; la confirmación muestra fecha, hora y zona | Es lo que una persona entiende por "válido hasta el 30" |
| D-20 | Modo autónomo: Claude Code verifica, hace push, mergea fases y sigue el plan (sección 0b) | Pedido de René, 16 nov 2026 |
| D-21 | Agotar el presupuesto mensual da **ESCALATE** (decide la persona), como todos los límites del engine; la persona puede aprobar por encima a propósito | Confirmado por René (18 dic 2026) tras el 8.3: el presupuesto es un límite, no una precondición dura; la persona sigue mandando |
| D-22 | La `v1.0.0` **no** se etiqueta sin despliegue en vivo verificado. La Fase 13 deja listas las notas de release y Claude Code se detiene antes del tag | René, 18 dic 2026: una release que dice "en vivo" sin estarlo sería teatro |

### Límites conocidos (se documentan, no se esconden)

- **Minúsculas y Unicode.** La firma normaliza a minúsculas (`owner`, categorías, comercios) con `str.lower()` en Python y `toLowerCase()` en JS. Coinciden en lo probado (acentos, ß, emoji), pero dependen de la versión de Unicode de cada motor: un carácter raro podría bajar distinto. El efecto es **fail-closed**: los bytes no coinciden, la firma no verifica y el mandato se rechaza; nunca se aprueba algo distinto de lo firmado.

---

## 4. Decisiones pendientes (René decide antes del paso que las requiere)

Cada una trae la recomendación de Claude. Responde en el chat o escribe la respuesta en el prompt (`DECISIÓN: ...`).

### Resoluciones vigentes (16 nov 2026)

René adoptó las recomendaciones al pedir que el plan se ejecute completo. Puede cambiar cualquiera editando esta tabla; Claude Code usa lo que diga aquí.

| P | Resolución |
|---|---|
| P-01 | (a) Revocar la llave deja sin efecto los mandatos firmados con ella (`signing_key_active`); se re-firma con la llave nueva |
| P-02 | Retirar `POST /mandates/create` y las llaves humanas del servidor; las llaves del agente se quedan, documentado |
| P-03 | `/verify` exige credencial `service`; los actos 4 y 5 de la demo pasan por `/agent/run` con escenario |
| P-04 | `GET /audit`: cada usuario ve lo suyo; `admin` ve todo |
| P-05 | `POST /audit/reset` sale del producto; utilidad solo con `AUTH_DEV_MODE=true` + `admin`; sin ruta duplicada |
| P-06 | Retirar webhooks y `approve-exception`; documentar pagos reales como siguiente paso |
| P-07 | Retirar el inbox; recibos como servicio interno disparado por la compra |
| P-08 | Retirar `aegis_core.py` e `intelligent_issuer.py`; `run_demo.py` reescrito como recorrido real |
| P-09 | Todo el dinero del backend en enteros de unidad mínima + moneda |
| P-10 | SQLite con SQLAlchemy 2 + Alembic; OTP/challenges/rate limits en memoria con punto de enganche a Redis |
| P-11 | Opción B: fixtures firmadas en tests + `scripts/bootstrap_demo.py` solo en dev; fuera el seed y `system_seal` |
| P-12 | UI, API y README en inglés (README con resumen en español); comentarios existentes sin reescritura masiva |
| P-13 | **Pendiente de René** (cuentas y costos; hoy no hay cuentas de hosting disponibles ni llave de OpenAI). Claude Code prepara todo lo que no requiera cuentas en el **9A**; el despliegue en vivo (**9B**) va al final |
| P-14 | **Pendiente de René** (confirmar con Ana Paola Oviedo y dglvanp). Hasta entonces: sección de créditos sí, licencia no |
| P-15 | Un solo cliente LLM configurable; modelo verificado al implementar; fail-closed |
| P-16 | **Ajustada por René (18 dic 2026):** cuota por usuario de 20 corridas/día y tope global configurable con default **200 corridas/día**, persistente; al agotarse, 429 con mensaje claro. René ajusta el valor en el 9B y configura el límite de gasto en su cuenta de OpenAI |
| P-17 | **Resuelta por René (16 nov 2026): retirar `POST /mandates/{id}/reset`.** Reiniciar un mandato agotado autorizaría más compras sin firma; para seguir comprando se crea y firma un mandato nuevo. El acto 1 de la demo crea y firma un mandato nuevo en lugar de resetear. Se aplica en el 7.2 |
| P-18 | **Resuelta por René (18 dic 2026): spec firmada v2 (`"agentbuyer:mandate:v2"`) que añade `monthly_budget_cents`; v1 sigue verificando.** Se aplica en el 8.3 |

**P-01 — ¿Qué pasa con un mandato si se revoca la llave que lo firmó?** *(antes de 3.5)*
- (a) **Recomendado:** el mandato deja de verificar (`/verify` → REJECT con check `signing_key_active`), sin mutar su estado. El humano re-firma con su llave nueva. Coherente con el kill switch: revocar una llave comprometida corta todo lo firmado con ella.
- (b) El mandato sigue válido porque la firma era válida al crearse (se guarda `signed_at`). Más cómodo, pero una llave robada sigue autorizando compras.

**P-02 — `POST /mandates/create` y las llaves humanas en el servidor.** *(antes de 3.5)*
- **Recomendado:** retirar la ruta (React no la usa) y las llaves humanas de `_key_registry`. Las llaves del **agente** se quedan en el servidor porque el agente es un servicio de la plataforma; se documenta así.

**P-03 — ¿Quién llama a `POST /verify`?** *(antes de 4.2)*
- **Recomendado:** es la verificación del comercio/agente → exige credencial `service`. Los actos 4 y 5 de la demo de React dejan de llamarla directo y pasan por `/agent/run` con un escenario explícito (oferta trampa / mandato revocado).

**P-04 — `GET /audit`.** *(antes de 4.1)*
- **Recomendado:** cada usuario ve solo eventos de sus mandatos; `admin` ve todo.

**P-05 — `POST /audit/reset` (borra el ledger "append-only").** *(antes de 4.1)*
- **Recomendado:** sale del producto. Si la demo necesita "empezar limpio", que sea un reset por mandato del dueño (ya existe `/mandates/{id}/reset`) y, como mucho, una utilidad solo con `AUTH_DEV_MODE=true` + `admin`. Se elimina la ruta duplicada.

**P-06 — Webhooks de Stripe y del proveedor de viajes, y `approve-exception`.** *(antes de 7.1)*
- **Recomendado:** retirarlos. Hoy simulan cobros off-session sin Stripe real ni verificación de firma: es teatro. Se documentan como siguiente paso.
- Alternativa: integrarlos de verdad con Stripe en modo test (firma `Stripe-Signature`, secretos por entorno). Es más alcance; solo si quieres que el pago sea real.

**P-07 — `GET /inbox/messages` (lee el Gmail del proyecto) y `POST /notifications/send-ticket`.** *(antes de 7.1)*
- **Recomendado:** retirar el inbox; el envío de recibos queda como servicio interno disparado por la compra, no como endpoint.

**P-08 — `aegis_core.py`, `mandate/intelligent_issuer.py`, `run_demo.py`.** *(antes de 7.2)*
- **Recomendado:** retirar `aegis_core.py` e `intelligent_issuer.py` (tercer modelo de mandato, fuera del flujo); rehacer `run_demo.py` como script de punta a punta del flujo real (login dev → enrolar → firmar → comprar → revocar → auditar).

**P-09 — Dinero en todo el backend.** *(antes de 5.1)*
- **Recomendado:** migrar el modelo completo a enteros en la unidad mínima (`*_cents`) con moneda explícita. El engine compara exacto; se acaban los flotantes. React convierte en el borde.

**P-10 — Persistencia.** *(antes de 6.1)*
- **Recomendado:** SQLite con SQLAlchemy 2 (Core o ORM) + Alembic para migraciones. Real, sin infraestructura extra, y con migraciones versionadas. OTP, challenges y contadores de rate limit se quedan en memoria (efímeros, documentado con el punto de enganche para Redis).

**P-11 — El seed.** *(antes de 7.2)*
- **Recomendado (Opción B):** los tests crean sus mandatos con fixtures firmadas por una llave de prueba; para la demo local, `scripts/bootstrap_demo.py` solo con `AUTH_DEV_MODE=true`. El archivo `shared/seed_mandates.json` y el "sello de sistema" desaparecen.

**P-12 — Idioma.** *(antes de 7.3)*
- **Recomendado:** UI, mensajes de API y README en inglés (audiencia técnica global), README con un resumen en español; `presentation.ts` deja de traducir con regex porque el backend ya responderá en inglés. Los comentarios de código existentes no se reescriben en masa.

**P-13 — Despliegue en vivo.** *(antes de 9.1)*
- **Recomendado:** backend en un host con disco persistente para SQLite (Fly.io o Render con disco; confirmar precios ese día), frontend estático (Cloudflare Pages o Vercel), correo con un proveedor transaccional (Resend o Gmail con App Password). Con dominio propio si lo quieres bajo `renecano.com`.

**P-14 — Licencia y atribución.** *(antes de 12.1)*
- El código nace del hackathon con Ana Paola Oviedo y dglvanp. **Recomendado:** licencia MIT, pero **confírmalo con ellos** antes de aplicarla a código que coescribieron, y deja en el README una sección de origen y créditos explícita.

**P-15 — Modelos LLM.** *(antes de 5.3)*
- **Recomendado:** un único cliente LLM configurable por entorno, con modelo verificado que exista al momento (hoy hay un default `gpt-5.6` sin confirmar), timeout, fail-closed y presupuesto por request.

**P-16 — Costo de OpenAI en la demo en vivo.** *(antes de 9.1)*
- **Recomendado:** búsqueda real con cuota por usuario/día y tope de gasto global; al agotarse, error claro (no un resultado simulado presentado como real).

---

## 5. Hoja de ruta

| Fase | Paso | Objetivo | Capa | Requiere |
|---|---|---|---|---|
| 3 | 3.1 | Enrolar la llave del navegador | Frontend | — |
| 3 | 3.2 | Spec del mensaje firmado del mandato v1 + vectores | Ambos (aditivo) | — |
| 3 | 3.3 | Backend acepta mandatos firmados por el humano (doble vía) | Backend (aditivo) | — |
| 3 | 3.4 | El wizard firma el mandato con la llave del dispositivo | Frontend | — |
| 3 | 3.5 | Exigir la firma humana; retirar la firma del servidor | Backend | P-01, P-02 |
| 3 | 3.6 | PR, merge a `main`, borrar rama | Git/CI | — |
| 4 | 4.1 | Cerrar `/agent/run`, `GET /audit`, `/disputes/file`, `/audit/reset` | Backend + front | P-04, P-05 |
| 4 | 4.2 | `/verify` como verificación de servicio; demo por `/agent/run` | Ambos | P-03 |
| 5 | 5.1 | Dinero en centavos + reglas del engine + gramática | Backend | P-09 |
| 5 | 5.2 | Atomicidad de `max_uses` y presupuesto mensual | Backend | — |
| 5 | 5.3 | Un cliente LLM; firewall, juez y agente sin trucos | Backend | P-15 |
| 6 | 6.1 | Mapeo y diseño del esquema (solo lectura) | Backend | P-10 |
| 6 | 6.2 | Repositorios + migraciones; mandatos, dueños y llaves persistentes | Backend | — |
| 6 | 6.3 | Ledger persistente con verificación al arrancar; nonces anti-replay | Backend | — |
| 7 | 7.1 | Retirar el teatro restante (webhooks, inbox, recibo) | Ambos | P-06, P-07 |
| 7 | 7.2 | Sin seed; demo scripts reales; legado fuera | Ambos | P-08, P-11 |
| 7 | 7.3 | Logging, idioma, rutas y limpieza final de código | Ambos | P-12 |
| 8 | 8.1 | Dependencias y CI modernos (Vite, Node, matriz Python) | Infra | — |
| 8 | 8.2 | Calidad estática y seguridad de la cadena de suministro | Infra | — |
| 8 | 8.3 | Mandato firmado v2: presupuesto mensual firmado + recibo de escalación | Ambos | P-18 |
| 9A | 9A.1 | Preparación del despliegue sin cuentas (imagen, topes, llave del agente, modo sin OpenAI, staging local, guía) | Infra + backend | P-16 |
| 10 | 10.1 | Evidencia medida en local (`docs/RESULTS.md`) | Ambos | — |
| 11 | 11.1 | E2E con Playwright contra el entorno local (el humo en vivo queda escrito) | Frontend | — |
| 12 | 12.1 | README nivel Helada, ADRs, modelo de amenazas (licencia según P-14) | Docs | P-14 |
| 13 | 13.1 | Auditoría de cierre y notas de release `v1.0.0` (sin tag, D-22) | Todo | — |
| 9B | 9B.1 | Despliegue en vivo, humo E2E en vivo y tag `v1.0.0` (ALTO: cuentas) | Infra | P-13, P-16 |

Orden pensado por dependencias: la firma (3) va antes de cerrar rutas (4) porque cambia el contrato de creación; el engine (5) antes de persistir (6) para no migrar dos veces el modelo de dinero; la persistencia antes del despliegue (9); la evidencia, el E2E y la documentación al final porque describen el sistema terminado.

**Reordenado el 18 dic 2026 (René):** no hay cuentas de hosting ni llave de OpenAI disponibles, así que la Fase 9 se divide. El **9A** prepara todo lo que no requiere cuentas y va ahora; el **9B** (despliegue en vivo) va al final, después de la 13. Orden: 9A → 10 → 11 → 12 → 13 → 9B. `docs/PLAN.md` se queda en su sitio hasta cerrar el 9B (el 12.1 pedía moverlo a `docs/history/`, pero el plan sigue en uso para la 13 y el 9B).

---

## 6. Fase 3 — La firma del humano

### 3.1 — Enrolamiento de la llave en el navegador

**Objetivo:** el navegador genera su llave no extraíble, pasa el step-up, firma el mensaje canónico de registro y queda enrolado. Todavía no firma mandatos.

**Definición de terminado:** la firma del navegador reproduce byte a byte `shared/key_registration_vectors.json`; el flujo completo funciona en el navegador; 409 por tope tiene camino de recuperación.

**Verificación de René:** con `AUTH_DEV_MODE=true`, iniciar sesión → "Register this device" → ver el `code_demo` del step-up → ingresarlo → la tarjeta muestra la llave registrada. Recargar e iniciar sesión otra vez: la misma llave sigue registrada (no se crea otra).

```
Lee docs/PLAN.md (secciones 1 y 2) y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.1: que el NAVEGADOR enrole su llave Ed25519. Solo frontend. NO conectes la llave a la
creación de mandatos ni a /verify (eso es 3.4). La app debe seguir creando mandatos igual
que hoy.

1. FIRMA CANÓNICA (frontend/src/lib/signing.ts):
   - signCanonical(privateKey, value): canonicaliza con la implementación TS del 2.0
     (lib/canonical.ts) y firma los bytes con signBytes del keystore. Devuelve hex.
   - Debe reproducir BYTE A BYTE shared/key_registration_vectors.json: mismo mensaje y
     misma firma hex para ambos vectores (normalización y acento). Como el vector usa la
     llave del RFC 8032, impórtala en el test como llave de prueba (importKey de pkcs8 o
     jwk SOLO en el test); la app nunca importa privadas.

2. ENROLAMIENTO (frontend/src/lib/enrollment.ts), usando AuthProvider/api del 2E:
   a. getOrCreateLocalKey(email) → pubkey hex.
   b. POST /keys/step-up/start → OTP al email del token; en dev maneja code_demo.
   c. El usuario ingresa el código.
   d. POST /keys/challenge {code}. 403 = código incorrecto: permite reintentar y NO cierres
      sesión. 429 = cooldown con Retry-After.
   e. Construye el registration_message EXACTO de la spec (purpose, challenge_id, nonce,
      owner = email de la sesión normalizado, public_key) y fírmalo con signCanonical.
   f. POST /keys {public_key, challenge_id, signature} → 201. Guarda keyId y
      registered=true en IndexedDB.
   g. 409 por tope de 10: lista con GET /keys y permite revocar una con DELETE
      /keys/{key_id}, luego reintenta. 409 por llave revocada: genera una nueva y enrola.
      422: bug del cliente, error claro.

3. ESTADO DE LA LLAVE (función pura, testeable) a partir de keystore + GET /keys:
   unsupported | none | local_unregistered | registered | missing_on_server
   (missing_on_server = la tienes local pero el servidor ya no la lista activa → regenerar
   y re-enrolar).

4. UI: en el wizard, tras iniciar sesión, una tarjeta "Register this device" con el estado,
   el campo del código de step-up, cooldown, errores y el resultado. Navegador sin soporte:
   mensaje claro de UnsupportedBrowserError, sin degradar. NO bloquees todavía la creación
   de mandatos.

TESTS (Vitest + fake-indexeddb + fetch simulado):
- signCanonical reproduce los dos vectores byte a byte (mensaje y firma).
- Flujo feliz: registra y persiste keyId/registered.
- 403 en challenge permite reintentar sin cerrar sesión; 429 expone cooldown.
- 409 por tope recorre revocar + reintentar; 409 por revocada regenera.
- Sin soporte: lanza el error claro sin abrir IndexedDB.
- Re-enrolar una llave ya registrada no crea otra.
- La función de estado cubre los 5 estados.

Al terminar: npm run build y npm test en verde; backend sin cambios (confírmalo con pytest).
Commit: "feat(frontend): enrolamiento de llave Ed25519 (step-up + challenge + PoP)".
```

---

### 3.2 — Especificación del mandato firmado v1 (aditivo)

**Objetivo:** fijar *qué bytes exactos* firma el humano, idénticos en Python y TS, antes de que nadie los use.

**Definición de terminado:** archivo de vectores compartido leído por pytest y Vitest; cambiar cualquier campo invalida la firma; separación de dominio frente a `register-key`.

```
Lee docs/PLAN.md (secciones 1 a 3) y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.2: especificación del mensaje que firma el humano al crear un mandato. Aditivo: no
conectes nada todavía (eso es 3.3 y 3.4).

1. Implementa mandate_signing_message(...) en Python (mandate/mandate_message.py) y su
   equivalente en TS (frontend/src/lib/mandateMessage.ts). Ambas producen los mismos bytes
   usando la canonicalización del 2.0.

2. Campos firmados (justifica en el reporte si propones cambiar alguno):
   - purpose: "agentbuyer:mandate:v1"
   - mandate_id (lo genera el cliente)
   - owner: email del token, trim + minúsculas
   - key_id y public_key de la llave que firma
   - agent_id
   - constraints normalizadas: montos en CENTAVOS ENTEROS (D-11), categorías y comercios
     normalizados (trim + minúsculas, ordenados, sin duplicados), max_uses, condiciones
   - search_fields (lo que el agente puede buscar/comprar)
   - expires_at: ISO 8601 UTC con Z y precisión de segundos. Hoy React manda valid_until y
     el backend lo ignora: el campo firmado se llama expires_at y en 3.3 el backend lo hará
     cumplir.
   - created_at (ISO 8601 UTC, segundos) y nonce (32 hex aleatorios del cliente)
   Fuera de la firma, a propósito: payment_token (lo emite el servidor después; en 3.3 se
   ata al hash del mandato firmado) y datos de contacto/documento (PII que no autoriza
   nada). Documenta esta lista en el docstring.

3. Conversión a centavos SIN flotantes: desde la representación decimal del número (Decimal
   en Python, string en TS). Más de 2 decimales, negativo, no finito o fuera del rango
   seguro → error (fail-closed). 150 → 15000; 150.1 → 15010; 0.1+0.2 calculado → error si
   no es exactamente 2 decimales.

4. Vectores en shared/mandate_signing_vectors.json, con la llave del RFC 8032 para fijar
   también la firma: caso base, montos con decimales, acentos en search_fields, listas
   desordenadas con duplicados, email con mayúsculas/espacios. Más inválidos: 3 decimales,
   monto negativo, fecha sin zona.

TESTS (pytest y Vitest leen el MISMO archivo):
- Ambos lenguajes producen los bytes y la firma exacta de cada vector.
- Cambiar cada campo firmado invalida la firma (un test por campo).
- Una firma de register-key:v1 no verifica como mandate:v1 y viceversa.
- Los inválidos fallan en ambos lados.
Mutación: rompe la conversión a centavos y el ordenamiento de listas; confirma detección.

Commit: "feat: especificacion del mandato firmado v1 (centavos, vectores compartidos)".
```

---

### 3.3 — El backend acepta mandatos firmados por el humano (doble vía, aditivo)

**Objetivo:** el backend entiende y verifica la firma humana *sin* romper lo que hoy envía React. Primero el proveedor acepta lo nuevo; luego el consumidor lo manda; al final se exige.

**Definición de terminado:** un mandato firmado según 3.2 se crea y aprueba en `/verify`; los mandatos sin firma siguen sellados por el servidor pero quedan **marcados** como sello; el contrato de React no cambia.

```
Lee docs/PLAN.md (secciones 1 a 3) y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.3: POST /mandates acepta mandatos firmados por el humano. ADITIVO: un payload sin
firma sigue funcionando como hoy. Los 15 tests de contrato no cambian.

1. Si el cuerpo trae {signature, key_id, created_at, nonce} (formato 3.2):
   - El owner sale del token (nunca del cuerpo). La llave se busca en OWNER_KEYS por
     (owner, key_id) y debe estar ACTIVA; la public_key la pone el servidor desde el
     registro, no el cliente.
   - Reconstruye mandate_signing_message desde el cuerpo y verifica con
     verify_ed25519_bytes. Falla → 403; cuerpo malformado → 422; key_id ajeno o inexistente
     → 403 (sin revelar si existe).
   - created_at no puede estar en el futuro (tolerancia 2 min) ni ser más viejo que 10 min;
     el nonce es único por dueño (anti-replay de creación).
   - expires_at se GUARDA y se hace cumplir (hoy valid_until se ignora).
2. Si NO trae firma: comportamiento actual (el servidor sella), pero registra el tipo.
3. Guarda aparte, como MANDATE_OWNERS, un registro MANDATE_SIGNERS por mandate_id:
   {kind: "human" | "system_seal", key_id, public_key, message_hash, signed_at}. No se
   filtra a la respuesta pública.
4. /verify (las dos líneas): para kind=human reconstruye el mensaje del mandato guardado y
   verifica contra la public_key registrada; además comprueba que la llave siga
   perteneciendo al dueño. El check de firma informa en "detail" si fue firma humana o sello
   de sistema.
5. payment_token: el servidor lo emite DESPUÉS y lo ata al sha256 de los bytes firmados
   (message_hash). /verify rechaza un token cuyo binding no coincide.

TESTS: crear con firma válida → 201 y kind=human; firma de otra llave del mismo dueño ≠
key_id → 403; llave de otro dueño → 403; llave revocada → 403; campo alterado tras firmar
→ /verify REJECT; created_at viejo o futuro → 422/403; nonce repetido → 409; sin firma →
igual que hoy con kind=system_seal; expires_at vencido → REJECT; payment_token de otro
mandato → REJECT. Helper de test que firma como lo hará el cliente (reutiliza los vectores).
Mutación: quita la comprobación de pertenencia de la llave, del binding del token y del
anti-replay; confirma detección.

Commit: "feat: backend verifica mandatos firmados por el humano (doble via, aditivo)".
```

---

### 3.4 — El wizard firma el mandato

**Objetivo:** React firma cada mandato con la llave del dispositivo. Enrolar pasa a ser requisito para autorizar.

**Verificación (René o Claude Code en modo autónomo):** iniciar sesión → registrar el dispositivo → crear un mandato → aparece "Signed on this device" → en Mission Control una compra muestra el check de firma como **firma del titular** (ya no "system seal"). Cerrar sesión y entrar con otro email en el mismo navegador → pide registrar otra llave. La vigencia se muestra con fecha, hora y zona.

```
Lee docs/PLAN.md (secciones 0b, 1 a 4) y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.4: el wizard firma el mandato con la llave del dispositivo usando la spec del 3.2
(lib/mandateMessage.ts) y lo envía en el formato firmado que el backend acepta desde el 3.3.

1. Requisito para autorizar: sesión activa Y llave en estado "registered" (DeviceKeyCard del
   3.1). En none, local_unregistered o missing_on_server el wizard guía a enrolar antes de
   avanzar; el botón de autorizar explica qué falta. La tarjeta deja de decir que la llave
   "todavía no firma tus permisos".
2. submitMandate construye el payload firmado:
   - montos en el formato de la spec (centavos en el mensaje; el humano los ve y escribe en
     su formato normal), currency "USD", off_session_consent como lo eligió la persona,
     search_fields, agent_id, mandate_id generado por el cliente;
   - created_at y nonce con toSignedTimestamp y newMandateNonce;
   - expires_at según D-19: final del día elegido (23:59:59) en la zona LOCAL del navegador,
     convertido a UTC con Z; la confirmación muestra fecha, hora y zona. Fecha pasada o no
     posterior a created_at → error del formulario.
   - firma con signCanonical sobre mandate_signing_message y envía {campos de la spec,
     signature, key_id, created_at, nonce}. Nada fuera de la spec.
   - Errores: 403 de firma/llave → mensaje claro y recargar el estado de la llave; 409 de
     nonce → regenerar y reintentar una vez; 422 → error del formulario con el campo.
3. Cambiar un límite después de firmar obliga a firmar de nuevo (la firma se calcula al
   autorizar, nunca se reutiliza).
4. Mission Control y la confirmación muestran la verdad: "Signed on this device" con el
   key_id corto; el check de firma de /verify se presenta como firma del titular. Nada de
   promesas de hardware o biometría (R12).
5. Demo automática: con AUTH_DEV_MODE=true enrola (code_demo del step-up) y firma sola; sin
   modo dev espera los códigos.
6. Contrato de React (cambio deliberado, R4): tests/test_frontend_contract.py congela el
   payload FIRMADO del wizard (generado con el helper que firma como el cliente) y que crea
   un mandato kind=human. Explica la diferencia con el contrato anterior.

TESTS (Vitest): el payload reproduce byte a byte mandate_signing_message y la firma verifica;
sin llave registrada no se autoriza; editar un límite tras firmar genera firma nueva;
expires_at = final del día local en UTC (al menos dos zonas simuladas); 409 de nonce reintenta
una vez; 403 recarga el estado de la llave. Mutación: JSON.stringify, reutilizar firma tras
editar, expires_at a medianoche UTC.

Commit: "feat(frontend): el humano firma su mandato con la llave del dispositivo".
```

---

### 3.5 — Exigir la firma humana (P-01, P-02 resueltas en la sección 4)

**Objetivo:** el servidor deja de firmar por los usuarios. No-repudio a nivel de dispositivo de verdad.

**Definición de terminado:** ningún mandato creado por un usuario existe sin firma humana; el sello de sistema solo existe para el seed (hasta 7.2); sondeo de ataques congelado como regresión.

```
Lee docs/PLAN.md (secciones 0b, 1 a 4) y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.5: exigir la firma humana. Cambia el contrato de POST /mandates a propósito.
Decisiones: P-01 y P-02 según "Resoluciones vigentes".

1. POST /mandates sin firma humana válida → 422 (falta) / 403 (no verifica). El servidor ya no
   firma mandatos de usuarios. kind=system_seal solo para el seed cargado al arrancar; ningún
   endpoint puede crearlo. Se retira kind=legacy_client (firma con llave no registrada) y el
   camino legado que aceptaba un payment_token enviado por el cliente: el token siempre lo
   emite el servidor y queda atado a message_hash (también para el seed).
2. P-01 (a): /verify agrega el check signing_key_active y rechaza mandatos firmados con una
   llave revocada; cambia a propósito el test que hoy fija lo contrario. DELETE /keys
   responde cuántos mandatos quedan sin efecto.
3. P-02: retira POST /mandates/create y las llaves humanas de _key_registry. Las llaves del
   agente se quedan del lado del servidor; documenta por qué en el código. Ajusta el
   guardián de OpenAPI.
4. Sondeo de regresión permanente (tests/test_mandate_signature_attacks.py): sin firma;
   firma basura; firma de otro dueño; llave de otro dueño con key_id propio; llave revocada
   antes y después de crear; mensaje de register-key presentado como mandato; replay de una
   creación; campo alterado después de firmar; payment_token de otro mandato o enviado por
   el cliente. Todos rechazados.
5. Tests que creaban mandatos sin firma: pásalos al helper que firma como el cliente. Solo los
   que prueban el seed pueden usar el sello.

Mutación: permitir el sello para usuarios, reactivar la ruta retirada, ignorar la revocación.
Commit: "seguridad: exigir firma humana en mandatos; el servidor deja de firmar por el usuario".
```

---

### 3.6 — Cierre de la Fase 3

**Verificación de René (completa, en el navegador):** login → enrolar → firmar mandato → compra aprobada → revocar → compra rechazada → auditoría con cadena válida (`GET /audit/verify`).

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-3-firma-cliente.
Paso 3.6: prepara el cierre de la Fase 3, sin cambiar código de producto.
1. Corre la suite completa y el build; reporta conteos.
2. Revisa el diff completo de la rama contra main y reporta: archivos tocados, endpoints que
   cambiaron de contrato, migraciones de comportamiento que René debe conocer.
3. Escribe el cuerpo del Pull Request en docs/pr/fase-3.md (resumen, garantías nuevas con
   el test que prueba cada una, cambios de contrato, límites conocidos: la sesión sigue
   siendo la raíz de confianza; un XSS puede USAR la llave mientras dure; WebAuthn como
   siguiente paso).
Commit: "docs: resumen de la Fase 3 para el PR".
```

Luego, el cierre de fase de la sección 0b (en modo autónomo lo hace Claude Code): CI replicado en limpio, merge `--no-ff` a `main` usando `docs/pr/fase-3.md` como mensaje, push, CI verde en `main`, rama borrada.

---

## 7. Fase 4 — Cerrar las rutas que siguen abiertas

Trabajo en una rama nueva: `git checkout main && git pull && git checkout -b fase-4-rutas`.

### 4.1 — `/agent/run`, `GET /audit`, `/disputes/file`, `/audit/reset` `⛔ requiere P-04, P-05`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-4-rutas.
Paso 4.1: autenticar y autorizar las rutas de React que siguen abiertas, excepto /verify.
DECISIÓN P-04: <...>   DECISIÓN P-05: <...>

1. POST /agent/run: exige token y require_mandate_access sobre el mandato. Añade cuota por
   usuario (ej. N corridas/hora, configurable) porque consume OpenAI; al agotarse 429 con
   Retry-After.
2. GET /audit: según P-04 (dueño ve lo suyo; admin todo). Arregla get_trail_for, que ignora
   attempt_id.
3. POST /disputes/file: exige ser dueño del mandato del intento. Arregla la evidencia: solo
   eventos de ese mandato (hoy incluye todos).
4. POST /audit/reset: según P-05. Elimina el registro duplicado (api/main.py y api/audit.py).
5. resolve_escalation / approve_escalation: rechaza (409) si el mandato está revocado,
   pausado o vencido antes de aprobar.
6. Frontend: deja de llamar lo que se retire y ajusta la demo. Contrato de React cambiado a
   propósito: actualiza los tests de contrato para autenticar y documenta.
7. Guardián de OpenAPI: REACT_ROUTES sin seguridad debe quedar vacío salvo /verify.

TESTS: matriz 401/403/200 por ruta; evidencia de disputa sin eventos ajenos; escalación
sobre mandato revocado → 409; cuota de /agent/run → 429. Mutación en cada uno.
Commit: "seguridad: autenticar agent/run, audit y disputes; fuera audit/reset del producto".
```

### 4.2 — `/verify` como verificación de servicio `⛔ requiere P-03`

**Verificación de René:** la demo de 5 actos completa funciona con login, incluidos el acto trampa y el acto de revocación.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-4-rutas.
Paso 4.2: POST /verify pasa a ser la verificación del comercio/agente.
DECISIÓN P-03: <...>
1. /verify exige credencial service (require_service). Exige nonce único por intento
   (anti-replay) y firma del agente sobre el intento cuando el intento la declara.
2. Los actos 4 y 5 de la demo de React dejan de llamar /verify: usan /agent/run con un
   escenario explícito y visible ("trap offer", "after revocation"). El escenario lo
   decide el servidor a partir de un parámetro permitido solo para el dueño del mandato.
3. La moneda del intento debe coincidir con la del mandato.
TESTS: /verify sin service key → 401; con JWT de usuario → 401/403; replay de nonce →
REJECT; moneda distinta → REJECT; los escenarios de la demo producen los veredictos
esperados. Commit: "seguridad: /verify solo para servicios con anti-replay; demo via agent/run".
```

Cierre: PR `fase-4-rutas` → `main` con CI verde.

---

## 8. Fase 5 — Motor de decisión

Rama: `fase-5-motor`.

### 5.1 — Dinero exacto y reglas del engine `⛔ requiere P-09`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-5-motor.
Paso 5.1: dinero exacto y reglas del engine sin huecos.
DECISIÓN P-09: <...>
1. Modelo de dinero en enteros de la unidad mínima + moneda explícita en mandato, intento,
   live_state (amount_spent) y ledger. Conversión solo en los bordes. Migra los datos de
   prueba y el contrato (cambio deliberado).
2. engine/evaluator.py:
   - monto ≤ 0, no entero o moneda distinta → REJECT;
   - categoría y comercio por igualdad exacta normalizada (hoy substring/endswith);
   - mandato sin límite de monto → REJECT (hoy aprueba cualquier monto);
   - estados PAUSED/EXPIRED/REVOKED rechazados en ambas líneas (confírmalo con test).
3. engine/grammar.py: campo ausente con != → False (hoy True); límite de tamaño para
   multiplicación de strings/listas y profundidad del AST (DoS).
4. core/agent_loop.py: si ninguna oferta cabe en el límite, no intenta la más barata;
   unifica <= vs < entre eligible y price_below.
TESTS para cada hueco (los de la auditoría original: montos negativos, travel vs
travel_giftcards, mandato sin constraints, != con campo ausente, 'a'*999999999). Mutación.
Commit: "fix(engine): dinero en centavos, igualdad exacta, gramatica sin fail-open".
```

### 5.2 — Concurrencia y presupuesto mensual

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-5-motor.
Paso 5.2: "verificar y consumir" atómico, y presupuesto mensual real.
1. Una sola operación atómica reserva el uso y el monto bajo lock; si después se rechaza,
   libera la reserva. Dos compras simultáneas no pueden superar max_uses ni el presupuesto.
2. monthly_budget se aplica; los contadores mensuales se reinician por periodo calendario
   en UTC (o la zona declarada en el mandato; justifica). uses_count total vs mensual,
   documentado.
TESTS: 50 hilos contra max_uses=3 → exactamente 3 aprobaciones; presupuesto mensual y cambio
de mes con reloj inyectado. Mutación: quita el lock.
Commit: "fix: consumo atomico de usos y presupuesto mensual".
```

### 5.3 — Capa LLM honesta `⛔ requiere P-15`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-5-motor.
Paso 5.3: un solo cliente LLM y heurísticas sin trucos.
DECISIÓN P-15: <...>
1. core/llm.py: cliente único (modelo y timeout por entorno, reintentos acotados, sin
   claves en logs). Migra core/verify.py, core/semantic_firewall.py, engine/llm_judge.py y
   core/merchant_search.py. Elimina el parseo manual de .env (usa python-dotenv).
2. Firewall: el resultado ESCALATE siempre escala (confírmalo en ambas líneas); la
   heurística offline deja de "detectar" cargos por contener "10" o "20" y deja de usar
   palabras clave solo en español; el juez deja de usar substrings ("vale" ≠ "Valencia").
3. Identidad del comercio: no se acepta el comercio que AFIRMA el LLM. Se deriva del
   dominio/fuente verificada de la oferta y se compara contra allowed_merchants.
4. Documenta qué decide el LLM y qué decide el código determinista (para la sección de IA
   responsable del README): el LLM nunca puede aprobar lo que el engine rechaza.
TESTS herméticos con cliente simulado: respuesta malformada, timeout y veredicto
desconocido → fail-closed; comercio afirmado por el LLM distinto del dominio → REJECT.
Commit: "refactor: cliente LLM unico; firewall y comercio verificados".
```

Cierre: PR → `main` con CI verde.

---

## 9. Fase 6 — Persistencia

Rama: `fase-6-persistencia`.

### 6.1 — Mapeo y diseño (solo lectura) `⛔ requiere P-10`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-6-persistencia.
Paso 6.1: SOLO LECTURA. No modifiques código.
DECISIÓN P-10: <...>
Inventaria todo el estado en memoria (MANDATES, MANDATE_OWNERS, MANDATE_SIGNERS,
OWNER_KEYS, ledger, escalaciones, disputas, nonces, OTP, challenges, rate limits, cuotas).
Para cada uno: forma, quién lee/escribe, invariantes, si debe persistir o es efímero y
por qué. Propón el esquema (tablas, claves, índices, restricciones de unicidad que hoy
garantiza el código: pubkey global única, nonce por dueño, etc.), la capa de repositorios
y el orden de migración con riesgo por paso. Escribe la propuesta en docs/design/persistence.md.
Commit: "docs: diseno de persistencia".
```

### 6.2 — Repositorios y migraciones

```
Lee docs/PLAN.md y docs/design/persistence.md y aplica todas las reglas.
Paso 6.2: implementa la capa de repositorios y la primera migración para mandatos, dueños,
firmantes y llaves. DATABASE_URL por entorno (SQLite por defecto en dev; archivo fuera del
repo, en .gitignore). Los tests usan una base temporal por test. Las restricciones de
unicidad viven en la base, no solo en el código. Transacciones donde hoy hay locks.
Sobrevivir a reinicios: test que crea, "reinicia" la app y lee.
Commit: "feat: persistencia de mandatos, duenos y llaves (SQLite + migraciones)".
```

### 6.3 — Ledger persistente y anti-replay

```
Lee docs/PLAN.md y docs/design/persistence.md y aplica todas las reglas.
Paso 6.3: el ledger con cadena hash, escalaciones, disputas y nonces se persisten.
- Al arrancar se verifica la cadena completa; si está rota, la app no arranca y lo explica
  (o arranca en modo solo-lectura; justifica la elección).
- El ledger es append-only también en la base (sin UPDATE/DELETE desde la app).
- Nonces anti-replay persistentes con expiración.
- OTP, challenges y rate limits siguen en memoria: documenta el punto exacto donde se
  conectaría Redis.
TESTS: alterar una fila del ledger en la base → arranque detecta; replay tras reinicio →
REJECT. Commit: "feat: ledger persistente con verificacion al arrancar y anti-replay durable".
```

Cierre: PR → `main` con CI verde.

---

## 10. Fase 7 — Higiene final y retiro del teatro restante

Rama: `fase-7-higiene`.

### 7.1 — Webhooks, inbox y recibo `⛔ requiere P-06, P-07`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-7-higiene.
DECISIÓN P-06: <...>   DECISIÓN P-07: <...>
- Aplica P-06 (retirar los webhooks y approve-exception, o integrarlos con verificación de
  firma real y secretos por entorno).
- Aplica P-07 (inbox y send-ticket).
- Recibo de compra: plantilla en archivo (Jinja2 con autoescape), datos reales de la compra
  (hoy dice mch_vuelaya / FLT-COR-130 siempre), sin textos de marketing falsos; envío con
  timeout. IMAP con timeout si queda algo de IMAP.
Commit: "refactor: fuera webhooks/inbox de demo; recibo real con plantilla segura".
```

### 7.2 — Sin seed; demo real; legado fuera `⛔ requiere P-08, P-11`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-7-higiene.
DECISIÓN P-08: <...>   DECISIÓN P-11: <...>
- Aplica P-17: retira POST /mandates/{id}/reset (y su uso en React y en la demo, que crea y
  firma un mandato nuevo); tests que lo usaban pasan a crear un mandato firmado nuevo; el
  guardián de OpenAPI deja de esperarla. Un mandato agotado solo se "renueva" firmando otro.
- Aplica P-11: fixtures de tests con mandatos firmados por una llave de prueba;
  scripts/bootstrap_demo.py solo con AUTH_DEV_MODE=true; fuera shared/seed_mandates.json y
  el kind system_seal (y su rama en /verify).
- Aplica P-08 (aegis_core.py, intelligent_issuer.py; run_demo.py reescrito como recorrido
  de punta a punta del flujo real que sale en verde o en rojo según el resultado real, sin
  "✅" fijos).
- La suite debe seguir verde sin ningún mandato precargado.
Commit: "refactor: sin seed ni legado; demo de punta a punta real".
```

### 7.3 — Logging, idioma y limpieza `⛔ requiere P-12`

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-7-higiene.
DECISIÓN P-12: <...>
- logging estructurado (logger por módulo, niveles, request id) en lugar de los print;
  nada de PII ni secretos en logs (test que lo comprueba en los flujos de auth).
- Mensajes de API y UI en el idioma de P-12; presentation.ts deja de traducir con regex.
- Colisión de rutas /audit/{id} con ids reservados; GET /mandates con un registro inválido
  no tumba la lista completa.
- Barrido de código muerto, imports sin uso, except Exception: pass y tipos LiveState
  incompletos en React; useEffect con dependencias correctas.
- frontend/.gitignore ignora .vite/.
Commit: "chore: logging, idioma consistente y limpieza final".
```

Cierre: PR → `main` con CI verde.

---

## 11. Fase 8 — Dependencias, CI y calidad estática

Rama: `fase-8-infra`.

### 8.1 — Dependencias y CI modernos

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-8-infra.
- Actualiza Vite a una versión mayor soportada y Vitest a la que la acompañe (cierra los
  advisories de esbuild/Vite/Vitest); revisa React/plugin compatibles. Revisa el changelog
  de cada major y reporta rupturas.
- Node del CI a 22 o 24 (LTS vigente); Python en matriz (3.13 y 3.14). Revisa la línea
  Starlette 0.52 vs 1.x que quedó anotada en requirements.txt y decide con evidencia.
- Mantén todo fijado (== y lockfile).
Commit: "build: dependencias y CI actualizados".
```

### 8.2 — Calidad estática y cadena de suministro

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-8-infra.
- ruff (lint + format) y mypy gradual (estricto en core/auth_*, mandate/, api/security.py);
  ESLint en el frontend. Arregla lo que marquen sin desactivar reglas a ciegas.
- pytest-cov y cobertura de Vitest con umbral en CI (fija el umbral en la cobertura real
  actual, no inventado).
- pip-audit y npm audit en CI; Dependabot; pre-commit opcional documentado.
Commit: "ci: lint, tipos, cobertura y auditoria de dependencias".
```

### 8.3 — Mandato firmado v2: presupuesto mensual firmado + recibo de escalación `⛔ requiere P-18`

**Verificación (navegador):** crear un mandato v2 con presupuesto, comprar hasta agotarlo, ver el rechazo y el gasto del mes en Mission Control.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-8-infra.
DECISIÓN P-18: spec firmada v2 ("agentbuyer:mandate:v2") con monthly_budget_cents; v1 sigue
verificando.
- mandate_signing_message v2 en Python y TS con monthly_budget_cents opcional (entero >0, en
  la moneda del mandato; mes calendario UTC, como ya aplica el engine). purpose
  "agentbuyer:mandate:v2". Vectores nuevos en shared/mandate_signing_vectors_v2.json con la
  llave del RFC 8032, leídos por pytest y Vitest. D-17 sigue: cualquier clave desconocida se
  rechaza en ambas versiones.
- El backend acepta v1 y v2 (el purpose dice cuál); los mandatos v1 ya guardados siguen
  verificando sin migrarse. Una firma v1 nunca verifica como v2 ni al revés.
- El wizard firma en v2 y ofrece el presupuesto mensual (opcional); la confirmación y
  Mission Control lo muestran con lo gastado en el mes.
- Una escalación aprobada por la persona envía recibo al dueño, igual que una compra
  aprobada sola.
TESTS: v1 y v2 verifican cada uno lo suyo; v2 con presupuesto agotado → la siguiente compra
se rechaza; el mismo mes y el cambio de mes con reloj inyectado; recibo tras aprobar una
escalación. Mutación: aceptar v2 sin presupuesto firmado, confundir v1 con v2, no enviar el
recibo.
Commit: "feat: mandato firmado v2 con presupuesto mensual; recibo de escalacion".
```

Cierre: PR → `main` con CI verde.

---

## 12. Fase 9A — Preparación del despliegue sin cuentas `requiere P-16`

Rama: `fase-9a-preparacion`. Todo lo que no requiere cuentas, sin bajar el nivel. Lo que sí las requiere es el 9B (sección 16b), al final.

**Verificación (navegador):** el ensayo de producción en local ("staging local"): backend sin `AUTH_DEV_MODE`, frontend compilado servido como estático y un SMTP local de captura; login con el código recibido por correo (en el capturador), enrolar, firmar, comprar, revocar y ver el recibo.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-9a-preparacion.
DECISIÓN P-16: cuota por usuario 20/día; tope global configurable, default 200/día.
- Dockerfile del backend (multi-stage, usuario no root, migraciones al arrancar,
  healthcheck) y job de CI que construye la imagen y la arranca con configuración de
  producción (sin AUTH_DEV_MODE, JWT_SECRET y SERVICE_API_KEY de prueba generados en el
  job) para un humo: /health, arranque que falla sin JWT_SECRET, ledger verificado.
- Tope global diario de P-16 (además de la cuota por usuario), persistente, con 429 claro.
- Llave del agente persistente: privada desde el entorno en producción (fail-closed si
  falta fuera de dev), generada solo en dev; documentado cómo generarla y rotarla.
- Modo local sin OpenAI, honesto: sin OPENAI_API_KEY la demo completa funciona con ofertas
  de demostración ROTULADAS como tales en la UI y en el ledger; nunca se presentan como
  búsqueda real. Con llave, búsqueda real. Test de ambos caminos.
- Ensayo de producción en local ("staging local"): backend en modo producción + frontend
  compilado como estático + SMTP local de captura; login con código recibido por correo,
  enrolar, firmar, comprar, revocar, recibo. Docker compose si hay Docker; si no, procesos
  locales y docker compose probado solo en CI (no instalar Docker Desktop).
- docs/DEPLOY.md agnóstico de proveedor: variables, generación de secretos, disco
  persistente, CORS, rotación de secretos, checklist de producción, y una sección por
  opción de host (backend con disco: Fly.io / Render / Railway; frontend estático:
  Cloudflare Pages / Netlify / Vercel). No configurar ningún proveedor concreto.
- Arreglo de paso: la etiqueta cruda "human_review" del panel de verificación.
Commit: "deploy: preparacion de produccion sin cuentas".
```

Cierre de fase normal (merge a `main`, CI verde, rama borrada).

---

## 13. Fase 10 — Evidencia medida

Rama: `fase-10-resultados`.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-10-resultados.
Paso 10.1: evidencia reproducible en docs/RESULTS.md, generada por scripts/benchmarks/ (un
comando la regenera completa).
AJUSTE (18 dic 2026): todo se mide en LOCAL; declara el hardware real y que todavía no hay
despliegue (las cifras en vivo llegan, si se quieren, en el 9B).
1. Latencia de /verify y de creación de mandato (p50/p95/p99, N fijo, hardware declarado:
   laptop Windows de 8 GB) y costo aislado de firma/verificación Ed25519.
2. Matriz de ataques: cada ataque (bypass de firma A–E, 12 tokens JWT inválidos, squatting
   por 4 vectores, replay de challenge/nonce, firma de otro dueño, llave revocada, montos
   negativos, categoría por substring, TOCTOU) → bloqueado sí/no + el test que lo prueba
   (enlace a archivo:línea). Se genera ejecutando los tests, no escrito a mano.
3. Comparación contra alternativas simples, mismo banco de ataques: (a) API key compartida
   / HMAC, (b) solo sesión bearer sin firma, (c) firma del servidor por el usuario (el
   diseño anterior). Qué ataques bloquea cada una.
4. Cobertura y conteo de tests por capa.
Commit: "docs: resultados medidos y reproducibles".
```

---

## 14. Fase 11 — E2E con Playwright (pruebas pesadas, al final)

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-11-e2e.
Paso 11.1: Playwright con Chromium real (WebCrypto Ed25519 nativo).
- Recorrido: login OTP (dev) → enrolar → firmar mandato → compra aprobada (búsqueda
  simulada en el backend de test) → oferta trampa escalada → revocar → compra rechazada →
  /audit/verify válido.
- Casos: recarga vuelve al login sin error; sesión expirada muestra el aviso; segundo
  usuario en el mismo navegador no ve ni usa la llave del primero.
- Job de CI separado (no bloquea el job rápido) y modo "humo" contra la URL en vivo sin
  crear basura (o con limpieza).
AJUSTE (18 dic 2026): Playwright corre contra el entorno local; el humo en vivo queda
escrito y se ejecuta en el 9B.
Commit: "test: e2e con Playwright del flujo completo".
```

---

## 15. Fase 12 — Documentación nivel Helada `⛔ requiere P-14`

Rama: `fase-12-docs`.

**Definición de terminado:** cada afirmación del README enlaza a código, test o resultado que la respalda; ninguna afirmación sin respaldo sobrevive.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-12-docs.
DECISIÓN P-14: <...>
Reescribe la documentación. Regla de oro: toda afirmación enlaza a su evidencia (archivo,
test o docs/RESULTS.md). Lo que no tenga evidencia se borra.

README.md:
1. El problema (agentes que compran por humanos) con fuentes reales citadas.
2. Qué hace AgentBuyer, en una pantalla, con captura/GIF del flujo real.
3. Cómo probarlo: local completo paso a paso, con y sin llave de OpenAI (incluye
   JWT_SECRET/AUTH_DEV_MODE), y una sección "En vivo" que dice claramente que está
   pendiente (9B), sin URL inventada.
4. Resultados medidos (resumen de RESULTS.md) y comparación con alternativas simples.
5. Arquitectura (diagrama mermaid del flujo REAL actual) y mapa del repo.
6. Seguridad: modelo de identidad (user/admin/service), firma humana, ledger; qué protege y
   qué NO (enlace a THREAT_MODEL.md).
7. IA responsable: qué decide el LLM y qué el código; qué datos salen hacia el proveedor.
8. Datos: catálogo/búsquedas, su origen y que no hay datos personales reales.
9. Límites honestos y siguiente paso (WebAuthn con attestation, Redis, pagos reales, etc.).
10. Origen y créditos (hackathon, equipo original) y licencia según P-14.
Quita badges y afirmaciones falsas (Merkle, "Zero Raw Card Exposure", repo de otra persona).

docs/:
- ARCHITECTURE.md reescrito al sistema actual.
- DECISION_LOG.md: corrige ADRs desactualizados y agrega los de este proyecto (D-01..D-14 y
  P-01..P-16 resueltas), cada uno con contexto, alternativas, decisión y consecuencias.
- THREAT_MODEL.md: activos, actores, superficie, y por cada amenaza la defensa y el test;
  incluye los límites conocidos (la sesión/correo es la raíz de confianza; un XSS puede usar
  la llave no extraíble mientras dure; el servidor no puede probar que la llave es no
  extraíble sin attestation).
- SECURITY.md (cómo reportar), LICENSE, CONTRIBUTING corto.
- PRESENTATION.md y slides.html: actualizar al sistema real o retirar (slides.html cita un
  demo/app.py que no existe).
- docs/PLAN.md: se queda en su sitio hasta cerrar el 9B (sigue en uso); entonces pasa a
  docs/history/ como registro del proceso.
P-14 sigue pendiente: sección de origen y créditos sí, LICENSE no.
Commit: "docs: documentacion completa con evidencia, modelo de amenazas y licencia".
```

---

## 16. Fase 13 — Auditoría de cierre y release

```
Lee docs/PLAN.md y aplica todas las reglas. En main actualizado.
Paso 13.1: SOLO LECTURA primero.
1. Repite la auditoría completa del inicio (autenticación y seguridad, bugs, arquitectura,
   tests, dependencias, calidad) sobre el código actual.
2. Cruza contra la lista original de hallazgos: para cada uno, estado = corregido (commit y
   test) / decidido y documentado (ADR) / abierto (por qué). Escríbelo en
   docs/history/audit-closure.md.
3. Si queda algo crítico o alto abierto, DETENTE y repórtalo: no hay release.
Si todo cierra: commit del documento con "docs: cierre de auditoria".
4. D-22: prepara las notas de release en docs/release/v1.0.0.md y DETENTE antes del tag.
```

René (en el 9B, con el despliegue verificado): tag `v1.0.0` con esas notas, descripción y topics del repo en GitHub, pin en su perfil y enlace desde el portafolio.

---

## 16b. Fase 9B — Despliegue en vivo (al final) `⛔ requiere P-13, P-16`

Rama: `fase-9b-deploy`. **Condición de ALTO hasta que René tenga las cuentas** (hosting del backend con disco, frontend estático, correo, OpenAI, DNS).

**Verificación de René:** abrir la URL pública desde el teléfono, iniciar sesión con un correo real, enrolar, firmar un mandato y hacer una compra.

```
Lee docs/PLAN.md y aplica todas las reglas. Rama fase-9b-deploy.
DECISIÓN P-13: <host backend, host frontend, dominio, correo>   DECISIÓN P-16: <tope global>
- Configuración del proveedor elegido a partir de lo preparado en el 9A (imagen, disco
  persistente, migraciones al arrancar, healthcheck) siguiendo docs/DEPLOY.md.
- Frontend estático con VITE_API_BASE de producción; CORS solo para ese origen.
- Producción con AUTH_DEV_MODE apagado, secretos generados y cargados por René, SMTP real.
- Workflow de despliegue que solo despliega con CI verde.
- Humo E2E en vivo (escrito en el 11.1) y cifras en vivo si se quieren.
- README: la sección "En vivo" con la URL real.
- Tag v1.0.0 con docs/release/v1.0.0.md (D-22); docs/PLAN.md pasa a docs/history/.
NO subas secretos al repo.
Commit: "deploy: despliegue en vivo".
```

---

## 17. Definición de terminado del proyecto

- [ ] Todo hallazgo de la auditoría original está corregido o decidido y documentado.
- [ ] El humano firma sus mandatos en su dispositivo; el servidor nunca firma por un usuario.
- [ ] Ninguna ruta que modifique estado o exponga datos privados es anónima.
- [ ] Estado persistente; ledger verificado al arrancar.
- [ ] CI con backend, frontend, lint, tipos, cobertura, auditoría de dependencias y E2E.
- [ ] Despliegue en vivo funcionando con correo real.
- [ ] `docs/RESULTS.md` reproducible con un comando.
- [ ] README con problema y fuentes, cómo probar (vivo y local), resultados contra alternativas, mapa del repo, datos con fuente, IA responsable, límites y siguiente paso, evidencia para cada afirmación, licencia y créditos.
- [ ] Release `v1.0.0`.

---

## 18. Bitácora de progreso

| Fecha | Paso | Commit | Tests (pytest / Vitest) | Notas |
|---|---|---|---|---|
| 2026-11-16 | 3.1 Enrolamiento del navegador | `eca397f` | 488 / 120 | Firma reproduce vectores de registro; 20 mutaciones detectadas |
| 2026-11-16 | 3.2 Spec del mandato firmado v1 | `065f1bf` | 669 / 215 | 7 vectores válidos, 23 inválidos; añade currency y off_session_consent (D-15, D-16) |
| 2026-11-16 | 3.3 Backend acepta mandatos firmados (doble vía) | `da4c784` | 756 / 215 | kind human / system_seal / legacy_client; binding de token; search_fields atados; llave revocada aún aprueba → 3.5 (P-01) |
| 2026-11-16 | Verificación del 3.3 (navegador) | `46e2f38` | 756 / 215 | Chromium headless: el wizard crea y compra igual (APPROVE); el check de firma dice "system seal". CI de la rama vía PR #1 (borrador): verde |
| 2026-11-16 | 3.4 El wizard firma el mandato | `58734f0` | 756 / 239 | Navegador (TZ America/Mexico_City): sin dispositivo no avanza; registrar → confirmar muestra "Nov 30, 2026, 11:59:59 PM CST (America/Mexico_City)" → "Signed on this device" → compra APPROVE con "cardholder signature"; otro email en el mismo navegador pide otra llave; la demo guiada enrola y firma sola en dev. Decisiones: montos como texto tecleado; off_session_consent elegible (por defecto sí); helper MandateSigner en conftest. Contrato de React: el alta congela el payload firmado (kind=human). 8 mutaciones detectadas (una pedía un caso DST nuevo: Sydney) |
| 2026-11-16 | 3.5 Exigir la firma humana | `9d51047` | 783 / 240 | POST /mandates sin firma → 422; el servidor ya no firma por usuarios; kind=system_seal solo para el seed (token emitido por el servidor y atado al hash); fuera legacy_client. P-01 (a): check signing_key_active en ambas líneas; DELETE /keys devuelve mandates_affected (la tarjeta lo muestra). P-02: fuera POST /mandates/create y las llaves humanas (_agent_key_registry para el agente). Decisión propia: también se retiró POST /adversarial/run (creaba mandatos sellados en el registro vivo, prohibido por el punto 1); la mecánica de require_service se prueba con una ruta de prueba hasta el 4.2. Sondeo permanente tests/test_mandate_signature_attacks.py (27). 12 archivos de tests migrados al helper que firma como el cliente. 8 mutaciones detectadas (3 pidieron tests nuevos). Navegador: el flujo manual y la demo siguen creando y comprando con firma del titular |
| 2026-11-16 | 3.6 Cierre de la Fase 3 | `65ff63c` (merge `06df819`) | 783 / 240 | docs/pr/fase-3.md (garantías con su test, cambios de contrato, migraciones, límites). Navegador, recorrido completo (TZ America/Mexico_City): login → registrar dispositivo → firmar → compra APPROVED ("cardholder signature") → revocar → compra REJECTED ("mandate revoked") → Audit con 18 eventos y GET /audit/verify valid=True; sin errores de consola. Pendientes vistos: la vista Audit muestra eventos de todos los usuarios (P-04, 4.1); GET /audit/verify es anónimo; el texto del agente dice "real search" aunque la búsqueda esté simulada (5.3); título de Mission Control en español (7.3) |
| 2026-11-16 | 4.1 Rutas de React con sesión y propiedad | `3466a2c` | 802 / 240 | /agent/run: dueño + cuota por usuario (20 cada 24 h, P-16; 429 + Retry-After; un 422 previo a buscar devuelve el uso). GET /audit: lo propio, admin todo (P-04). /disputes/file: dueño, el intento debe ser de ese mandato (cerraba un fraude de reembolso), evidencia sin eventos ajenos. GET /disputes: lo propio (decisión propia, misma regla que P-04). /audit/reset: admin + AUTH_DEV_MODE, si no 404; ruta duplicada fuera (P-05). Escalaciones: 409 también si la llave que firmó fue revocada; la línea estricta rechaza aprobar sobre mandatos no activos. get_trail_for filtra por attempt_id. React deja de llamar /audit/reset; la vista Audit dice "Your permissions' record" a un usuario. Contrato de React: +3 tests (las rutas exigen el token). 13 mutaciones detectadas. Navegador: flujo completo y demo guiada OK |
| 2026-11-16 | 4.2 /verify como verificación de servicio | `9712c55` | 823 / 240 | /verify exige credencial service (P-03); función interna verify_attempt para el agente. Anti-replay: nonce único por intento (se quema aunque el intento se rechace). Firma del agente verificada cuando el intento la declara (core/agent_keys.py; el agente firma sus intentos). Moneda exigida en TODO mandato. Demo: actos 4 y 5 por /agent/run con scenario ("trap_offer", "after_revocation"): oferta sintética rotulada, sin búsqueda web ni cuota, verificación sin efecto (nunca compra; evento scenario_verification, no disputable); after_revocation exige mandato revocado (409). Hallazgo: el acto 4 antiguo APROBABA la "trampa" (el firewall solo se activaba con palabras clave en español). React ya no llama /verify; guardián OpenAPI: ninguna ruta de React sin seguridad. 10 mutaciones detectadas. Navegador: demo de 5 actos completa con login (actos 2-3 APPROVE, acto 4 REJECT por el firewall, acto 5 REJECT por revocación), 0 llamadas a /verify desde el navegador. Pendiente (5.3): el resumen del firewall offline es un texto fijo que menciona "upgrade" y "48-hour hold" aunque la trampa sea otra |
| 2026-11-16 | Cierre de la Fase 4 | `6e482c7` (merge `9c8eef8`) | 823 / 240 | docs/pr/fase-4.md; PR #2 → main con CI replicado en limpio (Python 3.13 + npm ci) |
| 2026-11-16 | 5.1 Dinero exacto y reglas del engine | `fc9f9ec` | 879 / 240 | P-09: dinero en centavos enteros + moneda en mandato (lo firmado se guarda tal cual), intento (amount_cents, metadata.price_cents), live_state (amount_spent_cents), ledger (amount_cents) y ofertas (price_cents); core/money.py = única conversión de borde (la misma to_cents de la spec); seed y línea estricta (legado) convierten en su borde; React convierte solo al mostrar (y ya no redondea $139.99 a $140). Engine: REJECT para monto inválido, moneda distinta, mandato sin límite, sin categorías/comercios o condición desconocida; igualdad exacta normalizada ("*" explícito; lista vacía ya no es "cualquiera"). Gramática: campo ausente no cumple != ; topes de repetición, largo y profundidad. Línea A: un mandato PAUSADO aprobaba (hueco nuevo, cerrado). Agente: si nada cabe no intenta; misma regla que el engine (<= tope, < price_below). Contrato de React cambiado a propósito (forma en centavos; la escalación por el agente ahora es la del comercio fuera del mandato). 15 mutaciones detectadas (2 pidieron afinar tests que pasaban por la razón equivocada). Navegador: flujo completo y demo de 5 actos OK |
| 2026-11-16 | 5.2 Consumo atómico y presupuesto mensual | `bf5c80d` | 886 / 240 | reserve_purchase: verificar y consumir en UNA operación bajo el lock (estado vivo, usos de por vida, usos y presupuesto del mes); va al final de la verificación (después del firewall), así que nada rechaza después y no hace falta liberar. Si una compra simultánea gana el último uso, la perdedora se re-evalúa con el estado fresco (ESCALATE). 50 hilos contra max_uses=3 → exactamente 3; 30 hilos contra un presupuesto de 2 compras → exactamente 2. monthly_budget_cents por mes calendario UTC (justificado: el mandato firmado no declara zona y el corte debe ser verificable); contadores del mes aparte de live_state (la forma que lee React no cambia); max_uses = de por vida, max_executions_per_month = del mes. Decisión: la spec firmada v1 NO lleva monthly_budget (D-17); se aplica donde está declarado (seed, línea estricta). Las aprobaciones humanas de escalaciones consumen sin re-chequear (autorizan lo que el mandato no cubría). 6 mutaciones detectadas, incluida quitar el lock |
| 2026-11-16 | 5.3 Capa LLM honesta | `b03efe5` | 925 / 240 | P-15: core/llm.py, cliente único (Responses API, Structured Outputs, timeout y reintentos por entorno, fail-closed, sin claves ni cuerpos de error en logs). Modelo VERIFICADO hoy en la doc oficial: gpt-6-luna (default, OPENAI_MODEL). Hallazgo: el default anterior de la búsqueda, "gpt-5.6", no es un ID válido (la búsqueda real habría fallado siempre); gpt-4o/4o-mini/4.1-mini deprecados. Migrados firewall, juez, búsqueda y el auditor legado; fuera el parseo manual de .env. Firewall: corre en TODA compra aprobable (antes solo con palabras en español), ESCALATE escala en ambas líneas, fallo/veredicto desconocido → ESCALATE; heurística bilingüe con límites de palabra, sin el "10/20 = cargo", y resumen con lo realmente detectado. Juez sin substrings ("vale" ≠ "Valencia"). Identidad del comercio por dominio de la URL (no el nombre que afirma el LLM): el agente presenta el comercio del dominio; /verify rechaza un comercio que no coincide con la fuente. docs/design/responsible-ai.md: qué decide el LLM y qué el código. 11 mutaciones detectadas. Navegador: flujo completo y demo de 5 actos OK (el acto 4 ahora explica la trampa real) |
| 2026-11-16 | Cierre de la Fase 5 | `a518832` (merge `0f85984`) | 925 / 240 | docs/pr/fase-5.md; PR #3 → main con CI replicado en limpio (Python 3.13 + npm ci) |
| 2026-11-16 | Complemento P-15: presupuesto por request | `4e053bd` | 928 / 240 | Hallazgo propio al cerrar la Fase 5: el 5.3 aplicó timeout, reintentos y fail-closed, pero no el "presupuesto por request" de P-15. Ahora cada request lleva max_output_tokens (LLM_MAX_OUTPUT_TOKENS, default 2000) y una respuesta incompleta se descarta (fail-closed). .env.example documenta OPENAI_API_KEY, OPENAI_MODEL, LLM_* y la cuota del agente (no lo hacía), y deja de citar /adversarial/run (retirado en el 3.5). 2 mutaciones detectadas. El tope GLOBAL diario de P-16 sigue diferido al 9.1, documentado en core/quotas.py |
| 2026-11-16 | 6.1 Mapeo y diseño de persistencia | `7db1331` | 928 / 240 | Solo lectura. docs/design/persistence.md: inventario de 11 almacenes a persistir, 4 efímeros (P-10, con enganche a Redis) y 5 de legado que se retiran en el 7.2 sin migrarse; esquema (SQLAlchemy 2 Core + Alembic, UNIQUE de pubkey y PK de nonces en la base, triggers append-only, cabeza del ledger), repositorios con la firma pública actual y orden de migración con riesgo. Hallazgos: H1 replay de un intento capturado tras 24 h o tras un reinicio (el intento no lleva fecha firmada): alto, se resuelve en el 6.3; H2 doble decisión humana sin atomicidad; H3 /mandates/{id}/reset borra contadores firmados con solo una sesión y sin evento en el ledger: decisión P-17 para René, no bloquea; H4 truncar el final del ledger no se detecta; H5 docstring obsoleto. Decisiones de diseño: la cadena rota impide arrancar (no hay modo solo lectura); /audit/reset sale en el 6.3; la cuota del agente se persiste (control de costo, P-16) |
| 2026-11-16 | 6.2 Repositorios y migraciones | `07072c6` | 952 / 240 | SQLAlchemy 2.1.6 Core + Alembic 1.20.1 (2.1.7/2.1.8 tenían menos de dos semanas). core/db.py: DATABASE_URL obligatoria fuera de dev (la API no arranca sin ella), var/agentbuyer.db en dev (en .gitignore), pragmas foreign_keys/WAL/busy_timeout, write_tx = BEGIN IMMEDIATE en lugar de los locks; la app migra al arrancar. Migración 0001 escrita a mano: owner_keys (UNIQUE global de pubkey, CHECK de alg, dueño normalizado y largo), mandates (CHECK de status y contadores), mandate_signers (FK a la llave; human exige key_id), mandate_periods (una fila por mes), mandate_creation_nonces (la PK es el anti-replay). core/mandate_store.py y core/owner_keys.py conservan su API pública; la expiración se deriva al leer; el seed no se re-crea al reiniciar. Tests: base propia por test (copia de una plantilla migrada); 70 accesos a los diccionarios pasan a la API pública o a UPDATE reales que simulan manipulación de la base (tests/storage.py); 1 test cambia de contrato (borrar del registro una llave que firmó ya es imposible por FK, y se prueba eso; la rama del key_id desconocido se prueba sobre la función). Los tests de concurrencia ahora exigen que CADA intento simultáneo reciba respuesta (sin eso, quitar BEGIN IMMEDIATE sobrevivía: SQLite impedía el gasto doble, pero fallando la transacción). 12 mutaciones detectadas. Venv limpio 3.13: pip check OK, 952 verdes. Navegador con reinicio real del backend: la misma llave figura registrada, se firma sin re-registrar, el mandato anterior conserva uses_count 1 y vuelve a comprar (2); flujo completo y demo de 5 actos OK |
| 2026-11-16 | 6.3 Ledger persistente y anti-replay durable | `8a3f833` | 980 / 240 | Migración 0002: audit_ledger + ledger_head con triggers (sin UPDATE/DELETE desde la app; un INSERT solo entra si extiende la cabeza; la cabeza la avanza la base y no retrocede): H4 cerrado. La API verifica la cadena completa al arrancar y NO arranca si está rota (justificado en persistence.md §6); `python -m scripts.verify_ledger` diagnostica sin la API. H1: el intento trae created_at (formato canónico estricto, firmado por el agente), /verify lo exige (check attempt_fresh: 10 min + 2 de margen, antes de reservar el nonce) y el nonce vive en la base hasta que el intento ya se rechazaría por viejo. H2: escalation_decisions con PK por intento, en UNA transacción con la compra y su evento. Disputas y cuota del agente persistentes (la disputa y su DISPUTE_RESOLVED en una transacción). POST /audit/reset retirado (P-05). Redis: punto de enganche en api/auth.py y api/keys.py. Diferido al 9.1: llaves del agente (secreto de producción, P-13). Contratos de test cambiados: el orden de checks agrega attempt_fresh; /audit/reset pasa a no existir; 34 reset_trail() fuera (base por test). 12 + 2 mutaciones detectadas; 2 sobrevivieron al principio y revelaron tests débiles: el de doble aprobación con hilos no generaba carrera (TestClient serializa) y se reemplazó por uno determinista; el de formato de fecha usaba una fecha vieja, y al corregirlo apareció un bug real (strptime aceptaba "t"/"z" minúsculas), cerrado con un regex estricto. Navegador: reinicio real del backend, la historia de Audit y /audit/verify sobreviven (mismos bloques); con el archivo alterado el backend real no arranca (exit 3, motivo en el log) y la CLI marca el mismo eslabón; flujo completo y demo de 5 actos OK (los scripts de verificación esperaban un tiempo fijo y ahora esperan al veredicto, porque el panel revela un check más) |
| 2026-11-16 | Cierre de la Fase 6 | `be556de` (merge `14ed22b`) | 980 / 240 | docs/pr/fase-6.md; PR #4 → main con CI replicado en limpio (Python 3.13 + npm ci) |
| 2026-11-16 | 7.1 Webhooks, inbox y recibo | `c175c02` | 990 / 240 | P-06/P-07. Fuera: GET /inbox/messages (IMAP del Gmail), POST /notifications/send-ticket, POST /purchases/{id}/approve-exception y los webhooks de Stripe y del proveedor, más require_admin, que quedó sin uso, y los tipos de evento hitl_approved y settlement_completed. Hallazgo: los dos webhooks NO tenían autenticación (cualquiera escribía settlement_completed en el ledger, y el de viajes enviaba correos a la dirección que recibiera). Recibo: plantilla en archivo (templates/emails, Jinja2 3.1.6 con autoescape y StrictUndefined) con los datos reales (oferta, monto exacto, comercio por dominio, mandato, intento, evento del ledger) y sin nada inventado (antes: PNR, vuelo "a 3 días", mch_vuelaya/FLT-COR-130 fijos, "TOTAL PAID", "Fiscal receipt"); dice con honestidad que AgentBuyer aún no mueve dinero. Hallazgo: el HTML viejo metía la descripción de la oferta (texto del LLM) sin escapar; y el recibo iba a `human.email`, que manda el cliente sin firmar: ahora va al dueño verificado. SMTP configurable con timeout (SMTP_HOST/PORT/TIMEOUT_SECONDS) también para el OTP; un fallo de envío no rompe la compra. Tests de roles admin re-apuntados a lo que el rol concede hoy (ver todo en GET /audit). 8 mutaciones detectadas. Navegador: rutas retiradas → 404 en el servidor real; recibo renderizado en Chromium (el <script> de la oferta se ve como texto); flujo completo y demo de 5 actos OK |
| 2026-11-16 | 7.2 Sin seed; demo real; legado fuera | `1471d6a` | 959 / 240 | P-08, P-11, P-17. Fuera la línea estricta completa (core/verify.py, engine/state.py, core/dispute.py, core/merchant.py con su catálogo inventado, mandate/issue.py, mandate/adversarial_tests.py, aegis_core.py, mandate/intelligent_issuer.py, PurchasingAgent, /purchases/execute, /merchant/catalog, /merchant/flights, los modelos de shared/schemas que solo ella usaba y el token HMAC de consola), el seed (shared/seed_mandates.json, seal_seed_mandate, kind system_seal y su rama en /verify) y POST /mandates/{id}/reset. Migración 0003: firmante solo humano y con llave en la base; un mandato sellado de una base vieja queda revocado y sin firmante (no "activo" sin poder comprar). React: START DEMO en Mission Control vuelve al wizard y el acto 1 firma un mandato NUEVO; "RESET VIEW" pasa a "CLEAR VIEW" (solo la vista). Hallazgos: GET /mandates devolvía TODOS los mandatos del sistema a cualquier usuario autenticado, con payment_token ajenos (ahora: los propios; admin todos); el resolvedor de disputas de la línea de React daba "compra verificada y aprobada" a cargo del titular para un intento RECHAZADO (ahora exige una aprobación registrada). Antes de borrar la línea estricta se portaron sus garantías sin equivalente (tests/test_react_line_guarantees.py); los tests de presupuesto mensual pasan al nivel del almacén (límite documentado). scripts/demo_flow.py + scripts/bootstrap_demo.py (solo AUTH_DEV_MODE=true) + run_demo.py reescrito: recorrido real que sale en verde o rojo según lo que responde la API. Suite verde sin ningún mandato precargado. 7 mutaciones detectadas; 2 sobrevivieron al principio y revelaron tests débiles (el CHECK del firmante lo tapaba el NOT NULL de key_id; el rojo de run_demo fallaba en un paso anterior). Navegador: CLEAR VIEW no toca contadores; START DEMO firma un mandato nuevo y los actos 2-5 dan APPROVE, APPROVE, REJECT, REJECT; ninguna llamada a /reset ni a /verify; flujo completo y demo desde la portada OK |
| 2026-11-16 | 7.3 Logging, idioma y limpieza | `0fdb85b` | 939 / 243 | P-12. Logging: core/logging_config.py (logger por módulo, LOG_LEVEL, request id por petición en cada línea y en la cabecera X-Request-ID; un id entrante inseguro se reemplaza); fuera los print. Hallazgo: el envío del OTP escribía el EMAIL completo en el log; ahora va enmascarado, y un test recorre login, step-up, registro de llave, mandato y /verify con el log en DEBUG sin encontrar email, código, token ni firma. Idioma: ~210 textos del backend (checks, veredictos, historial, disputas, errores, logs, scripts de demo) pasan al inglés; presentation.ts deja de traducir con 120 regex; un guardián recorre los flujos y falla ante español en la respuesta; el navegador encontró 2 avisos en español que el escaneo estático no vio, más el título de Mission Control y lang="es" del index.html. Rutas: GET /audit/verify → GET /ledger/verify con sesión (chocaba con /audit/{mandate_id} y era anónimo). GET /mandates omite y registra un registro ilegible en vez de tumbar la lista. Limpieza: fuera engine/llm_judge.py (código muerto) y sign_payload/verify_signature del producto (solo los usaban tests, que pasan a tests/legacy_signing.py); pyflakes limpio en todo el repo; except silencioso → warning. React: MandateStatus incluye paused (un mandato pausado o vencido se mostraba LOADING); los listeners de teclado usan siempre el handler más reciente (había riesgo de estado viejo); frontend/.vite estaba versionado y sale (+ .gitignore). 8 mutaciones detectadas. Navegador: UI completa sin español, 18/18 respuestas con X-Request-ID, /ledger/verify anónimo → 401, flujo completo y demo de 5 actos OK |
| 2026-12-17 | Cierre de la Fase 7 | `59b4fce` (merge `d3aa6dc`) | 939 / 243 | docs/pr/fase-7.md; PR #5 → main con CI replicado en limpio (Python 3.13 + npm ci) |
| 2026-12-18 | Resumen R10 de la Fase 7; P-18 y paso 8.3 en el plan | `4c7768f` | 939 / 243 | R10 de la Fase 7. (1) 7.1: fuera webhooks, approve-exception, inbox IMAP, send-ticket y require_admin; recibo con plantilla Jinja2 (autoescape) y datos reales, enviado al dueño verificado; SMTP con timeout. 7.2: fuera la línea estricta, el seed, system_seal y /mandates/{id}/reset; migración 0003 (solo firmantes humanos); run_demo.py, scripts/bootstrap_demo.py y scripts/demo_flow.py; START DEMO firma un mandato nuevo y CLEAR VIEW solo limpia la vista. 7.3: logging con request id, API y UI en inglés, GET /audit/verify → GET /ledger/verify con sesión, código muerto fuera. (2) 980 / 240 → 939 / 243: la baja son los tests de la línea estricta borrada; sus garantías sin equivalente se portaron a tests/test_react_line_guarantees.py. Mutación 8 + 7 + 8, todas detectadas al final. (3) Recibo sin PNR ni calendario (no hay reserva real); /ledger/verify con sesión; tests del presupuesto mensual al nivel del almacén; scripts de demo en inglés. (4) No verificado: entrega por SMTP real (solo SMTP simulado y plantilla en Chromium); ESLint (8.2). (5) Pendientes: presupuesto mensual sin declarante (→ P-18, 8.3); una escalación aprobada por la persona no envía recibo (→ 8.3); el historial previo al 7.3 sigue en español (ledger append-only). (6) Navegador: rutas retiradas → 404; START DEMO firma uno nuevo y los actos 2-5 dan APPROVE, APPROVE, REJECT, REJECT; UI sin español; 18/18 con X-Request-ID; sin errores de consola. Hallazgos de seguridad corregidos: webhooks sin autenticación, HTML del recibo sin escapar, GET /mandates con mandatos ajenos, disputas que culpaban al titular de intentos rechazados, email completo en el log del OTP |
| 2026-12-18 | 8.1 Dependencias y CI modernos | `1e3c3dc` | 939 / 243 | Frontend: Vite 5.4.21 → 8.4.1, Vitest 3.2.7 → 5.1.2, @vitejs/plugin-react 4.7.0 → 6.3.1 (React 18.3.1 sigue: plugin-react 6 no la restringe; React 19 no lo pide el paso). Regla propia de cadena de suministro: la última versión con ≥ 14 días publicada (8.4.2-8.4.4 tenían < 2 semanas). npm audit: 8 advisories (3 críticos de tinypool vía Vitest 3, source-map-js alto, semver, postcss-selector-parser) → 0. package.json pasa de rangos ^ a versiones exactas (el lockfile manda igual; ahora el manifiesto también). Rupturas revisadas en las guías oficiales (Vite 6/7/8, Vitest 4/5, plugin-react 5/6): la config no usaba esbuild/rollupOptions/babel/vi.mock/test.sequential y todos los `.rejects` van con await; build.target sube a Chrome 111/Safari 16.4 (sin efecto: Ed25519 en WebCrypto exige navegadores más nuevos). Única ruptura: tipos de vi.fn en Vitest 5 (enrollment.test.ts, mock tipado con la firma real del handler). Python: pip-audit encontró 16 advisories en 4 paquetes del lock: Starlette 0.52.1 (10, arreglados solo en 1.x), anyio 4.12.1, PyJWT 2.14.0 (los tokens de sesión) y certifi → Starlette 1.10.0, anyio 4.16.0, PyJWT 2.15.1, certifi 2026.11.20; pip-audit limpio. Decisión Starlette con evidencia: (A) FastAPI 0.135.1 + Starlette 1.10.0 = 939 verdes con DeprecationWarning como error en 3.13 y 3.14 (la nota vieja de 'include_router/anyio' ya no se reproduce); (B) FastAPI 0.165.1 = 939 verdes pero añade opentelemetry-api, que no usamos y emite DeprecationWarning al importarse → A. pytest.ini: DeprecationWarning = error (mutación: un test que la emite falla). CI: Python en matriz 3.13 y 3.14; Node 20 (fin de vida abr 2026) → matriz 24 y 26 (24 por el plan; 26 es la LTS activa desde el 28 oct 2026); actions checkout/setup-python/setup-node v4/v5 → v7. Navegador: dev server de Vite 8 y bundle de producción (vite preview, Rolldown): flujo, START DEMO con actos APPROVE, APPROVE, REJECT, REJECT, UI sin español, 18/18 con X-Request-ID, sin errores de consola. Node 26 solo se verifica en el CI (local: 24.12) |
| 2026-12-18 | 8.2 Calidad estática y cadena de suministro | `47b2745` | 950 / 243 | Python: ruff 0.17.6 (por defecto + pycodestyle + bandit S; pyproject.toml) y `ruff format` sobre todo el repo (80 archivos, sin cambio de comportamiento: 939 verdes antes y después); excepciones razonadas y acotadas: E501 (el largo lo decide el formateador), S101/S105/S311 solo en tests, E402 solo en api/main.py (load_dotenv antes de importar), B008 con las llamadas de FastAPI declaradas inmutables; cada noqa lleva su porqué (catch-all fail-closed del engine y la gramática, catch-all de envío de correo que solo registra el tipo para no volcar el email en un traceback, secreto solo-dev del JWT, constante de la migración 0002 ya aplicada). Arreglos reales que pidió bandit: Jinja con select_autoescape explícito (y un test nuevo: el texto plano del recibo NO se escapa; la mutación default=True sobrevivía), HttpTransport de la demo solo acepta http(s) antes de urlopen (+5 tests). mypy 2.4.1 gradual: base con check_untyped_defs en todo el producto; estricto en core.auth_config, core.auth_tokens, mandate.* y api.security. Hallazgo: `strict = true` dentro de un override se aplica a TODO el proyecto en mypy 2.x (177 errores fuera de la lista), así que el override lista las banderas una por una. 35 errores reales resueltos sin cast ni ignore: is_cents pasa a TypeGuard[int] (no TypeIs: un entero negativo da False sin dejar de ser int); exponentes NaN/Inf de Decimal rechazados explícitamente en la canonicalización y la spec; _check_price_below ya no compara con un límite inválido (+5 tests); /verify rechaza un APPROVE sin monto válido antes del firewall y de la reserva, y cada paso vuelve a rechazar por su cuenta (+1 test; al reestructurar, una versión intermedia con `and amount is not None` habría sido fail-open si alguien quitaba la guarda: se corrigió); dueño None en POST /mandates → 403 explícito; lecturas imposibles tras insertar/revocar con error explícito. Frontend: ESLint 10.16 + typescript-eslint 8.74 (recommendedTypeChecked) + react-hooks 7.1.1: 39 hallazgos, cero reglas apagadas (y se quitó el único eslint-disable que había). Arreglos: cargas de Mission Control, My purchases, Audit y la tarjeta de llave tocan estado solo en callbacks de la respuesta y nunca tras desmontar o cambiar de cuenta (antes una lectura tardía de la cuenta anterior podía pisar la nueva); App monta Mission Control y My purchases con key = mandato; caída de sesión, carteles de la demo y cambio de cuenta se ajustan durante el render en vez de en efectos; refs escritos en render → hook useLatest (layout effect); rechazos de IndexedDB con Error en vez de null; mock tipado. Cobertura con umbral = medida real redondeada hacia abajo: backend 89,22 % con ramas (fail_under 89); Vitest 31,45/22,91/29,31/31,91 (umbrales 31/22/29/31): la lógica de src/lib ronda el 80 %, los componentes React están en 0 % (tests en Node sin DOM; los cubre el navegador y, desde la Fase 11, el E2E). Cadena de suministro: job supply-chain con pip-audit 2.10.1 (lock aparte, requirements-audit.txt) y npm audit, ambos limpios; actions fijadas por SHA; permissions: contents: read; Dependabot (pip, npm con grupos vite/eslint, actions); .pre-commit-config.yaml opcional con hooks locales (sin dependencias nuevas), documentado en el README. Mutaciones: ESLint (setState en efecto), ruff (default mutable), mypy (TypeGuard[str]), umbrales de cobertura (pytest y Vitest), autoescape, esquema http(s), guarda de monto y de price_below: todas detectadas. CI replicado en venv limpio 3.13: pip check, ruff, format, mypy, 950 verdes con 89,22 %; npm ci, lint, build, 243 con cobertura, audits limpios. Navegador (Vite 8 dev): flujo y demo de 5 actos (APPROVE, APPROVE, REJECT, REJECT), UI sin español, 18/18 X-Request-ID; guion nuevo del 8.2: REFRESH de My purchases y Audit, 401 → aviso y wizard en el paso 1, otra cuenta en el mismo navegador ve su llave REQUIRED y no el mandato de A, cartel del wizard y del acto (se oculta solo a los ~4,4 s); sin errores de consola salvo el 401 forzado |
| 2026-12-18 | 8.2 arreglo del CI | `eacaa60` | 950 / 243 | El job ruff + mypy falló en Linux con EXE001: run_demo.py tiene shebang pero no el bit ejecutable en git (ruff no revisa permisos en Windows, por eso no salió en la réplica local). Es un script que se ejecuta: se marca 100755 en git en vez de quitar el shebang |
| 2026-12-18 | 8.3 Mandato firmado v2 + recibo de escalación | `45d3c0d` | 1017 / 275 | P-18. Spec v2 (`agentbuyer:mandate:v2`) en Python y TS: v1 + `constraints.monthly_budget` opcional (monto como max_amount_per_purchase) firmado como `monthly_budget_cents` (entero > 0); `null` o 0 se rechazan (para no tenerlo, se omite). D-17 en ambas versiones; v1 con presupuesto → 422. El `purpose` va en los bytes firmados y en el cuerpo (sin él, v1); el documento guardado lo conserva y uno anterior al 8.3 sin `purpose` se lee como v1 (verifica sin migrar). shared/mandate_signing_vectors_v2.json: 5 vectores + 11 inválidos, RFC 8032, leídos por pytest y Vitest (mismos bytes y firmas en los dos lados; v2 sin presupuesto = v1 con otro purpose, byte a byte). El wizard firma v2 y ofrece el presupuesto (opcional, vacío por defecto); la confirmación lo dice; Mission Control ("THIS MONTH (UTC)") y My purchases muestran lo gastado en el mes contra el presupuesto: las lecturas de mandatos traen `month_usage` (cambio de contrato deliberado, R4). Recibo de escalación: /verify guarda en la verificación ESCALATE los datos del recibo (comercio, nombre, moneda, descripción, URL; el agente ahora firma `merchant_name` en el intento) y approve_escalation lo envía al dueño verificado DESPUÉS de la transacción (un fallo de SMTP no deshace la decisión), con el texto "you approved this purchase when Saturday asked for your review" (R12); helper común `deliver_purchase_receipt`. **Decisión propia:** con el presupuesto agotado la compra siguiente NO se aprueba sola y no consume nada, pero el veredicto es ESCALATE (decide la persona), no REJECT: es la semántica del 5.2 para todo límite del engine, con test de que una aprobación humana puede superar el presupuesto a propósito; en el navegador la persona la rechaza y queda REJECTED. Una escalación registrada antes del 8.3 (sin datos de compra) se aprueba pero no inventa recibo. Mutaciones: 15 en Python (v2 sin firmar el presupuesto, v1 con presupuesto, reconstrucción sin presupuesto, presupuesto 0, sin purpose leído como v2, purpose del cuerpo ignorado, payload siempre v1, cualquier purpose, purpose no guardado, sin recibo, recibo "lo aprobó Saturday", escalación sin datos de recibo, recibo al human.email, engine sin presupuesto, month_usage de por vida) y 5 en TS: todas detectadas. Navegador: v2 con presupuesto 240 → 2 compras APPROVED ($240 of $240) → la 3.ª NEEDS APPROVAL con el check Monthly budget en rojo → DECLINE → REJECTED; My purchases "$240 of $240"; 7.2 y 8.2 sin regresiones |
| 2026-12-18 | Cierre de la Fase 8 | `03585e4` (merge `d87592c`) | 1017 / 275 | docs/pr/fase-8.md; PR #6 → main con CI replicado en limpio desde `git archive HEAD` (Python 3.13 + requirements-dev, npm ci) |
| 2026-12-18 | Plan: Fase 9 dividida en 9A/9B; D-21, D-22; P-16 ajustada | `9efe1dc` | 1017 / 275 | Pedido de René: sin cuentas de hosting ni llave de OpenAI por ahora. Nuevo orden 9A → 10 → 11 → 12 → 13 → 9B. D-21 (presupuesto agotado = ESCALATE) y D-22 (sin tag v1.0.0 sin despliegue en vivo verificado). P-16: 20/día por usuario y tope global 200/día por defecto. Ajuste propio: docs/PLAN.md no se mueve a docs/history/ en el 12.1 porque la 13 y el 9B lo siguen usando; se mueve al cerrar el 9B |
| 2026-12-18 | Dependabot: cooldown de 14 días y PRs #7–#16 | `6d31f50` (merge `ffb9383`, PR #17) | 1017 / 275 | `cooldown: default-days: 14` en pip, npm y github-actions (doc oficial: 1–90 días; solo actualizaciones de versión, las de seguridad no esperan). Regla aplicada a cada PR con la fecha real de publicación (corte: publicada ≤ 4 dic 2026). **Mergeados** (≥ 14 días y CI verde), agrupados en una rama porque truststore y typing-inspection tocan líneas contiguas de requirements.txt: #8 httptools 0.9.0 (9 oct), #10 typing-inspection 0.4.5 (4 nov), #11 truststore 0.10.5 (12 oct), #12 httpx 0.29.0 (26 nov); verificado en venv 3.13 limpio (pip check, 1017 verdes, pip-audit limpio). **Cerrados con comentario:** por cooldown #7 uvicorn 0.57.0 (14 dic, 4 días), #9 vite 8.4.4 (15 dic), #13 eslint 10.17.0 (11 dic) + typescript-eslint 8.76.0; por CI rojo (mayores que piden migración, fuera del plan) #14 TypeScript 7.0.2, #15 react-dom 19 sin react 19, #16 Tailwind 4. Dependabot no vuelve a proponer una versión cerrada: propone la siguiente cuando cumpla el cooldown; las mayores quedan anotadas como pendientes |
| 2026-12-18 | 9A Preparación del despliegue sin cuentas | `fa1a84a` | 1073 / 279 | Imagen del backend (`Dockerfile`): multi-stage, base python:3.13-slim fijada por digest (publicada el 24 nov, ≥ 14 días), uid 10001, solo `/data` escribible, HEALTHCHECK a /health, `PORT` y `FORWARDED_ALLOW_IPS` por variable; la app migra y verifica el ledger al arrancar. Node 24-slim tenía 9 días: no hay Node en ninguna imagen (el frontend se compila fuera). **P-16:** tope global `AGENT_RUN_GLOBAL_DAILY_CAP` (default 200/24 h) en la misma tabla `quota_usage`, decidido con la cuota del usuario en UNA transacción (`consume_together`: ninguna gasta si la otra rechaza); 429 con `Retry-After` y un detalle distinto para el tope global; se devuelve ante 422 y ante 409. **Llave del agente:** `AGENT_SIGNING_KEY` (64 hex) obligatoria fuera de dev, mal formada no arranca ni en dev; efímera solo en dev; fuera de dev el servidor solo firma como `agt_saturday` (un mandato que nombra otro agente → 409 antes de buscar, sin gastar cuota); `scripts/generate_agent_key.py`; pública en el log de arranque. **Sin OpenAI, honesto:** `OFFER_SOURCE` auto|web|demo (`core/offer_source.py`): sin llave, tres ofertas de DEMOSTRACIÓN deterministas de los comercios del mandato en dominios reservados `*.example` (dos caben, una no), rotuladas "Demo offer — not from a real search"; recorren el mismo camino (firma, /verify, presupuesto); la corrida dice "DEMO … not a real search", el ledger guarda `offer_source` en agent_run y purchase_completed, el recibo lleva "DEMO OFFER" (también tras aprobar una escalación); `web` sin llave no arranca; `GET /agent/offer-source` para que la UI no prometa una búsqueda real. UI: aviso "Demo mode", rótulo "Demo offer" en cada tarjeta y copy según la fuente. La suite sigue en el camino web con la red simulada (solo la decisión de fuente cree que hay llave; el firewall ve la configuración real). **SMTP_SECURITY** ssl|starttls|none (none: sin login y solo hacia loopback o un servicio sin puntos; si no, no arranca). **Staging local** con Docker Desktop (ya instalado; se arrancó, no se instaló): compose con API en modo producción (read_only, cap_drop ALL), nginx-unprivileged con `frontend/dist` y Mailpit; `scripts/staging_smoke.py` (caja negra: login con código leído del capturador, step-up y registro con prueba de posesión, mandato v2 firmado, compra demo, recibo, frontera de /verify, revocar → REJECT, ledger) 10/10 en local; reinicio conserva datos (8 eventos verificados); la imagen no arranca sin JWT_SECRET, sin AGENT_SIGNING_KEY, con OFFER_SOURCE=web sin llave ni con SMTP en claro a un host público. Job de CI `docker-staging` que hace todo eso con secretos de prueba enmascarados. Dependabot: ecosistemas docker y docker-compose con cooldown. `docs/DEPLOY.md` agnóstico (variables, secretos, disco, CORS, rotación, checklist, Fly.io/Render/Railway, Cloudflare Pages/Netlify/Vercel, DNS, staging local). Arreglos de paso: etiqueta "human_review" → "Your review" y ninguna regla sin etiqueta se ve cruda; detalle "Agente autorizado." → "Authorized agent." (R14); displayName capitalizaba frases enteras ("Vuelaya Matches The Offer'S Domain"); el toast decía "Payment approved" sin mover dinero → "Purchase authorized" (R12). Fixtures de 5 tests pasan de `agt_test` al agente de la plataforma. 19/19 mutaciones detectadas. Navegador contra staging: login con el código del correo (sin "Use it"), dispositivo con step-up por correo, compra APPROVED con aviso demo y 3 rótulos, recibo DEMO OFFER en el capturador, revocar → REJECTED, Audit sin "human_review" ni español, sin errores de consola |
| 2026-12-18 | 9A Arreglo del CI y cierre de fase | `7fcb495`; cierre `cde5bca` (merge `353a8b2`, PR #27) | 1079 / 279 | Primer CI de 9A en rojo en dos tareas: (1) pytest, porque la cobertura cayó a 85,51 % (umbral 89) al entrar scripts/staging_smoke.py, que solo corría en el job de Docker. No se bajó el umbral: el humo acepta cliente y buzón inyectados y corre en pytest contra la app en modo producción con un capturador SMTP en memoria (+ MailpitMailbox con MockTransport, + generate_agent_key en proceso) → 90,03 %. (2) docker-staging: el humo usa httpx, que no está en el lock de runtime (OpenAI 3.x usa httpx2) → el job instala requirements-dev. Segundo intento: 7/7 verde. Resumen en docs/pr/fase-9a.md. Réplica limpia (git archive, venv 3.13): pip check, ruff, format, mypy, 1079 con 90,03 %, pip-audit; npm ci, lint, build, 279 con cobertura, npm audit: todo limpio |
| 2026-12-18 | 10.1 Evidencia medida y reproducible | `4491157` + `7f32c59` (merge `5beba2c`, PR #30) | 1103 / 279 | `python -m scripts.benchmarks.run_all` regenera `docs/RESULTS.md` completo (+ `docs/results/results.json`) en ~2 min, todo en LOCAL (i5-10210U 4C/8T, 7,8 GB, Windows 11; sin despliegue todavía). (1) Latencia de la app real en modo producción en proceso, N=500: /mandates y /verify ~10-13 ms p50; Ed25519 verificar ~0,10 ms. (2) Matriz de 24 ataques generada EJECUTANDO 78 casos con un plugin de pytest (bloqueado = todos sus casos verdes; un test que falta cuenta como no bloqueado): A–E definidos aquí sobre el sondeo de firma; 13 JWT inválidos (el plan pedía 12). (3) Comparación con modelos de referencia ejecutables con cripto real: HMAC 3/6, bearer 0/6, servidor firma 2/6, AgentBuyer 6/6, con los límites declarados. (4) Cobertura por capa y tests por directorio, Vitest por grupo. tests/test_benchmarks.py (24) y test que exige RESULTS.md == render(results.json). Mutaciones del generador 8/8 muertas. Hallazgo para la 13: engine/grammar.py al 50 % (la spec firmada no admite expresiones; revisar si es código muerto) |
| 2026-12-18 | 11.1 E2E con Playwright | `547e638` (merge `a8861ce`, PR #31) | 1105 / 279 / 4 E2E | @playwright/test 1.65.2 (publicada el 1 dic, ≥ 14 días) y @types/node 24.19.4, fijadas exactas; la app conserva solo tipos de navegador (`types: []`, probado que `process` no compila). Chromium real contra el backend REAL (frontend/e2e/backend.mjs: uvicorn, base SQLite nueva, AUTH_DEV_MODE, OFFER_SOURCE=demo; sin OpenAI) y el bundle compilado con vite preview. Recorrido: login → registrar el dispositivo → firmar → compra APROBADA (ofertas demo rotuladas) → segunda compra sobre el presupuesto mensual ESCALADA y aprobada por la persona (D-21) → trampa de la demo (acto 4) → revocar → compra RECHAZADA → GET /ledger/verify válido, sin errores de consola. DESVÍO DEL TEXTO DEL PLAN: el plan decía "oferta trampa escalada"; desde 4.2/5.3 la trampa (gift card, equivalente de efectivo) la RECHAZA el firewall, verificado en navegador en 4.2 y 7.2. El E2E afirma ese comportamiento real y cubre la escalación con decisión humana donde el producto la usa (D-21). Casos: recarga → login sin sesión ni aviso; sesión vencida (page.clock, sin esperas reales) → suelta el mandato y muestra el aviso; dos personas en el mismo navegador: la segunda no ve la llave de la primera, registra la suya, GET /keys de cada una solo trae la propia y la primera recupera la suya. El backend del E2E fija AUTH_OTP_RESEND_COOLDOWN_SECONDS=1 (reingreso del mismo correo; el enfriamiento lo prueban los tests del backend). Humo de navegador e2e/smoke.spec.ts (para 9B): solo lectura sin buzón (salud, fuente, 401 anónimos, CORS, cabeceras de nginx.conf, bundle → este API, SPA) y flujo completo con el código por correo si hay Mailpit. CI: job `e2e` aparte y humo de navegador en `docker-staging` contra el staging en modo producción. Test: toda acción de todo workflow fijada por SHA. Mutaciones del producto que el E2E detecta: 6/6 (llave compartida, sin expiración, demo sin rótulo, firewall ciego, revocación, D-21); quitar UNA sola capa de la revocación sobrevive porque la reserva atómica vuelve a comprobar el estado (defensa en profundidad); sin las dos, el E2E ve APPROVED. Hallazgo arreglado en la prueba: la demo avanza sola a los 15 s y el cartel del acto se oculta a los 4,5 s; el E2E pausa la demo y usa "Next act". 3 corridas seguidas: 12/12 |
| 2026-12-18 | Hallazgo: búsqueda pagada sin cuota | (este commit) | 1103 / 279 / 4 E2E | Encontrado al inventariar las rutas para la Fase 12: `POST /merchant/search` lanzaba la búsqueda web REAL (OpenAI, con costo) para cualquier sesión, SIN la cuota por persona ni el tope global de P-16 y sin respetar `OFFER_SOURCE=demo`. La interfaz no la usaba. Severidad alta en cuanto haya llave (9B): cualquier cuenta podía vaciar el presupuesto de OpenAI esquivando P-16. Se retira (precedente P-02, P-06 y 7.2: una ruta sin uso que se salta un control sale): fuera `api/merchant.py` y su router; la búsqueda solo ocurre dentro de `POST /agent/run`, que consume las dos cuotas antes de buscar. Tests: la ruta da 404/405 y no llama a la búsqueda ni figura en OpenAPI; guardián estático: solo `core/agent_loop.py` llama a `search_merchant_offers` desde `api/` y `core/`. Nueva fila en la matriz de ataques (familia Costo). Mutaciones: devolver la ruta → 2 tests fallan; otra ruta que llame a la búsqueda → el guardián falla. 1105 → 1103: salen los 2 tests que probaban la ruta y entran los 2 que prueban su ausencia; también salen sus 2 filas de la tabla de autorización de rutas internas |
