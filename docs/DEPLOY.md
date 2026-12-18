# Desplegar AgentBuyer

Esta guía no depende de ningún proveedor. El backend es **una imagen de contenedor**
(`Dockerfile`) con **un disco persistente** para SQLite. El frontend es **un sitio
estático** (`frontend/dist`). Las variables de entorno son la única configuración.

> **Estado (Fase 9A, 18 dic 2026).** Todavía no hay despliegue en vivo. Todo lo de esta
> guía está probado en **staging local** (docker compose, en modo producción) y en el
> CI, que construye y prueba la imagen en cada PR. El despliegue real es la Fase 9B y
> necesita cuentas que el proyecto aún no tiene (ver "Checklist de producción").

## 1. Qué se despliega

| Pieza | Artefacto | Necesita |
|---|---|---|
| API (FastAPI) | Imagen `Dockerfile` (Python 3.13, multi-stage, uid 10001) | Disco persistente montado en `/data`, variables de la sección 2, HTTPS delante |
| Frontend (React/Vite) | `frontend/dist` (estático) | `VITE_API_BASE` **al compilar**; fallback de SPA a `index.html` |
| Correo | Un servidor SMTP transaccional | Remitente verificado (SPF/DKIM/DMARC) |
| Búsqueda real (opcional) | Cuenta de OpenAI | `OPENAI_API_KEY` y un límite de gasto en esa cuenta |

Al arrancar, la API valida toda su configuración. Después **migra la base** (Alembic,
`core/db.py`) y **verifica el ledger completo**. Solo entonces sirve. Si algo falla,
termina con `AgentBuyer API cannot start: …` (fail-closed) y no sirve nada.

## 2. Variables de entorno (backend)

La referencia completa, con comentarios, está en `.env.example`.

| Variable | Producción | Qué pasa si falta o es inválida |
|---|---|---|
| `JWT_SECRET` | **Obligatoria**, ≥ 32 bytes aleatorios | No arranca |
| `AGENT_SIGNING_KEY` | **Obligatoria**, Ed25519 privada en 64 hex | No arranca (sin ella o mal formada) |
| `DATABASE_URL` | `sqlite:////data/agentbuyer.db` (ya es el default de la imagen) | Fuera de dev, sin ella no arranca |
| `SERVICE_API_KEY` | Recomendada (≥ 16 bytes; varias separadas por comas) | Sin ella, `/verify` rechaza todo (401); si es corta, no arranca |
| `SMTP_USER`, `SMTP_PASS` | **Obligatorias** para poder iniciar sesión | `/auth/email/start` responde 503 y no emite códigos usables |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_SECURITY` | Las de tu proveedor (`ssl`/465 o `starttls`/587) | `none` hacia un host público: no arranca |
| `CORS_ALLOWED_ORIGINS` | El origen **exacto** del frontend (`https://app.tu-dominio`) | El navegador bloquea las llamadas |
| `OFFER_SOURCE` | `web` si hay búsqueda real; `auto`/`demo` si no | `web` sin `OPENAI_API_KEY`: no arranca |
| `OPENAI_API_KEY` | Solo con búsqueda real | Sin ella: ofertas de demostración rotuladas |
| `AGENT_RUN_QUOTA_PER_USER` | Default 20 corridas/24 h por usuario (P-16) | Valor inválido: error al cargar |
| `AGENT_RUN_GLOBAL_DAILY_CAP` | Default 200 corridas/24 h **en total** (P-16) | Al agotarse: 429 con `Retry-After` |
| `ADMIN_EMAILS` | Emails de operación (opcional) | Sin admins |
| `FORWARDED_ALLOW_IPS` | IPs del proxy del host (ver la sección de tu host) | Se ignoran los `X-Forwarded-*` |
| `PORT` | Lo inyectan Render y Railway; default 8000 | — |
| `AUTH_DEV_MODE` | **Ausente.** Nunca `true` en producción | Con `true` se exponen los códigos OTP |

Variable del **frontend**, que se resuelve **al compilar**: `VITE_API_BASE=https://api.tu-dominio`.

## 3. Generar los secretos

