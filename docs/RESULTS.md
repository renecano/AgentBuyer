# Resultados medidos

> **Generado** por `python -m scripts.benchmarks.run_all` (no editar a mano: se regenera completo).
> Commit medido `353a8b2-dirty` (`-dirty` = con cambios sin commit al generar) · 2026-12-18 20:14 UTC · datos crudos en `docs/results/results.json`.

**Todo se midió en LOCAL.** Todavía no hay despliegue en vivo (Fase 9B): ninguna cifra de
este documento es de producción, de red ni de TLS. Las latencias son del servidor en proceso.

## Hardware y entorno

| | |
|---|---|
| CPU | Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz (4 núcleos / 8 hilos) |
| RAM | 7.8 GB |
| Sistema | Windows 11 (10.0.26300) |
| Python | 3.13.5 |
| Equipo | Laptop personal con Windows, con el resto de su carga habitual (sin aislamiento de CPU) |

## 1. Latencia

App real en **modo producción** (sin `AUTH_DEV_MODE`), base SQLite nueva migrada al arrancar, cliente ASGI en el mismo proceso (sin red). N = 500 por operación, tras 20 llamadas de calentamiento descartadas. Percentil por rango más cercano (un valor observado). Milisegundos.

| Operación | N | p50 | p95 | p99 | media | mín | máx |
|---|---|---|---|---|---|---|---|
| `POST /mandates` (verifica la firma Ed25519 de la persona, la llave, el nonce y guarda) | 500 | 9.85 | 11.29 | 16.60 | 10.15 | 8.49 | 50.05 |
| `POST /verify` (firma de la persona y del agente, anti-replay, engine, firewall determinista, reserva atómica, ledger) | 500 | 13.44 | 16.76 | 22.04 | 13.87 | 11.04 | 37.09 |
| Ed25519: firmar los bytes de un mandato (728 B) | 5000 | 0.05 | 0.09 | 0.11 | 0.06 | 0.05 | 0.89 |
| Ed25519: verificar esa firma | 5000 | 0.14 | 0.23 | 0.29 | 0.15 | 0.13 | 1.21 |
| Canonicalización JCS del mandato (spec v2) | 1000 | 0.20 | 0.26 | 0.37 | 0.20 | 0.19 | 0.67 |

Veredictos de las 500 verificaciones medidas: APPROVE 500. Verificar la cadena completa del ledger (1040 eventos): 51.0 ms, válida: True.

Lectura: la criptografía es una fracción pequeña de cada petición (verificar una firma ronda 0.14 ms frente a 13.4 ms de `/verify`); el resto es validación, transacciones SQLite con escritura síncrona y el evento del ledger. Sin búsqueda de OpenAI: `/agent/run` con búsqueda real depende de la latencia del proveedor y no se mide aquí.

## 2. Matriz de ataques

Generada **ejecutando** los tests de cada ataque en esta corrida: **24/24 ataques bloqueados, 78 casos**. Un ataque cuenta como bloqueado solo si todos sus casos pasan (cada test afirma el rechazo).

Los bypass de firma **A–E** se definen aquí (no estaban definidos antes) con los ataques del sondeo permanente `tests/test_mandate_signature_attacks.py`.

