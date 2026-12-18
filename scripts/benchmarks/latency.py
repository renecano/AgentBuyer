"""Latencias medidas (Fase 10, punto 1), en LOCAL y en proceso.

    python -m scripts.benchmarks.latency --json out.json [--n 200]

Qué se mide y cómo:
- La app real (api.main) en MODO PRODUCCIÓN (sin AUTH_DEV_MODE): base SQLite nueva en
  un directorio temporal, migrada al arrancar; JWT_SECRET, SERVICE_API_KEY y
  AGENT_SIGNING_KEY de prueba generados aquí. Fuente de ofertas demo (sin red): /verify
  usa el firewall semántico determinista, sin OpenAI.
- Cliente: el TestClient de FastAPI (ASGI en el mismo proceso, SIN red ni TLS). Mide el
  costo del servidor (validación, firma, engine, transacción SQLite, ledger), no la red.
- La persona entra y registra su llave por el flujo real (código por correo, leído de
  un SMTP capturado en memoria). Cada mandato se firma en el cliente ANTES de medir: el
  tiempo de POST /mandates es solo el del servidor.
- /verify: un intento por mandato (camino APPROVE completo, con firma del agente,
  anti-replay, reserva atómica y evento del ledger).
- Ed25519 aislado: firma y verificación de los bytes canónicos de un mandato real.
- Calentamiento descartado (20 llamadas de cada tipo); N fijo.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import secrets
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

WARMUP = 20


def _percentiles(samples_ms: list[float]) -> dict:
    ordered = sorted(samples_ms)

    def pct(p: float) -> float:
        # Percentil por rango más cercano: el valor en la posición ceil(p·N) (1-based),
        # es decir, un valor que de verdad se observó.
        index = max(0, min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1))
        return round(ordered[index], 3)

    return {
        "n": len(ordered),
        "p50": pct(50),
        "p95": pct(95),
        "p99": pct(99),
        "mean": round(statistics.fmean(ordered), 3),
        "min": round(ordered[0], 3),
        "max": round(ordered[-1], 3),
    }


def _configure_production_env(tmp: Path) -> None:
    from mandate.sign import generate_keypair

    os.environ.update(
        {
            "DATABASE_URL": f"sqlite:///{(tmp / 'bench.db').as_posix()}",
            "JWT_SECRET": secrets.token_urlsafe(48),
            "SERVICE_API_KEY": secrets.token_urlsafe(32),
            "AGENT_SIGNING_KEY": generate_keypair()[0],
            # Explícitos: un .env local (load_dotenv) no puede colar modo dev ni una llave con gasto.
            "AUTH_DEV_MODE": "false",
            "OFFER_SOURCE": "demo",
            "OPENAI_API_KEY": "",
            "SMTP_USER": "bench@agentbuyer.example",
            "SMTP_HOST": "127.0.0.1",
            "SMTP_PORT": "1025",
            "SMTP_SECURITY": "none",
            "AGENT_RUN_GLOBAL_DAILY_CAP": "100000",
        }
    )


def measure(n: int) -> dict:
    import logging

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp_name:
        _configure_production_env(Path(tmp_name))
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519
        from fastapi.testclient import TestClient

        import api.verify as verify_api
        from api.main import app
        from core import notifications
        from core.agent_keys import AGENT_SIGNATURE_FIELD, sign_attempt
        from core.key_challenges import registration_message
        from mandate.mandate_message import MANDATE_PURPOSE_V2, mandate_signing_message
        from scripts.staging_smoke import code_from

        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("httpx2").setLevel(logging.WARNING)
        inbox: list[str] = []

        class CaptureSMTP:
            def __init__(self, host, port, timeout=None):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def sendmail(self, sender, recipients, raw):
                import email

                message = email.message_from_string(raw)
                for part in message.walk():
                    payload = part.get_payload(decode=True)
                    if part.get_content_type() == "text/plain" and isinstance(payload, bytes):
                        inbox.append(payload.decode("utf-8"))

        notifications.smtplib.SMTP = CaptureSMTP  # type: ignore[assignment,misc]
        person = "bench.person@example.com"
        service = {"X-Service-Key": os.environ["SERVICE_API_KEY"]}
        with TestClient(app) as client:
            client.post("/auth/email/start", json={"email": person}).raise_for_status()
            token = client.post(
                "/auth/email/check",
                json={"email": person, "code": code_from({"Subject": "", "Text": inbox[-1]})},
            ).json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}
            client.post("/keys/step-up/start", headers=headers).raise_for_status()
            challenge = client.post(
                "/keys/challenge",
                json={"code": code_from({"Subject": "", "Text": inbox[-1]})},
                headers=headers,
            ).json()
            device = ed25519.Ed25519PrivateKey.generate()
            public_hex = (
                device.public_key()
                .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
                .hex()
            )
            proof = device.sign(
                registration_message(challenge["challenge_id"], challenge["nonce"], person, public_hex)
            ).hex()
            key_id = client.post(
                "/keys",
                json={
                    "public_key": public_hex,
                    "challenge_id": challenge["challenge_id"],
                    "signature": proof,
                },
                headers=headers,
            ).json()["key_id"]

            def signed_body(index: int) -> tuple[dict, bytes]:
                created = datetime.now(UTC)
                stamp = lambda moment: moment.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
                inputs = {
                    "purpose": MANDATE_PURPOSE_V2,
                    "mandate_id": f"mnd_bench_{index}_{secrets.token_hex(3)}",
                    "agent_id": "agt_saturday",
                    "constraints": {
                        "max_amount_per_purchase": "150",
                        "currency": "USD",
                        "allowed_categories": ["travel.flights"],
                        "allowed_merchants": ["mch_vuelaya"],
                        "max_uses": 3,
                        "conditions": [{"type": "price_below", "value": "150"}],
                        "off_session_consent": True,
                        "monthly_budget": "400",
                    },
                    "search_fields": {"origin": "BUE", "destination": "COR", "departure_date": "2027-01-20"},
                    "created_at": stamp(created),
                    "expires_at": stamp(
                        (created + timedelta(days=30)).replace(hour=23, minute=59, second=59)
                    ),
                    "nonce": secrets.token_hex(16),
                    "key_id": key_id,
                }
                message = mandate_signing_message(**inputs, owner_email=person, public_key=public_hex)
                body = {
                    "purpose": inputs["purpose"],
                    "mandate_id": inputs["mandate_id"],
                    "human": {"id": "hum_bench", "display_name": "Bench Person", "email": person},
                    "agent": {"id": "agt_saturday", "display_name": "Saturday"},
                    "constraints": inputs["constraints"],
                    "search_fields": inputs["search_fields"],
                    "expires_at": inputs["expires_at"],
                    "created_at": inputs["created_at"],
                    "nonce": inputs["nonce"],
                    "key_id": key_id,
                    "signature": device.sign(message).hex(),
                }
                return body, message

            def attempt(mandate_id: str) -> dict:
                body = {
                    "attempt_id": f"att_bench_{secrets.token_hex(6)}",
                    "mandate_id": mandate_id,
                    "presented_by_agent": "agt_saturday",
                    "nonce": secrets.token_hex(16),
                    "created_at": verify_api.attempt_timestamp(verify_api._utcnow()),
                    "purchase": {
                        "merchant_id": "mch_vuelaya",
                        "merchant_name": "VuelaYa",
                        "category": "travel.flights",
                        "amount_cents": 12000,
                        "currency": "USD",
                        "description": "Flight BUE->COR (benchmark)",
                        "metadata": {
                            "price_cents": 12000,
                            "source": "demo",
                            "url": "https://vuelaya.example/bench",
                        },
                    },
                }
                body[AGENT_SIGNATURE_FIELD] = sign_attempt("agt_saturday", body)
                return body

            create_ms: list[float] = []
            verify_ms: list[float] = []
            verdicts: dict[str, int] = {}
            created_ids: list[str] = []
            for index in range(WARMUP + n):
                body, _ = signed_body(index)
                started = time.perf_counter()
                response = client.post("/mandates", json=body, headers=headers)
                elapsed = (time.perf_counter() - started) * 1000
                if response.status_code != 201:
                    raise RuntimeError(f"POST /mandates: {response.status_code} {response.text[:200]}")
                if index >= WARMUP:
                    create_ms.append(elapsed)
                created_ids.append(body["mandate_id"])
            for index, mandate_id in enumerate(created_ids):
                body = attempt(mandate_id)
                started = time.perf_counter()
                response = client.post("/verify", json=body, headers=service)
                elapsed = (time.perf_counter() - started) * 1000
                if response.status_code != 200:
                    raise RuntimeError(f"/verify: {response.status_code} {response.text[:200]}")
                verdict = response.json()["verdict"]
                if index >= WARMUP:
                    verify_ms.append(elapsed)
                    verdicts[verdict] = verdicts.get(verdict, 0) + 1
            ledger_started = time.perf_counter()
            ledger = client.get("/ledger/verify", headers=headers).json()
            ledger_ms = (time.perf_counter() - ledger_started) * 1000
        from core import db

        db.dispose()  # suelta el archivo de la base (Windows no borra un archivo abierto)

        # Ed25519 aislado, sobre los bytes canónicos de un mandato real.
        crypto_inputs = {
            "purpose": MANDATE_PURPOSE_V2,
            "mandate_id": "mnd_bench_crypto",
            "agent_id": "agt_saturday",
            "constraints": {
                "max_amount_per_purchase": "150",
                "currency": "USD",
                "allowed_categories": ["travel.flights"],
                "allowed_merchants": ["mch_vuelaya"],
                "max_uses": 3,
                "conditions": [{"type": "price_below", "value": "150"}],
                "off_session_consent": True,
                "monthly_budget": "400",
            },
            "search_fields": {"origin": "BUE", "destination": "COR", "departure_date": "2027-01-20"},
            "created_at": "2026-12-18T12:00:00Z",
            "expires_at": "2027-01-17T23:59:59Z",
            "nonce": "ab" * 16,
            "key_id": "key_" + "0" * 32,
            "owner_email": person,
            "public_key": "00" * 32,
        }
        sample_message = mandate_signing_message(**crypto_inputs)
        sample_key = ed25519.Ed25519PrivateKey.generate()
        public = sample_key.public_key()
        crypto_n = 5000
        sign_ms, verify_sig_ms, canon_ms = [], [], []
        for _ in range(crypto_n):
            started = time.perf_counter()
            signature = sample_key.sign(sample_message)
            sign_ms.append((time.perf_counter() - started) * 1000)
            started = time.perf_counter()
            public.verify(signature, sample_message)
            verify_sig_ms.append((time.perf_counter() - started) * 1000)
        for _ in range(1000):
            started = time.perf_counter()
            mandate_signing_message(**crypto_inputs)
            canon_ms.append((time.perf_counter() - started) * 1000)

        return {
            "n": n,
            "warmup": WARMUP,
            "create_mandate": _percentiles(create_ms),
            "verify": _percentiles(verify_ms),
            "verify_verdicts": verdicts,
            "ledger_verify_full_chain": {
                "events": ledger["total_blocks"],
                "valid": ledger["valid"],
                "ms": round(ledger_ms, 3),
            },
            "ed25519_sign": _percentiles(sign_ms),
            "ed25519_verify": _percentiles(verify_sig_ms),
            "mandate_canonical_bytes": _percentiles(canon_ms),
            "message_bytes": len(sample_message),
            "python": sys.version.split()[0],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AgentBuyer local latency benchmark")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--json", required=True)
    args = parser.parse_args(argv)
    result = measure(args.n)
    Path(args.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