Genera una vez **por entorno** (staging ≠ producción) y guarda el valor solo en el gestor
de secretos del host. Nunca en el repo, en un `.env` commiteado, en un chat ni en un
ticket.

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # JWT_SECRET
python -c "import secrets; print(secrets.token_urlsafe(32))"   # SERVICE_API_KEY
python -m scripts.generate_agent_key                            # AGENT_SIGNING_KEY (+ su pública)
```

`generate_agent_key` imprime la privada (`AGENT_SIGNING_KEY=…`) y la **pública**. La
pública no es secreta: anótala en el registro de rotaciones. La API escribe sus primeros
16 caracteres en el log de arranque (`agent signing key loaded (public key …)`), y así
se puede confirmar qué llave está usando cada entorno.

## 4. Disco persistente

- SQLite vive en `/data/agentbuyer.db`. El directorio `/data` es el **único** escribible
  de la imagen; el resto es de solo lectura (staging lo corre con `read_only: true`).
- Monta un volumen persistente en `/data`. Sin volumen, cada despliegue empieza con
  una base vacía: se pierden mandatos, compras y el ledger.
- Corre **una sola instancia** de la API (un solo escritor de SQLite, ver
  `docs/design/persistence.md`). No actives el autoescalado horizontal.
- Respaldos: una copia del archivo hecha con la API detenida, o `sqlite3 agentbuyer.db
  ".backup out.db"` en caliente. Después de restaurar, `python -m scripts.verify_ledger`
  debe dar OK antes de volver a servir.

## 5. CORS y orígenes

- `CORS_ALLOWED_ORIGINS` es una lista explícita: el origen del frontend, con esquema y
  sin barra final. Nunca `*` (va con credenciales).
- Si el frontend tiene un dominio propio y además el del host (p. ej. `*.pages.dev`),
  incluye solo el que usan las personas.
- El frontend se compila contra la URL pública del API (`VITE_API_BASE`). Si cambia esa
  URL, hay que **recompilar** el frontend.

## 6. Rotación de secretos

| Secreto | Cómo rotar | Efecto |
|---|---|---|
| `JWT_SECRET` | Reemplazar y reiniciar | Todas las sesiones se cierran; cada persona vuelve a entrar con un código. Rotar ante cualquier sospecha |
| `SERVICE_API_KEY` | Poner `nueva,vieja`, migrar a los clientes, después dejar solo `nueva` | Sin corte de servicio |
| `AGENT_SIGNING_KEY` | Generar una nueva, reemplazar y reiniciar; anotar la pública nueva | Las corridas nuevas se firman con la nueva. Lo ya registrado no cambia: el ledger guarda el resultado de cada verificación y su cadena de hashes no depende de esta llave. Rotar de inmediato si se filtra |
| `SMTP_PASS` | Emitir otra en el proveedor, reemplazar y reiniciar; revocar la vieja | — |
| `OPENAI_API_KEY` | Crear otra en OpenAI, reemplazar y reiniciar; revocar la vieja | — |

Después de rotar, corre el humo (`scripts/staging_smoke.py`) contra el entorno.

## 7. Checklist de producción

Antes de abrir el acceso:

- [ ] `AUTH_DEV_MODE` **ausente** en el entorno del host.
- [ ] `JWT_SECRET`, `AGENT_SIGNING_KEY` y `SERVICE_API_KEY` generados para **este** entorno y guardados solo en el gestor del host.
- [ ] Volumen persistente montado en `/data`; una sola instancia.
- [ ] SMTP real con remitente verificado (SPF, DKIM y DMARC en el DNS); un correo de prueba llega y no cae en spam.
- [ ] `CORS_ALLOWED_ORIGINS` = origen exacto del frontend; `VITE_API_BASE` = URL pública del API.
- [ ] HTTPS en las dos URLs (lo da el host); HTTP redirige a HTTPS.
- [ ] Fuente de ofertas decidida: con `OPENAI_API_KEY`, `OFFER_SOURCE=web` y un **límite de gasto** en la cuenta de OpenAI. Sin llave, demo rotulada (`auto`).
- [ ] `AGENT_RUN_GLOBAL_DAILY_CAP` ajustado al presupuesto (P-16; default 200).
- [ ] El log de arranque muestra la pública esperada del agente y ningún `CRITICAL`.
- [ ] `python -m scripts.staging_smoke --api https://api.tu-dominio …` en verde (en vivo el código llega a un buzón real de prueba: ver 9B).
- [ ] Humo de navegador de solo lectura en verde contra las URLs públicas (sección 10): cabeceras, CORS, bundle apuntando al API, sin acceso anónimo.
- [ ] Respaldo del volumen programado y una restauración probada con `verify_ledger`.

## 8. Opciones de host

