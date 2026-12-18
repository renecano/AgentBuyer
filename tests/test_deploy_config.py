"""9A: invariantes del empaquetado de producción (Dockerfile, staging, CI), estáticas.

El job de CI "docker-staging" construye y prueba la imagen de verdad; esto fija, sin
Docker, las propiedades que no deben perderse en una edición: base por digest, usuario
sin privilegios, sin modo desarrollo ni secretos en los archivos, puertos solo en loopback.
"""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
COMPOSE = yaml.safe_load((ROOT / "deploy" / "staging" / "docker-compose.yml").read_text(encoding="utf-8"))
DOCKERIGNORE = [
    line
    for line in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    if line and not line.startswith("#")
]
WORKFLOW = yaml.safe_load((ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8"))
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}$")


def test_base_image_is_pinned_by_digest_and_multi_stage():
    base = re.search(r"^ARG PYTHON_IMAGE=(\S+)$", DOCKERFILE, re.MULTILINE)
    assert base and DIGEST.search(base.group(1))
    assert DOCKERFILE.count("FROM ${PYTHON_IMAGE} AS ") == 2


def test_runtime_runs_as_an_unprivileged_user_with_a_healthcheck():
    runtime = DOCKERFILE.split("AS runtime", 1)[1]
    assert "USER agentbuyer" in runtime and "--uid 10001" in runtime
    assert "USER root" not in runtime
    assert "HEALTHCHECK" in runtime and "/health" in runtime
    assert "sqlite:////data/" in runtime


def test_image_never_enables_dev_mode_or_carries_secrets():
    instructions = "\n".join(line for line in DOCKERFILE.splitlines() if not line.lstrip().startswith("#"))
    for forbidden in (
        "AUTH_DEV_MODE",
        "JWT_SECRET",
        "SERVICE_API_KEY",
        "AGENT_SIGNING_KEY",
        "OPENAI_API_KEY",
        "SMTP_PASS",
    ):
        assert forbidden not in instructions
    assert DOCKERIGNORE[0] == "**"  # todo excluido salvo lo listado
    assert "**/.env" in DOCKERIGNORE and "**/.env.*" in DOCKERIGNORE
    assert "!tests/" not in DOCKERIGNORE and "!frontend/" not in DOCKERIGNORE


def test_staging_is_production_mode_with_secrets_from_the_session():
    api = COMPOSE["services"]["api"]
    env = api["environment"]
    assert "AUTH_DEV_MODE" not in env
    for secret in ("JWT_SECRET", "SERVICE_API_KEY", "AGENT_SIGNING_KEY"):
        assert env[secret].startswith(f"${{{secret}:?"), f"{secret} must be required from the environment"
    assert env["SMTP_SECURITY"] == "none" and env["SMTP_HOST"] == "mailpit"
    assert api["read_only"] is True and api["cap_drop"] == ["ALL"]


def test_staging_ports_listen_only_on_loopback_and_images_are_pinned():
    for name, service in COMPOSE["services"].items():
        for port in service.get("ports", []):
            assert port.startswith("127.0.0.1:"), f"{name} exposes {port} beyond loopback"
        if "image" in service and "build" not in service:
            assert DIGEST.search(service["image"]), f"{name} image must be pinned by digest"


def test_ci_builds_the_image_and_runs_the_production_smoke():
    job = WORKFLOW["jobs"]["docker-staging"]
    steps = "\n".join(str(step.get("run", "")) for step in job["steps"])
    assert "docker compose -f deploy/staging/docker-compose.yml up -d --build --wait" in steps
    assert "scripts.staging_smoke" in steps and "verify_ledger" in steps
    assert "AUTH_DEV_MODE" not in "".join(str(step.get("env", "")) for step in job["steps"])
    assert steps.count("expect_refusal -e") >= 4


def test_every_action_in_every_workflow_is_pinned_by_commit_sha():
    """Cadena de suministro: una etiqueta (v7) se puede mover; un SHA de commit no."""
    for workflow in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        for job_name, job in yaml.safe_load(workflow.read_text(encoding="utf-8"))["jobs"].items():
            for step in job.get("steps", []):
                if "uses" in step:
                    assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", step["uses"]), (
                        f"{workflow.name}:{job_name} uses {step['uses']} (pin it to a commit SHA)"
                    )


def test_ci_runs_the_browser_e2e_and_the_browser_smoke_against_staging():
    """Fase 11: el E2E corre en su propio job; el humo de navegador (el que irá en vivo en la
    9B) corre contra el staging en modo producción, con el flujo completo por correo."""
    e2e = WORKFLOW["jobs"]["e2e"]
    e2e_runs = "\n".join(str(step.get("run", "")) for step in e2e["steps"])
    assert "npx playwright install --with-deps chromium" in e2e_runs and "npm run e2e" in e2e_runs
    assert "needs" not in e2e  # no espera ni bloquea a los jobs rápidos

    staging = WORKFLOW["jobs"]["docker-staging"]["steps"]
    smoke = next(step for step in staging if "npm run e2e:smoke" in str(step.get("run", "")))
    assert smoke["env"]["E2E_SMOKE_MAILPIT_URL"] and smoke["env"]["E2E_SMOKE_EXPECT_SOURCE"] == "demo"
    names = [step.get("name", "") for step in staging]
    # Antes del reinicio y de las pruebas de arranque fail-closed (que no dejan la pila arriba).
    assert names.index(smoke["name"]) < names.index("Data and ledger survive a restart")
