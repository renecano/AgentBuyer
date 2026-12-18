"""Humo de caja negra contra un despliegue en MODO PRODUCCIÓN (Fase 9A).

Recorre el producto entero por HTTP, como lo haría una persona con su navegador, sin
ningún atajo de desarrollo: el código de login y el de step-up llegan POR CORREO (se
leen del capturador Mailpit), la llave del titular se registra con prueba de posesión,
el mandato se firma en el cliente con la spec v2 (la misma de lib/signedMandate.ts),
Saturday compra, se revoca y el intento siguiente se bloquea; el recibo llega por correo
y el ledger verifica.

    python -m scripts.staging_smoke --api http://localhost:18000 --mailpit http://localhost:18025 \\
        --expect-offer-source demo [--report report.json]

Lo usan el job de CI "staging (docker compose)" y el ensayo local (docs/DEPLOY.md). En
9B, contra el despliegue real, se corre igual apuntando a su URL y a un buzón propio
(--mailpit solo aplica a staging; en vivo el código se lee del correo de prueba).

Datos de prueba ficticios (example.com). No imprime códigos, tokens ni llaves (R13).
Sale con código 0 solo si TODOS los pasos pasan; el reporte lleva la duración de cada uno.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from core.key_challenges import registration_message
from mandate.mandate_message import MANDATE_PURPOSE_V2, mandate_signing_message

RECEIPT_SUBJECT = "Purchase authorized under your permission"
LOGIN_SUBJECT = "Your Aegis verification code"
STEP_UP_SUBJECT = "Confirm a new security key"
_CODE = re.compile(r"\b(\d{6})\b")


class SmokeFailure(AssertionError):
    pass


def check(condition: bool, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Mailbox(Protocol):
    """Un buzón de prueba: Mailpit en staging; en los tests, un capturador en memoria."""

    def seen(self, recipient: str) -> set[str]: ...

    def wait_for(self, recipient: str, subject: str, *, after: set[str], timeout: float = 20.0) -> dict: ...


class MailpitMailbox:
    """Lee los correos que capturó Mailpit (API HTTP v1)."""

    def __init__(self, base: str, http: httpx.Client):
        self.base = base.rstrip("/")
        self.http = http

    def wait_for(self, recipient: str, subject: str, *, after: set[str], timeout: float = 20.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            listing = self.http.get(f"{self.base}/api/v1/search", params={"query": f'to:"{recipient}"'})
            listing.raise_for_status()
            for summary in listing.json().get("messages", []):
                if summary["ID"] not in after and summary.get("Subject") == subject:
                    message = self.http.get(f"{self.base}/api/v1/message/{summary['ID']}")
                    message.raise_for_status()
                    return message.json()
            time.sleep(0.3)
        raise SmokeFailure(f"no email {subject!r} arrived for the test recipient within {timeout:.0f}s")

    def seen(self, recipient: str) -> set[str]:
        listing = self.http.get(f"{self.base}/api/v1/search", params={"query": f'to:"{recipient}"'})
        listing.raise_for_status()
        return {summary["ID"] for summary in listing.json().get("messages", [])}


def code_from(message: dict) -> str:
    found = _CODE.findall(message.get("Text", ""))
    check(len(found) == 1, "the email must carry exactly one 6-digit code")
    check(found[0] not in message.get("Subject", ""), "the code must never travel in the subject")
    return found[0]


def run(
    http: httpx.Client,
    mail: Mailbox,
    expect_source: str,
    service_key: str | None,
    steps: list[dict[str, Any]],
) -> None:
    """Corre los pasos en orden; cada uno se anota en `steps` (también el que falla).
    `http` apunta a la API (base_url); en los tests es el TestClient de la app."""
    email = f"staging.{secrets.token_hex(4)}@example.com"
    state: dict[str, Any] = {}

    def step(name: str, action: Callable[[], Any]) -> None:
        started = time.perf_counter()
        try:
            detail = action()
        except Exception as error:
            steps.append(
                {
                    "step": name,
                    "ok": False,
                    "ms": round((time.perf_counter() - started) * 1000),
                    "error": str(error),
                }
            )
            raise
        steps.append(
            {"step": name, "ok": True, "ms": round((time.perf_counter() - started) * 1000), **(detail or {})}
        )

    def health():
        response = http.get("/health")
        check(
            response.status_code == 200 and response.json() == {"status": "ok"},
            f"/health: {response.status_code}",
        )

    def offer_source():
        source = http.get("/agent/offer-source").json()["source"]
        check(source == expect_source, f"offer source is {source!r}, expected {expect_source!r}")
        return {"source": source}

    def login():
        before = mail.seen(email)
        started = http.post("/auth/email/start", json={"email": email})
        check(started.status_code == 200, f"/auth/email/start: {started.status_code} {started.text[:200]}")
        body = started.json()
        check(
            "code_demo" not in body and body.get("sent_via") == "smtp",
            "production must email the code, never return it",
        )
        code = code_from(mail.wait_for(email, LOGIN_SUBJECT, after=before))
        wrong = http.post(
            "/auth/email/check", json={"email": email, "code": "000000" if code != "000000" else "111111"}
        )
        check(wrong.status_code == 401, "a wrong code must be rejected")
        checked = http.post("/auth/email/check", json={"email": email, "code": code})
        check(checked.status_code == 200, f"/auth/email/check: {checked.status_code}")
        state["headers"] = {"Authorization": f"Bearer {checked.json()['access_token']}"}

    def enroll():
        headers = state["headers"]
        before = mail.seen(email)
        started = http.post("/keys/step-up/start", headers=headers)
        check(
            started.status_code == 200 and "code_demo" not in started.json(),
            f"step-up: {started.status_code}",
        )
        code = code_from(mail.wait_for(email, STEP_UP_SUBJECT, after=before))
        challenge = http.post("/keys/challenge", json={"code": code}, headers=headers)
        check(challenge.status_code == 201, f"/keys/challenge: {challenge.status_code}")
        private_key = ed25519.Ed25519PrivateKey.generate()  # en el navegador: WebCrypto, no extraíble
        public_hex = (
            private_key.public_key()
            .public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            .hex()
        )
        issued = challenge.json()
        proof = private_key.sign(
            registration_message(issued["challenge_id"], issued["nonce"], email, public_hex)
        ).hex()
        registered = http.post(
            "/keys",
            json={"public_key": public_hex, "challenge_id": issued["challenge_id"], "signature": proof},
            headers=headers,
        )
        check(registered.status_code == 201, f"/keys: {registered.status_code} {registered.text[:200]}")
        state.update(private_key=private_key, public_hex=public_hex, key_id=registered.json()["key_id"])

    def sign_mandate():
        created = datetime.now(UTC)
        inputs = {
            "purpose": MANDATE_PURPOSE_V2,
            "mandate_id": f"mnd_staging_{secrets.token_hex(4)}",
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
            "search_fields": {
                "origin": "BUE",
                "destination": "COR",
                "departure_date": stamp(created + timedelta(days=30))[:10],
            },
            "created_at": stamp(created),
            "expires_at": stamp((created + timedelta(days=30)).replace(hour=23, minute=59, second=59)),
            "nonce": secrets.token_hex(16),
            "key_id": state["key_id"],
        }
        message = mandate_signing_message(**inputs, owner_email=email, public_key=state["public_hex"])
        body = {
            "purpose": inputs["purpose"],
            "mandate_id": inputs["mandate_id"],
            "human": {"id": "hum_staging", "display_name": "Staging Person", "email": email},
            "agent": {"id": "agt_saturday", "display_name": "Saturday"},
            "constraints": inputs["constraints"],
            "search_fields": inputs["search_fields"],
            "expires_at": inputs["expires_at"],
            "created_at": inputs["created_at"],
            "nonce": inputs["nonce"],
            "key_id": inputs["key_id"],
            "signature": state["private_key"].sign(message).hex(),
        }
        forged = {**body, "constraints": {**body["constraints"], "max_amount_per_purchase": "9000"}}
        check(
            http.post("/mandates", json=forged, headers=state["headers"]).status_code in (400, 401, 403, 422),
            "a tampered mandate must be refused",
        )
        created_response = http.post("/mandates", json=body, headers=state["headers"])
        check(
            created_response.status_code == 201,
            f"/mandates: {created_response.status_code} {created_response.text[:200]}",
        )
        state["mandate_id"] = inputs["mandate_id"]

    def buy():
        before = mail.seen(email)
        result = http.post("/agent/run", json={"mandate_id": state["mandate_id"]}, headers=state["headers"])
        check(result.status_code == 200, f"/agent/run: {result.status_code} {result.text[:200]}")
        body = result.json()
        check(body["discovery_source"] == expect_source, f"discovery_source {body['discovery_source']!r}")
        if expect_source == "demo":
            check(
                all("Demo offer" in offer["details"] for offer in body["flights_seen"]),
                "every demo offer must be labeled",
            )
            check("not a real search" in body["human_readable"], "the run must say it was not a real search")
            check(
                body["purchase_completed"] is True,
                f"demo purchase did not complete: {body['human_readable']}",
            )
            receipt = mail.wait_for(email, RECEIPT_SUBJECT, after=before)
            check("DEMO OFFER" in receipt.get("Text", ""), "the receipt must say the offer was a demo")
            check(state["mandate_id"] not in receipt.get("Subject", ""), "no purchase data in the subject")
        return {"verdict": body.get("verification", {}).get("verdict"), "offers": len(body["flights_seen"])}

    def service_boundary():
        anonymous = http.post("/verify", json={"attempt_id": "att_x", "mandate_id": state["mandate_id"]})
        check(anonymous.status_code == 401, f"/verify without a service key: {anonymous.status_code}")
        wrong = http.post("/verify", json={}, headers={"X-Service-Key": secrets.token_urlsafe(32)})
        check(wrong.status_code == 401, f"/verify with a wrong service key: {wrong.status_code}")
        if service_key:
            authorized = http.post("/verify", json={}, headers={"X-Service-Key": service_key})
            check(
                authorized.status_code not in (401, 403),
                f"/verify with the service key: {authorized.status_code}",
            )

    def revoke_and_block():
        revoked = http.post(f"/mandates/{state['mandate_id']}/revoke", headers=state["headers"])
        check(
            revoked.status_code == 200 and revoked.json()["live_state"]["status"] == "revoked",
            "revoke failed",
        )
        after = http.post("/agent/run", json={"mandate_id": state["mandate_id"]}, headers=state["headers"])
        check(after.status_code == 200, f"/agent/run after revoke: {after.status_code}")
        body = after.json()
        check(body["purchase_completed"] is False, "a revoked mandate must never buy")
        verdict = (body.get("verification") or {}).get("verdict")
        check(verdict in (None, "REJECT"), f"after revocation the verdict must be REJECT, got {verdict}")
        return {"verdict": verdict}

    def ledger():
        verified = http.get("/ledger/verify", headers=state["headers"])
        check(
            verified.status_code == 200 and verified.json()["valid"] is True, f"ledger: {verified.text[:200]}"
        )
        activity = http.get(f"/mandates/{state['mandate_id']}/activity", headers=state["headers"])
        check(activity.status_code == 200, f"activity: {activity.status_code}")
        return {"blocks": verified.json()["total_blocks"]}

    def anonymous_is_refused():
        check(http.get("/mandates").status_code == 401, "listing mandates must need a session")
        check(http.get("/ledger/verify").status_code == 401, "ledger verification must need a session")

    for name, action in (
        ("health", health),
        ("offer_source", offer_source),
        ("anonymous_refused", anonymous_is_refused),
        ("login_by_email_code", login),
        ("enroll_device_key", enroll),
        ("sign_mandate_v2", sign_mandate),
        ("agent_buys", buy),
        ("service_boundary", service_boundary),
        ("revoke_then_blocked", revoke_and_block),
        ("ledger_verifies", ledger),
    ):
        step(name, action)


def main(
    argv: list[str] | None = None, *, http: httpx.Client | None = None, mail: Mailbox | None = None
) -> int:
    """CLI. `http` y `mail` permiten correr el mismo humo en proceso (tests)."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default="http://localhost:18000")
    parser.add_argument("--mailpit", default="http://localhost:18025")
    parser.add_argument("--expect-offer-source", choices=("demo", "web"), default="demo")
    parser.add_argument(
        "--service-key-env", default="SERVICE_API_KEY", help="variable with the service key (optional)"
    )
    parser.add_argument("--report", help="write the JSON report here")
    args = parser.parse_args(argv)
    steps: list[dict[str, Any]] = []
    ok = True
    http = http or httpx.Client(base_url=args.api.rstrip("/"), timeout=90.0)
    mail = mail or MailpitMailbox(args.mailpit, httpx.Client(timeout=10.0))
    try:
        run(http, mail, args.expect_offer_source, os.getenv(args.service_key_env) or None, steps)
    except Exception as error:  # noqa: BLE001 — frontera del humo: cualquier fallo se reporta con su paso
        ok = False
        print(f"SMOKE FAILED: {error}", file=sys.stderr)
    report = {"ok": ok, "steps": steps, "api": args.api, "at": stamp(datetime.now(UTC))}
    text = json.dumps(report, indent=2)
    print(text)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