Ninguna está configurada en el repo (decisión de 9B, P-13). Cada opción dice qué hacer
**con estos mismos artefactos**.

### Backend (contenedor + disco persistente)

**Fly.io**
1. `fly launch --no-deploy` desde la raíz: detecta el `Dockerfile`. Una sola máquina, en la región más cercana a las personas.
2. `fly volumes create agentbuyer_data --size 1` y en `fly.toml` agrega `[mounts] source = "agentbuyer_data"`, `destination = "/data"`.
3. `fly secrets set JWT_SECRET=… AGENT_SIGNING_KEY=… SERVICE_API_KEY=… SMTP_USER=… SMTP_PASS=…`. Las variables no secretas van en `[env]`.
4. `internal_port = 8000`. Health check HTTP en `/health`. `FORWARDED_ALLOW_IPS=*`: el proxy de Fly es la única entrada a la máquina.
5. No escales a más de una máquina: el volumen es de una sola.

**Render**
1. Web Service → "Docker" sobre el repo. Render inyecta `PORT`, y la imagen lo usa.
2. Persistent Disk montado en `/data`. Exige un plan con disco y deja **una** instancia.
3. Environment → los secretos como variables, o como "Secret Files" si prefieres no verlos.
4. Health Check Path `/health`. `FORWARDED_ALLOW_IPS=*`: solo llega tráfico del proxy de Render.

**Railway**
1. Nuevo servicio desde el repo: usa el `Dockerfile` e inyecta `PORT`.
2. Volume montado en `/data`. Una réplica.
3. Variables → los secretos. Healthcheck path `/health`.
4. `FORWARDED_ALLOW_IPS=*` (proxy de Railway delante).

### Frontend (estático)

En los tres: comando de build `cd frontend && npm ci && npm run build`, directorio de
salida `frontend/dist` y la variable `VITE_API_BASE=https://api.tu-dominio` **en el
entorno de build**. Node 24 LTS.

**Cloudflare Pages**: Pages ya hace el fallback de SPA. Cabeceras de seguridad en un
archivo `_headers` dentro de `frontend/public/`, con las mismas que
`deploy/staging/nginx.conf`.

**Netlify**: fallback de SPA con `/* /index.html 200` en `frontend/public/_redirects`.
Las cabeceras van en `_headers` o en `netlify.toml`.

**Vercel**: Framework "Vite", Root Directory `frontend`. El fallback de SPA va en
`frontend/vercel.json` con un rewrite de `/(.*)` a `/index.html`. La cuenta de Vercel
del proyecto está en su límite (18 dic 2026): ver 9B.

### DNS (si hay dominio propio)

- `api.tu-dominio`: CNAME (o A/AAAA) al host del backend, como lo indique su panel.
- `app.tu-dominio`: CNAME al host del frontend.
- Correo: los registros SPF, DKIM y DMARC que pida el proveedor SMTP para el dominio
  remitente.
- Si no hay dominio propio, se usan las URLs del host (`*.fly.dev`, `*.onrender.com`,
  `*.pages.dev`…). CORS y `VITE_API_BASE` apuntan a ellas.

## 9. Staging local (ensayo de producción)

Es el mismo empaquetado de producción, en tu máquina:
- el backend en **modo producción** (sin `AUTH_DEV_MODE`);
- el frontend compilado, servido como estático por nginx;
- Mailpit como **capturador SMTP**: los códigos de login y de step-up, y los recibos,
  llegan por correo de verdad a un buzón local.

Nada sale a internet.

Requisitos: Docker con compose, Python 3.13 y Node 24.

```bash
# 1. Secretos SOLO en esta sesión (ningún archivo)
export JWT_SECRET=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export SERVICE_API_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
export AGENT_SIGNING_KEY=$(python -m scripts.generate_agent_key | head -1 | cut -d= -f2)

# 2. Frontend compilado contra el API de staging
(cd frontend && npm ci && VITE_API_BASE=http://localhost:18000 npm run build)

# 3. Levantar (construye la imagen del backend)
docker compose -f deploy/staging/docker-compose.yml up -d --build --wait

# 4. Humo de caja negra: login por código de correo, registro de llave, mandato v2
#    firmado, compra, recibo, revocación y ledger
python -m scripts.staging_smoke --api http://127.0.0.1:18000 --mailpit http://127.0.0.1:18025

# 4b. El mismo recorrido en Chromium (Playwright), con el código leído de Mailpit (sección 10)
(cd frontend && npx playwright install chromium && \
  E2E_SMOKE_URL=http://127.0.0.1:18080 E2E_SMOKE_API_URL=http://localhost:18000 \
  E2E_SMOKE_EXPECT_SOURCE=demo E2E_SMOKE_MAILPIT_URL=http://127.0.0.1:18025 npm run e2e:smoke)

# 5. Apagar (con -v borra también la base de staging)
docker compose -f deploy/staging/docker-compose.yml down -v
```

