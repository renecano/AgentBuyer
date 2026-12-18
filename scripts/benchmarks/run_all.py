"""Regenera docs/RESULTS.md COMPLETO (y docs/results/results.json con los datos crudos).

    python -m scripts.benchmarks.run_all [--n 500]

Requiere el entorno de desarrollo (requirements-dev.txt) y `npm ci` en frontend/.
Tarda unos minutos: corre la suite completa con cobertura, la matriz de ataques, la
comparación contra alternativas y la medición de latencias.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from scripts.benchmarks import alternatives, attacks, coverage_report

ROOT = Path(__file__).resolve().parents[2]


def hardware() -> dict:
    info: dict[str, object] = {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": sys.version.split()[0],
    }
    try:
        if platform.system() == "Windows":
            script = (
                "$c=Get-CimInstance Win32_Processor; $m=Get-CimInstance Win32_ComputerSystem; "
                "Write-Output ($c.Name.Trim() + '|' + $c.NumberOfCores + '|' + $c.NumberOfLogicalProcessors + '|' + $m.TotalPhysicalMemory)"
            )
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", script], capture_output=True, text=True, check=True
            ).stdout
            cpu, cores, threads, memory = out.strip().split("|")
        else:
            text = Path("/proc/cpuinfo").read_text()
            cpu = next(
                line.split(":", 1)[1].strip() for line in text.splitlines() if line.startswith("model name")
            )
            threads = str(os.cpu_count())
            cores = threads
            memory = str(
                int(
                    next(
                        line.split()[1]
                        for line in Path("/proc/meminfo").read_text().splitlines()
                        if line.startswith("MemTotal")
                    )
                )
                * 1024
            )
        info.update(cpu=cpu, cores=int(cores), threads=int(threads), ram_gb=round(int(memory) / 1024**3, 1))
    except Exception as error:  # noqa: BLE001 — el hardware se declara como desconocido, nunca se inventa
        info["detection_error"] = type(error).__name__
    return info


def git_commit() -> str:
    """Commit medido; "-dirty" si el árbol tenía cambios sin commit al generar."""
    try:
        return subprocess.run(
            ["git", "describe", "--always", "--dirty", "--abbrev=7"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:  # noqa: BLE001
        return "unknown"


def measure_latency(n: int) -> dict:
    out = ROOT / "docs" / "results" / ".latency.tmp.json"
    subprocess.run(
        [sys.executable, "-m", "scripts.benchmarks.latency", "--n", str(n), "--json", str(out)],
        cwd=ROOT,
        capture_output=True,
        check=True,
    )
    data = json.loads(out.read_text(encoding="utf-8"))
    out.unlink()
    return data


def _ms(stats: dict) -> str:
    return f"| {stats['n']} | {stats['p50']:.2f} | {stats['p95']:.2f} | {stats['p99']:.2f} | {stats['mean']:.2f} | {stats['min']:.2f} | {stats['max']:.2f} |"


def render(data: dict) -> str:
    hw, lat, matrix, comparison, back, front = (
        data["hardware"],
        data["latency"],
        data["attacks"],
        data["comparison"],
        data["coverage_backend"],
        data["coverage_frontend"],
    )
    blocked = sum(row["blocked"] for row in matrix)
    cases = sum(row["total"] for row in matrix)
    models = list(comparison[0]["results"])
    lines = [
        "# Resultados medidos",
        "",
        "> **Generado** por `python -m scripts.benchmarks.run_all` (no editar a mano: se regenera completo).",
        f"> Commit medido `{data['commit']}` (`-dirty` = con cambios sin commit al generar) · {data['generated_at']} · datos crudos en `docs/results/results.json`.",
        "",
        "**Todo se midió en LOCAL.** Todavía no hay despliegue en vivo (Fase 9B): ninguna cifra de",
        "este documento es de producción, de red ni de TLS. Las latencias son del servidor en proceso.",
        "",
        "## Hardware y entorno",
        "",
        "| | |",
        "|---|---|",
        f"| CPU | {hw.get('cpu', 'desconocido')} ({hw.get('cores', '?')} núcleos / {hw.get('threads', '?')} hilos) |",
        f"| RAM | {hw.get('ram_gb', '?')} GB |",
        f"| Sistema | {hw['os']} |",
        f"| Python | {hw['python']} |",
        "| Equipo | Laptop personal con Windows, con el resto de su carga habitual (sin aislamiento de CPU) |",
        "",
        "## 1. Latencia",
        "",
        f"App real en **modo producción** (sin `AUTH_DEV_MODE`), base SQLite nueva migrada al arrancar, cliente ASGI en el mismo proceso (sin red). N = {lat['n']} por operación, tras {lat['warmup']} llamadas de calentamiento descartadas. Percentil por rango más cercano (un valor observado). Milisegundos.",
        "",
        "| Operación | N | p50 | p95 | p99 | media | mín | máx |",
        "|---|---|---|---|---|---|---|---|",
        f"| `POST /mandates` (verifica la firma Ed25519 de la persona, la llave, el nonce y guarda) {_ms(lat['create_mandate'])}",
        f"| `POST /verify` (firma de la persona y del agente, anti-replay, engine, firewall determinista, reserva atómica, ledger) {_ms(lat['verify'])}",
        f"| Ed25519: firmar los bytes de un mandato ({lat['message_bytes']} B) {_ms(lat['ed25519_sign'])}",
        f"| Ed25519: verificar esa firma {_ms(lat['ed25519_verify'])}",
        f"| Canonicalización JCS del mandato (spec v2) {_ms(lat['mandate_canonical_bytes'])}",
        "",
        (
            f"Veredictos de las {lat['verify']['n']} verificaciones medidas: {', '.join(f'{k} {v}' for k, v in lat['verify_verdicts'].items())}. "
            f"Verificar la cadena completa del ledger ({lat['ledger_verify_full_chain']['events']} eventos): {lat['ledger_verify_full_chain']['ms']:.1f} ms, válida: {lat['ledger_verify_full_chain']['valid']}."
        ),
        "",
        (
            "Lectura: la criptografía es una fracción pequeña de cada petición (verificar una firma ronda "
            f"{lat['ed25519_verify']['p50']:.2f} ms frente a {lat['verify']['p50']:.1f} ms de `/verify`); el resto es validación, "
            "transacciones SQLite con escritura síncrona y el evento del ledger. Sin búsqueda de OpenAI: `/agent/run` con "
            "búsqueda real depende de la latencia del proveedor y no se mide aquí."
        ),
        "",
        "## 2. Matriz de ataques",
        "",
        (
            f"Generada **ejecutando** los tests de cada ataque en esta corrida: **{blocked}/{len(matrix)} ataques bloqueados, {cases} casos**. "
            "Un ataque cuenta como bloqueado solo si todos sus casos pasan (cada test afirma el rechazo)."
        ),
        "",
        "Los bypass de firma **A–E** se definen aquí (no estaban definidos antes) con los ataques del sondeo permanente `tests/test_mandate_signature_attacks.py`.",
        "",
        "| Familia | Ataque | Bloqueado | Casos | Tests (archivo:línea) |",
        "|---|---|---|---|---|",
    ]
    for row in matrix:
        status = "**sí**" if row["blocked"] else "**NO**"
        where = "<br>".join(f"`{loc}`" for loc in row["locations"]) or "—"
        if row["missing"]:
            where += "<br>falta: " + ", ".join(f"`{m}`" for m in row["missing"])
        note = f" — {row['note']}" if row["note"] else ""
        lines.append(
            f"| {row['family']} | {row['attack']}{note} | {status} | {row['passed']}/{row['total']} | {where} |"
        )
    lines += [
        "",
        "## 3. Comparación contra alternativas simples",
        "",
        (
            "Mismo banco de ataques contra cuatro **modelos de referencia ejecutables**, con criptografía real "
            "(`scripts/benchmarks/alternatives.py`): (a) API key compartida / HMAC, (b) solo sesión bearer, "
            "(c) el servidor firma por la persona (el diseño anterior de AgentBuyer) y (d) AgentBuyer. Cada ataque "
            "recibe solo los secretos que el atacante obtuvo; ✅ = el verificador del modelo rechazó lo que pudo fabricar."
        ),
        "",
        "| Ataque | " + " | ".join(models) + " | Evidencia en el sistema real |",
        "|---|" + "---|" * len(models) + "---|",
    ]
    for row in comparison:
        marks = " | ".join("✅" if row["results"][m] else "❌" for m in models)
        lines.append(f"| {row['attack']} | {marks} | `{alternatives.REAL_EVIDENCE[row['attack']]}` |")
    totals = {m: sum(row["results"][m] for row in comparison) for m in models}
    lines += [
        "| **Bloqueados** | " + " | ".join(f"**{totals[m]}/{len(comparison)}**" for m in models) + " | |",
        "",
        "Límites honestos de esta comparación:",
        "- Las alternativas están en su forma más simple. Defensas ortogonales (nonce anti-replay, MFA al crear) se pueden añadir a cualquiera; por eso el replay está en la matriz de ataques y no aquí.",
        '- "Filtración de los secretos del servidor" es una fuga de claves (base de secretos, backup, log), no ejecución de código: un servidor tomado puede saltarse cualquier verificación en cualquier modelo. Lo que AgentBuyer conserva es que la firma de la persona no se puede fabricar, de modo que un verificador honesto (o una auditoría del ledger) distingue lo que la persona autorizó.',
        "- Robar a la vez la sesión **y** el correo de la persona sí permite registrar una llave nueva en AgentBuyer: el step-up por correo es la barrera, y un factor más fuerte (WebAuthn) queda fuera del alcance actual.",
        "",
        "## 4. Cobertura y tests por capa",
        "",
        f"Backend: **{back['passed']} tests verdes**, {back['failed']} fallidos; cobertura total con ramas **{back['total_percent']:.2f} %** (umbral del CI: 89 %).",
        "",
        "| Capa | Qué contiene | Sentencias | Ramas | Cobertura (líneas + ramas) |",
        "|---|---|---|---|---|",
    ]
    for key, label in coverage_report.LAYERS.items():
        layer = back["layers"].get(key)
        if layer:
            lines.append(
                f"| `{key}/` | {label} | {layer['covered']}/{layer['statements']} | {layer['covered_branches']}/{layer['branches']} | {layer['percent']:.2f} % |"
            )
    lines += ["", "Tests por directorio:", "", "| Directorio | Tests |", "|---|---|"]
    lines += [f"| `{d}` | {c} |" for d, c in back["tests_by_directory"].items()]
    lines += [
        "",
        f"Frontend (Vitest): **{front['passed']} tests verdes**, {front['failed']} fallidos; cobertura de sentencias {front['total_statements_percent']:.2f} %, ramas {front['total_branches_percent']:.2f} %.",
        "",
        "| Grupo | Sentencias cubiertas | Cobertura |",
        "|---|---|---|",
    ]
    lines += [
        f"| `{g}` | {v['covered']}/{v['statements']} | {v['percent']:.2f} % |"
        for g, v in sorted(front["groups"].items())
    ]
    lines += [
        "",
        "La lógica de `src/lib` (firma, canonicalización, llaves, presentación) está cubierta por tests unitarios; los componentes React no tienen tests unitarios (Vitest corre en Node sin DOM). Los cubren el recorrido en navegador de cada fase y, desde la Fase 11, el E2E con Playwright.",
        "",
        "## Cómo regenerarlo",
        "",
        "```bash",
        "pip install -r requirements-dev.txt",
        "(cd frontend && npm ci)",
        "python -m scripts.benchmarks.run_all          # N = 500 por operación",
        "```",
        "",
        (
            "`tests/test_benchmarks.py` comprueba en cada corrida de la suite que este documento es exactamente "
            "el render de `docs/results/results.json`: si alguien lo edita a mano o cambia el render sin regenerar, "
            "el CI falla. Las cifras de latencia varían entre corridas y equipos; las de seguridad no deberían."
        ),
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Regenerate docs/RESULTS.md")
    parser.add_argument("--n", type=int, default=500)
    args = parser.parse_args(argv)
    (ROOT / "docs" / "results").mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "commit": git_commit(),
        "hardware": hardware(),
        "latency": measure_latency(args.n),
        "attacks": attacks.run_attack_matrix(sys.executable),
        "comparison": alternatives.run_comparison(),
        "coverage_backend": coverage_report.backend(sys.executable),
        "coverage_frontend": coverage_report.frontend(),
    }
    (ROOT / "docs" / "results" / "results.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    (ROOT / "docs" / "RESULTS.md").write_text(render(data), encoding="utf-8", newline="\n")
    failed_attacks = [row["attack"] for row in data["attacks"] if not row["blocked"]]
    print(
        f"docs/RESULTS.md regenerated; attacks blocked {len(data['attacks']) - len(failed_attacks)}/{len(data['attacks'])}"
    )
    return (
        1
        if failed_attacks or data["coverage_backend"]["failed"] or data["coverage_frontend"]["failed"]
        else 0
    )


if __name__ == "__main__":
    raise SystemExit(main())