| Familia | Ataque | Bloqueado | Casos | Tests (archivo:línea) |
|---|---|---|---|---|
| Firma del mandato | A. Mandato sin firma | **sí** | 1/1 | `tests/test_mandate_signature_attacks.py:80` |
| Firma del mandato | B. Sello del servidor presentado como firma de una persona | **sí** | 1/1 | `tests/test_mandate_signature_attacks.py:87` |
| Firma del mandato | C. Firma válida con una llave propia NO registrada | **sí** | 1/1 | `tests/test_mandate_signature_attacks.py:94` |
| Firma del mandato | D. Firma basura (5 variantes) | **sí** | 5/5 | `tests/test_mandate_signature_attacks.py:102` |
| Firma del mandato | E. Campo alterado después de firmar (límites, comercio, vencimiento…) | **sí** | 7/7 | `tests/test_mandate_signature_attacks.py:175`<br>`tests/test_mandate_signature_attacks.py:200` |
| Firma del mandato | Firma de otro propósito (registro de llave) presentada como mandato | **sí** | 1/1 | `tests/test_mandate_signature_attacks.py:157` |
| Firma del mandato | Límite alterado EN LA BASE después de crear (insider / inyección) | **sí** | 2/2 | `tests/test_mandate_v2.py:217`<br>`tests/test_mandate_v2.py:202` |
| Firma del mandato | Payment token de otro mandato | **sí** | 2/2 | `tests/test_mandate_signature_attacks.py:209`<br>`tests/test_mandate_signature_attacks.py:217` |
| Dueño | Firma de otro dueño | **sí** | 4/4 | `tests/test_mandate_signature_attacks.py:112`<br>`tests/test_mandate_signature_attacks.py:118`<br>`tests/test_mandate_signature_attacks.py:124`<br>`tests/test_mandate_signature_attacks.py:132` |
| Dueño | Llave revocada (antes y después de crear el mandato; re-registro) | **sí** | 3/3 | `tests/test_mandate_signature_attacks.py:141`<br>`tests/test_mandate_signature_attacks.py:147`<br>`tests/test_key_registration.py:393` |
| Dueño | Squatting de la llave de otra persona (4 vectores) — Los 4 vectores van dentro del test: firma al azar, firma propia de un mensaje con la pubkey ajena, firma de la víctima capturada para otro challenge y firma con una llave propia ya registrada. | **sí** | 1/1 | `tests/test_key_registration.py:280` |
| Dueño | Token de sesión robado SIN acceso al correo intenta registrar una llave | **sí** | 1/1 | `tests/test_key_challenges.py:394` |
| Sesión | Tokens JWT inválidos — 13 tokens: basura, firma ajena, payload alterado, alg none, otro HMAC, vencido, vencido hace 1 s, emisor ajeno, sin exp, sin sub, sin rol, rol desconocido, rol service en un JWT; más sin cabecera y esquema no Bearer. | **sí** | 15/15 | `tests/test_auth_tokens.py:158`<br>`tests/test_auth_tokens.py:110`<br>`tests/test_auth_tokens.py:116` |
| Replay | Replay del challenge de registro de llave | **sí** | 2/2 | `tests/test_key_registration.py:148`<br>`tests/test_key_challenges.py:123` |
| Replay | Replay del nonce de un intento de compra (también tras reiniciar) | **sí** | 3/3 | `tests/test_service_verify.py:110`<br>`tests/test_ledger_persistence.py:225`<br>`tests/test_ledger_persistence.py:289` |
| Replay | Replay de la creación de un mandato (también tras reiniciar) | **sí** | 2/2 | `tests/test_mandate_signature_attacks.py:165`<br>`tests/test_persistence.py:135` |
| Replay | Reuso del código de login | **sí** | 1/1 | `tests/test_auth_email_otp.py:129` |
| Reglas | Montos inválidos (negativo, cero, -1 centavo, float, texto, bool) | **sí** | 8/8 | `engine/tests/test_evaluator.py:141` |
| Reglas | Categoría o comercio por substring / sufijo | **sí** | 10/10 | `engine/tests/test_evaluator.py:219`<br>`engine/tests/test_evaluator.py:239` |
| Reglas | TOCTOU: compras concurrentes contra max_uses y el presupuesto mensual | **sí** | 2/2 | `tests/test_atomic_budget.py:137`<br>`tests/test_atomic_budget.py:159` |
| Agente | Intento firmado por otro agente o alterado tras la firma del agente | **sí** | 3/3 | `tests/test_service_verify.py:157` |
| Agente | El servidor firma como un agente que no opera (9A) | **sí** | 1/1 | `tests/test_fase9a.py:257` |
| Evidencia | Fila del ledger alterada en la base | **sí** | 1/1 | `tests/test_ledger_persistence.py:173` |
| Costo | Muchas cuentas suman corridas sin límite (tope global P-16) | **sí** | 1/1 | `tests/test_fase9a.py:148` |

## 3. Comparación contra alternativas simples

Mismo banco de ataques contra cuatro **modelos de referencia ejecutables**, con criptografía real (`scripts/benchmarks/alternatives.py`): (a) API key compartida / HMAC, (b) solo sesión bearer, (c) el servidor firma por la persona (el diseño anterior de AgentBuyer) y (d) AgentBuyer. Cada ataque recibe solo los secretos que el atacante obtuvo; ✅ = el verificador del modelo rechazó lo que pudo fabricar.

