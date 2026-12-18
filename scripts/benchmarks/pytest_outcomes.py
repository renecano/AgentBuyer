"""Plugin de pytest para la matriz de ataques: anota el resultado REAL de cada test
(nodeid, resultado, archivo:línea) en el JSON que indica AGENTBUYER_OUTCOMES_PATH.

    python -m pytest -p scripts.benchmarks.pytest_outcomes <nodeids>
"""

from __future__ import annotations

import json
import os
from typing import Any

_results: dict[str, dict[str, Any]] = {}


def pytest_runtest_logreport(report) -> None:
    path, line, _name = report.location
    entry = _results.setdefault(
        report.nodeid,
        {
            "nodeid": report.nodeid,
            "file": path.replace("\\", "/"),
            "line": (line or 0) + 1,
            "outcome": "passed",
        },
    )
    # Un fallo en cualquier fase (setup, call, teardown) hace fallar el caso.
    if report.failed:
        entry["outcome"] = "failed"
    elif report.skipped and entry["outcome"] == "passed" and report.when in ("setup", "call"):
        entry["outcome"] = "skipped"


def pytest_sessionfinish(session, exitstatus) -> None:
    target = os.environ.get("AGENTBUYER_OUTCOMES_PATH")
    if target:
        with open(target, "w", encoding="utf-8") as handle:
            json.dump(list(_results.values()), handle, indent=2)
