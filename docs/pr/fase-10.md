# Fase 10 — Evidencia medida

`docs/RESULTS.md` ya no es texto escrito a mano. Lo genera `python -m scripts.benchmarks.run_all` en unos dos
minutos, y cada cifra viene de esa corrida: latencias medidas, una matriz de ataques que se obtiene ejecutando los
tests, una comparación contra alternativas simples que se calcula, y la cobertura por capa. Todo se midió en local y
el documento lo declara: el hardware es una laptop Windows (i5-10210U, 4 núcleos / 8 hilos, 7,8 GB). Todavía no hay
despliegue, porque eso es la Fase 9B.

Rama `fase-10-resultados`. Tests al cierre: **1103 pytest (cobertura 90,81 %) + 279 Vitest**.

## Qué entra

- `scripts/benchmarks/latency.py` — mide la app real en **modo producción** (sin `AUTH_DEV_MODE`), con una base
  SQLite nueva y el cliente ASGI en el mismo proceso.
  - El login y el registro del dispositivo pasan por el flujo real con código por correo (SMTP capturado).
  - Mide `POST /mandates` y `POST /verify` (firma del agente, anti-replay, reserva atómica, ledger) con N = 500 y
    20 llamadas de calentamiento descartadas.
  - Mide por separado: firmar y verificar con Ed25519, la canonicalización JCS y la verificación de la cadena
    completa del ledger.
  - Usa percentiles por rango más cercano: cada p50, p95 y p99 es un valor que se observó.
- `scripts/benchmarks/attacks.py` + `pytest_outcomes.py` — la matriz de 24 ataques.
  - Cada ataque apunta a los tests que lo prueban. La matriz se arma ejecutándolos en una sola corrida de pytest;
    un plugin registra el resultado y el `archivo:línea` de cada caso.
  - Un ataque cuenta como bloqueado solo si todos sus casos pasan. Un test que no existe cuenta como no bloqueado
    y la matriz lo lista como «falta».
  - Los bypass de firma A–E se definen aquí, porque antes no lo estaban.
- `scripts/benchmarks/alternatives.py` — modelos de referencia ejecutables, con HMAC-SHA256 y Ed25519 reales:
  (a) API key compartida, (b) solo sesión bearer, (c) el servidor firma por la persona y (d) AgentBuyer. Los seis
  ataques reciben solo los secretos que obtuvo el atacante. Cada fila enlaza al test que lo prueba en el sistema
  real, y el documento declara los límites de la comparación.
- `scripts/benchmarks/coverage_report.py` — cobertura (líneas + ramas) por capa y tests por directorio para el
  backend, y tests y cobertura por grupo para Vitest.
- `scripts/benchmarks/run_all.py` — detecta el hardware (o lo declara desconocido, nunca lo inventa), junta todo,
  escribe `docs/RESULTS.md` y `docs/results/results.json`, y termina con código distinto de 0 si un ataque no está
  bloqueado o algún test falla.
- `tests/test_benchmarks.py` (24 tests, herméticos). Cubren:
  - la matriz real con un subconjunto;
  - la latencia con N pequeño contra la app;
  - la cobertura con subprocesos sustituidos;
  - el render;
  - que `RESULTS.md` sea exactamente el render de `results.json` (si alguien edita a mano, el CI falla).

## Resultados

Las cifras completas están en `docs/RESULTS.md`.

- **Latencia (p50, corrida final sobre `4491157`):** `/mandates` 10,6 ms y `/verify` 13,1 ms; el p99 varía
  entre corridas (de 15 a 30 ms en `/mandates`) por la carga del equipo. La criptografía pesa poco: verificar una firma
  Ed25519 tarda unos 0,10 ms. El resto del tiempo se va en validación, transacciones SQLite y el ledger.
- **Ataques:** 24/24 bloqueados, en 78 casos.
- **Alternativas** (ataques bloqueados de 6):

  | (a) HMAC | (b) bearer | (c) el servidor firma | (d) AgentBuyer |
  |---|---|---|---|
  | 3 | 0 | 2 | 6 |

## Verificación

- Mutaciones del generador: **8/8 muertas**. Se probaron:
  - «bloqueado» con *any* en vez de *all*;
  - un test faltante ignorado;
  - percentil mal redondeado;
  - el documento sin declarar «LOCAL»;
  - step-up sin correo en el modelo;
  - revocar que no invalida;
  - el plugin ignorando fallos de teardown;
  - salida 0 con un ataque sin bloquear.

  El segundo caso sobrevivió primero y se mató con un test de ataque mixto (un test existe y otro no).
- `ruff`, `ruff format`, `mypy`: limpios. Para `scripts/benchmarks/**`, `S603` y `S607` se ignoran de forma
  justificada en `pyproject.toml`: los comandos son fijos y del propio repo, y `npx` se resuelve con
  `shutil.which`, sin shell.

## Límites y pendientes

- Las latencias son del servidor **en proceso**, sin red ni TLS, en una laptop con su carga habitual. No dicen nada
  de producción. Las cifras en vivo, si se quieren, llegan en la 9B.
- `/agent/run` con búsqueda real (OpenAI) no se mide: depende del proveedor y no hay llave.
- Cobertura baja que el documento muestra tal cual:
  - los componentes React tienen 0 % (Vitest corre sin DOM; los cubre el E2E de la Fase 11);
  - `engine/grammar.py` está al 50 %: es el sandbox de expresiones de condición, y la spec firmada solo admite
    `price_below`. Queda anotado para la auditoría de la Fase 13: decidir si es código muerto o si le faltan tests.