- Frontend en <http://localhost:18080>. Los correos se ven en <http://localhost:18025>
  (UI de Mailpit): abre el correo, copia el código y escríbelo en la app.
- Sin `OPENAI_API_KEY`, la fuente es **demo**: la UI muestra "Demo mode" y el rótulo
  "Demo offer" en cada oferta; el ledger guarda `offer_source: "demo"`; el recibo dice
  "DEMO OFFER". Para búsqueda real, `export OPENAI_API_KEY=… OFFER_SOURCE=web` antes del
  paso 3, y el humo con `--expect-offer-source web` (cada corrida **gasta**).
- Todos los puertos escuchan solo en `127.0.0.1`.
- El CI (`docker-staging` en `.github/workflows/tests.yml`) corre este mismo ensayo en
  cada PR. Además comprueba el usuario sin privilegios, la persistencia tras un
  reinicio, y que la API **no arranca** sin `JWT_SECRET`, sin `AGENT_SIGNING_KEY`, con
  `OFFER_SOURCE=web` sin llave, o con SMTP en claro hacia un host público.

**Sin Docker.** El mismo ensayo funciona con procesos locales:
- `uvicorn api.main:app --port 18000` con las mismas variables, `DATABASE_URL`
  apuntando a un archivo local y `SMTP_HOST=127.0.0.1`, `SMTP_PORT=1025`,
  `SMTP_SECURITY=none`;
- Mailpit como binario;
- cualquier servidor estático sobre `frontend/dist`.

Evidencia del ensayo del 18 dic 2026 (Windows 11, Docker Desktop 29.1.3): `docs/pr/fase-9a.md`.

## 10. Humo de navegador (Playwright)

`frontend/e2e/smoke.spec.ts` prueba un despliegue **ya arriba** con Chromium real. Se
configura solo con variables; no levanta nada:

| Variable | Qué es |
|---|---|
| `E2E_SMOKE_URL` | URL pública del frontend (obligatoria: activa el modo humo). |
| `E2E_SMOKE_API_URL` | URL pública del API (obligatoria). |
| `E2E_SMOKE_EXPECT_SOURCE` | Opcional: `web` o `demo`; falla si el API sirve otra fuente. |
| `E2E_SMOKE_MAILPIT_URL` | Opcional: API de un capturador Mailpit. Solo en staging. |

**Solo lectura (lo que se corre en vivo, 9B).** Sin `E2E_SMOKE_MAILPIT_URL` el humo no
inicia sesión, no pide códigos y no crea nada: ni basura en la base ni correos. Comprueba:
- `/health` y la fuente de ofertas;
- que `/mandates`, `/keys`, `/ledger/verify` y `/audit` den 401 sin sesión, y `/verify` sin
  credencial de servicio;
- que CORS responda al origen del frontend y a ningún otro;
- que el documento traiga las cabeceras de seguridad de `deploy/staging/nginx.conf`;
- que el bundle se compiló con `VITE_API_BASE` = este API;
- que la pantalla de login cargue sin errores de consola y que una ruta interna no dé 404.

```bash
cd frontend && npx playwright install chromium
E2E_SMOKE_URL=https://app.tu-dominio E2E_SMOKE_API_URL=https://api.tu-dominio \
  E2E_SMOKE_EXPECT_SOURCE=web npm run e2e:smoke
```

**Flujo completo (staging).** Con `E2E_SMOKE_MAILPIT_URL` recorre además login con el
código que llega por correo, registro del dispositivo con step-up, firma, compra, recibo y
revocación. El CI lo corre en cada PR contra el staging de docker compose. En vivo el flujo
completo con un buzón real es el `scripts/staging_smoke.py` del checklist (sección 7).

El E2E de desarrollo (`npm run e2e`, sin `E2E_SMOKE_URL`) es otra cosa: levanta su propio
backend en modo desarrollo con una base nueva (`frontend/e2e/backend.mjs`) y no toca ningún
despliegue.
