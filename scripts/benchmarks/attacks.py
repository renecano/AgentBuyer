"""Matriz de ataques (Fase 10, 10.1 punto 2): cada ataque apunta a los tests que lo
prueban, y la matriz se GENERA ejecutándolos (un ataque cuenta como bloqueado solo si
todos sus casos pasan en esta corrida). Nada se escribe a mano: si un test falla o
deja de existir, la matriz lo dice.

Los bypass de firma A–E no estaban definidos en ningún documento previo. Se definen
aquí, con los ataques que fija tests/test_mandate_signature_attacks.py (sondeo
permanente desde el 3.5).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIG = "tests/test_mandate_signature_attacks.py"


@dataclass(frozen=True)
class Attack:
    family: str
    name: str
    tests: tuple[str, ...]
    note: str = ""


ATTACKS: tuple[Attack, ...] = (
    # ── Bypass de la firma del mandato (A–E) ──
    Attack("Firma del mandato", "A. Mandato sin firma", (f"{SIG}::test_sin_firma",)),
    Attack(
        "Firma del mandato",
        "B. Sello del servidor presentado como firma de una persona",
        (f"{SIG}::test_sello_del_servidor_para_un_usuario",),
    ),
    Attack(
        "Firma del mandato",
        "C. Firma válida con una llave propia NO registrada",
        (f"{SIG}::test_firma_propia_con_llave_no_registrada",),
    ),
    Attack("Firma del mandato", "D. Firma basura (5 variantes)", (f"{SIG}::test_firma_basura",)),
    Attack(
        "Firma del mandato",
        "E. Campo alterado después de firmar (límites, comercio, vencimiento…)",
        (f"{SIG}::test_campo_alterado_despues_de_firmar", f"{SIG}::test_campo_alterado_antes_de_enviar"),
    ),
    Attack(
        "Firma del mandato",
        "Firma de otro propósito (registro de llave) presentada como mandato",
        (f"{SIG}::test_firma_de_register_key_presentada_como_mandato",),
    ),
    Attack(
        "Firma del mandato",
        "Límite alterado EN LA BASE después de crear (insider / inyección)",
        (
            "tests/test_mandate_v2.py::test_stripping_or_inventing_the_budget_after_signing_breaks_the_signature",
            "tests/test_mandate_v2.py::test_relabeling_a_stored_mandate_breaks_the_signature",
        ),
    ),
    Attack(
        "Firma del mandato",
        "Payment token de otro mandato",
        (f"{SIG}::test_payment_token_de_otro_mandato", f"{SIG}::test_payment_token_enviado_por_el_cliente"),
    ),
    # ── Identidad y dueño ──
    Attack(
        "Dueño",
        "Firma de otro dueño",
        (
            f"{SIG}::test_firma_de_otro_dueno",
            f"{SIG}::test_mandato_firmado_por_marta_presentado_con_el_token_de_mallory",
            f"{SIG}::test_llave_de_otro_dueno_con_key_id_propio",
            f"{SIG}::test_public_key_de_mallory_en_el_cuerpo",
        ),
    ),
    Attack(
        "Dueño",
        "Llave revocada (antes y después de crear el mandato; re-registro)",
        (
            f"{SIG}::test_llave_revocada_antes_de_crear",
            f"{SIG}::test_llave_revocada_despues_de_crear",
            "tests/test_key_registration.py::test_a_revoked_key_cannot_come_back_even_with_a_valid_proof",
        ),
    ),
    Attack(
        "Dueño",
        "Squatting de la llave de otra persona (4 vectores)",
        ("tests/test_key_registration.py::test_squatting_is_closed_without_the_private_key",),
        "Los 4 vectores van dentro del test: firma al azar, firma propia de un mensaje con la pubkey ajena, firma de la víctima capturada para otro challenge y firma con una llave propia ya registrada.",
    ),
    Attack(
        "Dueño",
        "Token de sesión robado SIN acceso al correo intenta registrar una llave",
        ("tests/test_key_challenges.py::test_stolen_token_without_mailbox_access_cannot_obtain_a_challenge",),
    ),
    # ── Sesión (JWT) ──
    Attack(
        "Sesión",
        "Tokens JWT inválidos",
        (
            "tests/test_auth_tokens.py::test_dependency_rejects_invalid_token_with_401",
            "tests/test_auth_tokens.py::test_dependency_rejects_missing_header",
            "tests/test_auth_tokens.py::test_dependency_rejects_non_bearer_scheme",
        ),
        "13 tokens: basura, firma ajena, payload alterado, alg none, otro HMAC, vencido, vencido hace 1 s, emisor ajeno, sin exp, sin sub, sin rol, rol desconocido, rol service en un JWT; más sin cabecera y esquema no Bearer.",
    ),
    # ── Replay ──
    Attack(
        "Replay",
        "Replay del challenge de registro de llave",
        (
            "tests/test_key_registration.py::test_a_used_challenge_cannot_be_replayed",
            "tests/test_key_challenges.py::test_challenge_is_single_use",
        ),
    ),
    Attack(
        "Replay",
        "Replay del nonce de un intento de compra (también tras reiniciar)",
        (
            "tests/test_service_verify.py::test_replayed_nonce_is_rejected",
            "tests/test_ledger_persistence.py::test_a_replay_after_a_restart_is_rejected",
            "tests/test_ledger_persistence.py::test_a_captured_attempt_is_dead_once_its_nonce_could_be_forgotten",
        ),
    ),
    Attack(
        "Replay",
        "Replay de la creación de un mandato (también tras reiniciar)",
        (
            f"{SIG}::test_replay_de_una_creacion",
            "tests/test_persistence.py::test_creation_nonce_still_blocks_a_replay_after_restart",
        ),
    ),
    Attack(
        "Replay",
        "Reuso del código de login",
        ("tests/test_auth_email_otp.py::test_valid_code_is_single_use",),
    ),
    # ── Reglas del mandato ──
    Attack(
        "Reglas",
        "Montos inválidos (negativo, cero, -1 centavo, float, texto, bool)",
        ("engine/tests/test_evaluator.py::test_invalid_amount_is_rejected_not_escalated",),
    ),
    Attack(
        "Reglas",
        "Categoría o comercio por substring / sufijo",
        (
            "engine/tests/test_evaluator.py::test_category_is_exact_normalized_equality",
            "engine/tests/test_evaluator.py::test_merchant_is_exact_normalized_equality",
        ),
    ),
    Attack(
        "Reglas",
        "TOCTOU: compras concurrentes contra max_uses y el presupuesto mensual",
        (
            "tests/test_atomic_budget.py::test_fifty_concurrent_purchases_against_max_uses_3_approve_exactly_3",
            "tests/test_atomic_budget.py::test_concurrent_purchases_never_exceed_the_monthly_budget",
        ),
    ),
    # ── Agente y evidencia ──
    Attack(
        "Agente",
        "Intento firmado por otro agente o alterado tras la firma del agente",
        ("tests/test_service_verify.py::test_bad_agent_signature_is_rejected",),
    ),
    Attack(
        "Agente",
        "El servidor firma como un agente que no opera (9A)",
        ("tests/test_fase9a.py::test_outside_dev_the_server_only_signs_as_its_own_agent",),
    ),
    Attack(
        "Evidencia",
        "Fila del ledger alterada en la base",
        ("tests/test_ledger_persistence.py::test_a_tampered_row_stops_the_api_from_starting",),
    ),
    Attack(
        "Costo",
        "Muchas cuentas suman corridas sin límite (tope global P-16)",
        ("tests/test_fase9a.py::test_global_cap_stops_every_user_with_a_clear_429",),
    ),
    Attack(
        "Costo",
        "Búsqueda pagada por una ruta que no consume las cuotas (POST /merchant/search, retirada)",
        (
            "tests/test_agent_search_integration.py::test_there_is_no_search_route_outside_the_agent_run",
            "tests/test_agent_search_integration.py::test_only_the_agent_loop_reaches_the_paid_web_search",
        ),
    ),
)


def _exists(nodeid: str) -> bool:
    """¿Existe el test? (pytest aborta TODA la corrida si un nodeid no existe; un test
    que falta debe aparecer como "falta" en la matriz, no vaciarla)."""
    path, _, name = nodeid.partition("::")
    file = ROOT / path
    return (
        file.is_file()
        and re.search(rf"^def {re.escape(name)}\(", file.read_text(encoding="utf-8"), re.MULTILINE)
        is not None
    )


def run_attack_matrix(python: str = sys.executable) -> list[dict]:
    """Ejecuta los tests de todos los ataques en UNA corrida de pytest y arma la matriz."""
    nodeids = sorted({test for attack in ATTACKS for test in attack.tests if _exists(test)})
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "outcomes.json"
        env = {**os.environ, "AGENTBUYER_OUTCOMES_PATH": str(out)}
        subprocess.run(
            [
                python,
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                "-o",
                "addopts=",
                "-p",
                "scripts.benchmarks.pytest_outcomes",
                *nodeids,
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        outcomes = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    rows = []
    for attack in ATTACKS:
        cases = []
        for test in attack.tests:
            matched = [o for o in outcomes if o["nodeid"] == test or o["nodeid"].startswith(test + "[")]
            cases.append({"test": test, "cases": matched})
        all_cases = [case for entry in cases for case in entry["cases"]]
        missing = [entry["test"] for entry in cases if not entry["cases"]]
        blocked = bool(all_cases) and not missing and all(case["outcome"] == "passed" for case in all_cases)
        rows.append(
            {
                "family": attack.family,
                "attack": attack.name,
                "note": attack.note,
                "blocked": blocked,
                "passed": sum(case["outcome"] == "passed" for case in all_cases),
                "total": len(all_cases),
                "missing": missing,
                "locations": [
                    f"{entry['cases'][0]['file']}:{entry['cases'][0]['line']}"
                    for entry in cases
                    if entry["cases"]
                ],
            }
        )
    return rows
