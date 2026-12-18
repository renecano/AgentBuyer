"""Cobertura y conteo de tests por capa (Fase 10, punto 4), medidos en esta corrida."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAYERS = {
    "api": "API HTTP (FastAPI)",
    "audit": "Ledger de auditoría",
    "core": "Servicios (auth, llaves, agente, persistencia, correo)",
    "engine": "Motor de decisión",
    "mandate": "Firma y canonicalización",
    "scripts": "Scripts (humo, verificación del ledger, demo)",
}


def backend(python: str = sys.executable) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "coverage.json"
        run = subprocess.run(
            [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--cov", f"--cov-report=json:{report}"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        summary = re.search(r"(\d+) passed", run.stdout)
        failed = re.search(r"(\d+) failed", run.stdout)
        data = json.loads(report.read_text(encoding="utf-8"))
    layers: dict[str, dict] = {}
    for path, info in data["files"].items():
        top = path.replace("\\", "/").split("/")[0]
        if top not in LAYERS:
            continue
        layer = layers.setdefault(top, {"statements": 0, "covered": 0, "branches": 0, "covered_branches": 0})
        s = info["summary"]
        layer["statements"] += s["num_statements"]
        layer["covered"] += s["covered_lines"]
        layer["branches"] += s.get("num_branches", 0)
        layer["covered_branches"] += s.get("covered_branches", 0)
    for layer in layers.values():
        total = layer["statements"] + layer["branches"]
        layer["percent"] = (
            round(100 * (layer["covered"] + layer["covered_branches"]) / total, 2) if total else 100.0
        )

    collected = subprocess.run(
        [python, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider", "-o", "addopts="],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    ).stdout
    by_dir = Counter(line.split("::")[0].rsplit("/", 1)[0] for line in collected.splitlines() if "::" in line)
    return {
        "passed": int(summary.group(1)) if summary else 0,
        "failed": int(failed.group(1)) if failed else 0,
        "total_percent": round(data["totals"]["percent_covered"], 2),
        "layers": layers,
        "tests_by_directory": dict(sorted(by_dir.items())),
    }


def frontend() -> dict:
    web = ROOT / "frontend"
    with tempfile.TemporaryDirectory() as tmp:
        results = Path(tmp) / "vitest.json"
        coverage_dir = Path(tmp) / "coverage"
        # npx es npx.cmd en Windows: se resuelve la ruta en vez de pasar por un shell.
        npx = shutil.which("npx") or "npx"
        subprocess.run(
            [
                npx,
                "vitest",
                "run",
                "--coverage",
                "--coverage.reporter=json-summary",
                f"--coverage.reportsDirectory={coverage_dir}",
                "--reporter=json",
                f"--outputFile={results}",
            ],
            cwd=web,
            capture_output=True,
            check=False,
        )
        tests = json.loads(results.read_text(encoding="utf-8"))
        summary = json.loads((coverage_dir / "coverage-summary.json").read_text(encoding="utf-8"))
    by_file: Counter[str] = Counter()
    for suite in tests["testResults"]:
        name = Path(suite["name"]).as_posix().split("/frontend/", 1)[-1]
        by_file[name] += len(suite["assertionResults"])
    groups: dict[str, dict] = {}
    for path, info in summary.items():
        if path == "total":
            continue
        group = "src/lib" if "/src/lib/" in path.replace("\\", "/") else "src/components + App"
        entry = groups.setdefault(group, {"statements": 0, "covered": 0})
        entry["statements"] += info["statements"]["total"]
        entry["covered"] += info["statements"]["covered"]
    for entry in groups.values():
        entry["percent"] = (
            round(100 * entry["covered"] / entry["statements"], 2) if entry["statements"] else 100.0
        )
    total = summary["total"]
    return {
        "passed": tests["numPassedTests"],
        "failed": tests["numFailedTests"],
        "total_statements_percent": total["statements"]["pct"],
        "total_branches_percent": total["branches"]["pct"],
        "groups": groups,
        "tests_by_file": dict(sorted(by_file.items())),
    }