| Ataque | (a) API key compartida / HMAC | (b) Solo sesión bearer | (c) Firma del servidor por el usuario | (d) AgentBuyer: firma de la persona en su dispositivo | Evidencia en el sistema real |
|---|---|---|---|---|---|
| Token de sesión robado crea o amplía un mandato | ✅ | ❌ | ❌ | ✅ | `tests/test_key_challenges.py::test_stolen_token_without_mailbox_access_cannot_obtain_a_challenge` |
| Agente / integración comprometida fabrica un mandato | ❌ | ❌ | ❌ | ✅ | `tests/test_mandate_signature_attacks.py::test_sello_del_servidor_para_un_usuario` |
| Escritura en la base sube un límite ya firmado | ✅ | ❌ | ✅ | ✅ | `tests/test_mandate_v2.py::test_stripping_or_inventing_the_budget_after_signing_breaks_the_signature` |
| Filtración de los secretos del servidor | ❌ | ❌ | ❌ | ✅ | `tests/test_mandate_signature_attacks.py::test_las_rutas_que_firmaban_por_el_usuario_no_existen` |
| Alteración de los límites en tránsito | ✅ | ❌ | ✅ | ✅ | `tests/test_mandate_signature_attacks.py::test_campo_alterado_despues_de_firmar` |
| Revocar el dispositivo invalida lo que firmó | ❌ | ❌ | ❌ | ✅ | `tests/test_mandate_signature_attacks.py::test_llave_revocada_despues_de_crear` |
| **Bloqueados** | **3/6** | **0/6** | **2/6** | **6/6** | |

Límites honestos de esta comparación:
- Las alternativas están en su forma más simple. Defensas ortogonales (nonce anti-replay, MFA al crear) se pueden añadir a cualquiera; por eso el replay está en la matriz de ataques y no aquí.
- "Filtración de los secretos del servidor" es una fuga de claves (base de secretos, backup, log), no ejecución de código: un servidor tomado puede saltarse cualquier verificación en cualquier modelo. Lo que AgentBuyer conserva es que la firma de la persona no se puede fabricar, de modo que un verificador honesto (o una auditoría del ledger) distingue lo que la persona autorizó.
- Robar a la vez la sesión **y** el correo de la persona sí permite registrar una llave nueva en AgentBuyer: el step-up por correo es la barrera, y un factor más fuerte (WebAuthn) queda fuera del alcance actual.

## 4. Cobertura y tests por capa

Backend: **1103 tests verdes**, 0 fallidos; cobertura total con ramas **90.81 %** (umbral del CI: 89 %).

| Capa | Qué contiene | Sentencias | Ramas | Cobertura (líneas + ramas) |
|---|---|---|---|---|
| `api/` | API HTTP (FastAPI) | 762/789 | 169/188 | 95.29 % |
| `audit/` | Ledger de auditoría | 94/100 | 22/28 | 90.62 % |
| `core/` | Servicios (auth, llaves, agente, persistencia, correo) | 1473/1545 | 317/362 | 93.86 % |
| `engine/` | Motor de decisión | 182/257 | 69/132 | 64.52 % |
| `mandate/` | Firma y canonicalización | 295/313 | 136/152 | 92.69 % |
| `scripts/` | Scripts (humo, verificación del ledger, demo) | 697/768 | 95/116 | 89.59 % |

Tests por directorio:

| Directorio | Tests |
|---|---|
| `core/tests` | 13 |
| `engine/tests` | 56 |
| `tests` | 1034 |

Frontend (Vitest): **279 tests verdes**, 0 fallidos; cobertura de sentencias 32.37 %, ramas 23.41 %.

| Grupo | Sentencias cubiertas | Cobertura |
|---|---|---|
| `src/components + App` | 0/1158 | 0.00 % |
| `src/lib` | 628/782 | 80.31 % |

La lógica de `src/lib` (firma, canonicalización, llaves, presentación) está cubierta por tests unitarios; los componentes React no tienen tests unitarios (Vitest corre en Node sin DOM). Los cubren el recorrido en navegador de cada fase y, desde la Fase 11, el E2E con Playwright.

## Cómo regenerarlo

```bash
pip install -r requirements-dev.txt
(cd frontend && npm ci)
python -m scripts.benchmarks.run_all          # N = 500 por operación
```

`tests/test_benchmarks.py` comprueba en cada corrida de la suite que este documento es exactamente el render de `docs/results/results.json`: si alguien lo edita a mano o cambia el render sin regenerar, el CI falla. Las cifras de latencia varían entre corridas y equipos; las de seguridad no deberían.
