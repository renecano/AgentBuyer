"""Fase 10: el generador de docs/RESULTS.md (scripts/benchmarks) se prueba como código.

Lo que es caro (la suite completa con cobertura, Vitest) se sustituye por salidas
fijas; lo barato se ejecuta de verdad: la comparación de modelos, una matriz de ataques
mínima, la latencia con N pequeño contra la app en modo producción y el render.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from core import notifications
from scripts.benchmarks import alternatives, attacks, coverage_report, latency, pytest_outcomes, run_all

ROOT = Path(__file__).resolve().parents[1]


# ── Comparación contra alternativas ──


def test_the_comparison_is_computed_and_agentbuyer_blocks_every_attack():
    rows = alternatives.run_comparison()
    models = [model.name for model in alternatives.MODELS]
    totals = {name: sum(row["results"][name] for row in rows) for name in models}
    assert totals == {models[0]: 3, models[1]: 0, models[2]: 2, models[3]: len(rows)}
    by_attack = {row["attack"]: row["results"] for row in rows}
    # La sesión robada no basta en AgentBuyer, pero sí en bearer y en "el servidor firma".
    stolen = by_attack["Token de sesión robado crea o amplía un mandato"]
    assert stolen[models[1]] is False and stolen[models[2]] is False and stolen[models[3]] is True


def test_the_device_model_still_lets_a_person_with_session_and_mailbox_enroll():
    """El límite declarado en RESULTS.md: sesión + correo = llave nueva (no se oculta)."""
    world = alternatives.World()
    model = alternatives.DeviceSignsModel()
    key = model.enroll(world, session_token=world.session_token, mailbox_code=world.mailbox_code)
    assert key is not None
    assert (
        model.enroll(
            world,
            session_token=world.session_token,
            mailbox_code="000000" if world.mailbox_code != "000000" else "1",
        )
        is None
    )


def test_real_evidence_for_each_comparison_row_exists():
    assert set(alternatives.REAL_EVIDENCE) == {label for label, _ in alternatives.ATTACKS}
    for nodeid in alternatives.REAL_EVIDENCE.values():
        path, name = nodeid.split("::")
        assert re.search(rf"^def {name}\(", (ROOT / path).read_text(encoding="utf-8"), re.MULTILINE), nodeid


# ── Matriz de ataques ──


def test_every_attack_points_to_tests_that_exist():
    for attack in attacks.ATTACKS:
        assert attack.tests, attack.name
        for nodeid in attack.tests:
            path, name = nodeid.split("::")
            source = (ROOT / path).read_text(encoding="utf-8")
            assert re.search(rf"^def {name}\(", source, re.MULTILINE), nodeid


def test_the_matrix_runs_the_tests_and_reports_missing_ones(monkeypatch):
    real = "engine/tests/test_evaluator.py::test_invalid_amount_is_rejected_not_escalated"
    monkeypatch.setattr(
        attacks,
        "ATTACKS",
        (
            attacks.Attack("Reglas", "Montos inválidos", (real,)),
            attacks.Attack("X", "Test inexistente", ("engine/tests/test_evaluator.py::test_does_not_exist",)),
        ),
    )
    rows = attacks.run_attack_matrix()
    assert rows[0]["blocked"] is True and rows[0]["passed"] == rows[0]["total"] == 8
    assert rows[0]["locations"] == ["engine/tests/test_evaluator.py:141"]
    assert rows[1]["blocked"] is False and rows[1]["missing"] == [
        "engine/tests/test_evaluator.py::test_does_not_exist"
    ]


def test_the_outcomes_plugin_records_failures_in_any_phase(tmp_path, monkeypatch):
    monkeypatch.setattr(pytest_outcomes, "_results", {})

    def report(when, outcome):
        return SimpleNamespace(
            nodeid="t.py::test_x[a]",
            location=("t.py", 9, "test_x"),
            when=when,
            failed=outcome == "failed",
            skipped=outcome == "skipped",
        )

    pytest_outcomes.pytest_runtest_logreport(report("setup", "passed"))
    pytest_outcomes.pytest_runtest_logreport(report("call", "passed"))
    pytest_outcomes.pytest_runtest_logreport(report("teardown", "failed"))
    target = tmp_path / "out.json"
    monkeypatch.setenv("AGENTBUYER_OUTCOMES_PATH", str(target))
    pytest_outcomes.pytest_sessionfinish(None, 0)
    assert json.loads(target.read_text()) == [
        {"nodeid": "t.py::test_x[a]", "file": "t.py", "line": 10, "outcome": "failed"}
    ]


# ── Latencia ──


def test_percentiles_are_nearest_rank_observed_values():
    stats = latency._percentiles([float(value) for value in range(1, 101)])
    assert (stats["p50"], stats["p95"], stats["p99"], stats["min"], stats["max"], stats["n"]) == (
        50,
        95,
        99,
        1,
        100,
        100,
    )
    assert latency._percentiles([7.0])["p99"] == 7.0


def test_latency_measures_the_production_app_in_process(monkeypatch):
    # measure() fija su propio entorno de producción; monkeypatch lo deshace al final.
    for name in (
        "DATABASE_URL",
        "JWT_SECRET",
        "SERVICE_API_KEY",
        "AGENT_SIGNING_KEY",
        "AUTH_DEV_MODE",
        "OFFER_SOURCE",
        "OPENAI_API_KEY",
        "SMTP_USER",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_SECURITY",
        "AGENT_RUN_GLOBAL_DAILY_CAP",
    ):
        monkeypatch.setenv(name, os.environ.get(name, ""))
    monkeypatch.setattr(notifications.smtplib, "SMTP", notifications.smtplib.SMTP)
    monkeypatch.setattr(latency, "WARMUP", 2)
    result = latency.measure(3)
    assert result["create_mandate"]["n"] == 3 and result["verify"]["n"] == 3
    assert result["verify_verdicts"] == {"APPROVE": 3}
    assert result["ledger_verify_full_chain"]["valid"] is True
    assert result["ed25519_verify"]["n"] == 5000 and result["message_bytes"] > 0


def test_latency_cli_writes_its_json(tmp_path, monkeypatch):
    monkeypatch.setattr(latency, "measure", lambda n: {"n": n})
    out = tmp_path / "lat.json"
    assert latency.main(["--n", "7", "--json", str(out)]) == 0
    assert json.loads(out.read_text()) == {"n": 7}


# ── Cobertura por capa (subprocesos sustituidos) ──


def test_backend_coverage_is_aggregated_by_layer(monkeypatch):
    def fake_run(command, **kwargs):
        if "--collect-only" in command:
            return SimpleNamespace(
                stdout="tests/test_a.py::test_1\ntests/test_a.py::test_2\nengine/tests/test_e.py::test_3\n"
            )
        report = next(arg for arg in command if str(arg).startswith("--cov-report=json:")).split(":", 1)[1]
        Path(report).write_text(
            json.dumps(
                {
                    "totals": {"percent_covered": 91.234},
                    "files": {
                        "api/main.py": {
                            "summary": {
                                "num_statements": 10,
                                "covered_lines": 9,
                                "num_branches": 2,
                                "covered_branches": 1,
                            }
                        },
                        "core\\db.py": {"summary": {"num_statements": 4, "covered_lines": 4}},
                        "frontend/x.py": {"summary": {"num_statements": 1, "covered_lines": 0}},
                    },
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(stdout="== 3 passed, 1 failed in 1s ==")

    monkeypatch.setattr(coverage_report.subprocess, "run", fake_run)
    result = coverage_report.backend("python")
    assert result["passed"] == 3 and result["failed"] == 1 and result["total_percent"] == 91.23
    assert result["layers"]["api"]["percent"] == 83.33 and result["layers"]["core"]["percent"] == 100.0
    assert "frontend" not in result["layers"]
    assert result["tests_by_directory"] == {"engine/tests": 1, "tests": 2}


def test_frontend_coverage_is_grouped(monkeypatch):
    def fake_run(command, **kwargs):
        assert isinstance(command, list) and "shell" not in kwargs
        results = next(arg for arg in command if arg.startswith("--outputFile=")).split("=", 1)[1]
        directory = Path(
            next(arg for arg in command if arg.startswith("--coverage.reportsDirectory=")).split("=", 1)[1]
        )
        Path(results).write_text(
            json.dumps(
                {
                    "numPassedTests": 4,
                    "numFailedTests": 0,
                    "testResults": [
                        {"name": "/x/frontend/src/lib/a.test.ts", "assertionResults": [1, 2, 3, 4]}
                    ],
                }
            ),
            encoding="utf-8",
        )
        directory.mkdir(parents=True)
        (directory / "coverage-summary.json").write_text(
            json.dumps(
                {
                    "total": {"statements": {"pct": 50.0}, "branches": {"pct": 40.0}},
                    "/x/frontend/src/lib/a.ts": {"statements": {"total": 10, "covered": 8}},
                    "/x/frontend/src/App.tsx": {"statements": {"total": 10, "covered": 0}},
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace()

    monkeypatch.setattr(coverage_report.subprocess, "run", fake_run)
    result = coverage_report.frontend()
    assert result["passed"] == 4 and result["tests_by_file"] == {"src/lib/a.test.ts": 4}
    assert (
        result["groups"]["src/lib"]["percent"] == 80.0
        and result["groups"]["src/components + App"]["percent"] == 0.0
    )


# ── Documento ──


def sample_data(blocked: bool = True) -> dict:
    stats = {"n": 5, "p50": 1.0, "p95": 2.0, "p99": 3.0, "mean": 1.5, "min": 0.5, "max": 3.0}
    return {
        "generated_at": "2026-12-18 12:00 UTC",
        "commit": "abc1234",
        "hardware": {
            "os": "TestOS 1",
            "python": "3.13.5",
            "cpu": "Test CPU",
            "cores": 4,
            "threads": 8,
            "ram_gb": 7.8,
        },
        "latency": {
            "n": 5,
            "warmup": 2,
            "create_mandate": stats,
            "verify": stats,
            "verify_verdicts": {"APPROVE": 5},
            "ledger_verify_full_chain": {"events": 10, "valid": True, "ms": 1.0},
            "ed25519_sign": stats,
            "ed25519_verify": stats,
            "mandate_canonical_bytes": stats,
            "message_bytes": 700,
            "python": "3.13.5",
        },
        "attacks": [
            {
                "family": "F",
                "attack": "Ataque uno",
                "note": "nota",
                "blocked": blocked,
                "passed": 1,
                "total": 1,
                "missing": [] if blocked else ["x::y"],
                "locations": ["tests/t.py:1"],
            }
        ],
        "comparison": alternatives.run_comparison(),
        "coverage_backend": {
            "passed": 10,
            "failed": 0,
            "total_percent": 90.0,
            "layers": {
                "api": {
                    "statements": 10,
                    "covered": 9,
                    "branches": 2,
                    "covered_branches": 2,
                    "percent": 91.67,
                }
            },
            "tests_by_directory": {"tests": 10},
        },
        "coverage_frontend": {
            "passed": 3,
            "failed": 0,
            "total_statements_percent": 30.0,
            "total_branches_percent": 20.0,
            "groups": {"src/lib": {"statements": 10, "covered": 8, "percent": 80.0}},
            "tests_by_file": {},
        },
    }


def test_render_declares_local_hardware_and_never_claims_production():
    text = run_all.render(sample_data())
    assert "**Todo se midió en LOCAL.**" in text and "Todavía no hay despliegue en vivo" in text
    assert "Test CPU (4 núcleos / 8 hilos)" in text and "7.8 GB" in text
    assert "**1/1 ataques bloqueados" in text and "| **6/6** |" in text
    assert "python -m scripts.benchmarks.run_all" in text


def test_render_shows_an_unblocked_attack_and_its_missing_test():
    text = run_all.render(sample_data(blocked=False))
    assert "**NO**" in text and "falta: `x::y`" in text and "**0/1 ataques bloqueados" in text


def test_hardware_is_detected_or_declared_unknown(monkeypatch):
    info = run_all.hardware()
    assert info["python"] and info["os"]
    assert "cpu" in info or "detection_error" in info
    monkeypatch.setattr(run_all.platform, "system", lambda: "Windows")
    monkeypatch.setattr(
        run_all.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no powershell"))
    )
    assert run_all.hardware()["detection_error"] == "OSError"


def test_main_writes_the_document_and_fails_when_an_attack_is_not_blocked(tmp_path, monkeypatch):
    data = sample_data()
    monkeypatch.setattr(run_all, "ROOT", tmp_path)
    monkeypatch.setattr(run_all, "hardware", lambda: data["hardware"])
    monkeypatch.setattr(run_all, "git_commit", lambda: "abc1234")
    monkeypatch.setattr(run_all, "measure_latency", lambda n: data["latency"])
    monkeypatch.setattr(attacks, "run_attack_matrix", lambda python: data["attacks"])
    monkeypatch.setattr(coverage_report, "backend", lambda python: data["coverage_backend"])
    monkeypatch.setattr(coverage_report, "frontend", lambda: data["coverage_frontend"])
    assert run_all.main(["--n", "5"]) == 0
    assert (tmp_path / "docs" / "RESULTS.md").read_text(encoding="utf-8").startswith("# Resultados medidos")
    assert (
        json.loads((tmp_path / "docs" / "results" / "results.json").read_text(encoding="utf-8"))["commit"]
        == "abc1234"
    )
    monkeypatch.setattr(attacks, "run_attack_matrix", lambda python: sample_data(blocked=False)["attacks"])
    assert run_all.main(["--n", "5"]) == 1


def test_git_commit_and_latency_subprocess_wrappers(tmp_path, monkeypatch):
    assert re.fullmatch(r"[0-9a-f]{7,}(-dirty)?|unknown", run_all.git_commit())
    monkeypatch.setattr(run_all, "ROOT", tmp_path)

    def fake_run(command, **kwargs):
        Path(command[command.index("--json") + 1]).write_text('{"n": 3}', encoding="utf-8")
        return SimpleNamespace(returncode=0)

    (tmp_path / "docs" / "results").mkdir(parents=True)
    monkeypatch.setattr(run_all.subprocess, "run", fake_run)
    assert run_all.measure_latency(3) == {"n": 3}
    monkeypatch.setattr(
        run_all.subprocess,
        "run",
        lambda *a, **k: (_ for _ in ()).throw(subprocess.CalledProcessError(1, "git")),
    )
    assert run_all.git_commit() == "unknown"


def test_the_committed_results_were_generated_not_handwritten():
    text = (ROOT / "docs" / "RESULTS.md").read_text(encoding="utf-8")
    data = json.loads((ROOT / "docs" / "results" / "results.json").read_text(encoding="utf-8"))
    assert text == run_all.render(data)
    assert all(row["blocked"] for row in data["attacks"])


@pytest.mark.parametrize("module", [attacks, alternatives, coverage_report, latency, run_all])
def test_benchmark_modules_document_what_they_measure(module):
    assert module.__doc__ and len(module.__doc__.strip()) > 40


def test_one_failing_case_makes_the_attack_not_blocked(monkeypatch):
    """Bloqueado = TODOS los casos verdes; uno rojo basta para que la matriz diga NO."""
    real = "engine/tests/test_evaluator.py::test_invalid_amount_is_rejected_not_escalated"
    monkeypatch.setattr(attacks, "ATTACKS", (attacks.Attack("Reglas", "Montos", (real,)),))

    def fake_run(command, env, **kwargs):
        Path(env["AGENTBUYER_OUTCOMES_PATH"]).write_text(
            json.dumps(
                [
                    {
                        "nodeid": f"{real}[zero]",
                        "file": "engine/tests/test_evaluator.py",
                        "line": 141,
                        "outcome": "passed",
                    },
                    {
                        "nodeid": f"{real}[negative]",
                        "file": "engine/tests/test_evaluator.py",
                        "line": 141,
                        "outcome": "failed",
                    },
                ]
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(attacks.subprocess, "run", fake_run)
    row = attacks.run_attack_matrix()[0]
    assert row["blocked"] is False and (row["passed"], row["total"]) == (1, 2)


def test_an_attack_with_one_missing_test_is_not_blocked_even_if_the_rest_pass(monkeypatch):
    real = "engine/tests/test_evaluator.py::test_invalid_amount_is_rejected_not_escalated"
    gone = "engine/tests/test_evaluator.py::test_was_deleted"
    monkeypatch.setattr(attacks, "ATTACKS", (attacks.Attack("Reglas", "Montos", (real, gone)),))
    row = attacks.run_attack_matrix()[0]
    assert row["passed"] == row["total"] == 8
    assert row["blocked"] is False and row["missing"] == [gone]
