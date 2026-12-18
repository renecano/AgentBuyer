"""Fase 9A: preparación de producción sin cuentas.

- Tope GLOBAL diario de corridas (P-16), persistente, decidido junto con la cuota del
  usuario (una transacción) y con un 429 que dice cuál de los dos se agotó.
- Llave del agente persistente (AGENT_SIGNING_KEY): obligatoria fuera de desarrollo,
  efímera solo en desarrollo; el servidor solo firma como su agente.
- Modo sin OpenAI honesto (core/offer_source): ofertas de DEMOSTRACIÓN rotuladas en la
  corrida, el ledger y el recibo; con llave, búsqueda real. Ambos caminos probados.
- SMTP_SECURITY: texto plano solo hacia un capturador local.
Red simulada siempre (R15).
"""

from __future__ import annotations

import email as email_lib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi.testclient import TestClient

import api.agent as agent_api
from api.main import app
from api.verify import receipt_details
from audit.log import get_trail_events
from core import agent_keys, llm, merchant_search, notifications, offer_source
from core.agent_keys import (
    AgentKeyConfigError,
    UnknownAgentError,
    agent_public_key,
    get_or_create_agent_keys,
    sign_attempt,
    validate_agent_key_config,
    verify_attempt_signature,
)
from core.merchant_identity import merchant_id_from_url
from core.notifications import PurchaseReceipt, SmtpConfig, SmtpConfigError, render_purchase_receipt
from core.offer_source import DEMO_OFFER_LABEL, OfferSourceConfigError, demo_offers
from core.quotas import DEFAULT_AGENT_RUN_GLOBAL_DAILY_CAP, GLOBAL_SUBJECT, PerSubjectQuota
from tests.conftest import TEST_AGENT_SIGNING_KEY, TEST_USER_EMAIL, FakeClock, verify_as_service
from tests.storage import live_state

pytestmark = pytest.mark.usefixtures("service_key")

ROOT = Path(__file__).resolve().parents[1]
OTHER = "otra.persona@example.com"
THIRD = "tercera.persona@example.com"
SEARCH = {"origin": "BUE", "destination": "COR", "departure_date": "2026-12-05"}
WEB_OFFER = [
    {
        "merchant": "VuelaYa",
        "price": 120.0,
        "currency": "USD",
        "details": "Direct",
        "url": "https://vuelaya.example/1",
    }
]


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda prompt: json.dumps(WEB_OFFER))
    with TestClient(app) as test_client:
        yield test_client


def bearer(email: str) -> dict:
    from core.auth_tokens import create_access_token

    return {"Authorization": f"Bearer {create_access_token(email)}"}


def mandate(mandate_id: str, agent_id: str = "agt_saturday", merchants: list[str] | None = None) -> dict:
    return {
        "mandate_id": mandate_id,
        "human": {"id": "hum_x", "display_name": "X"},
        "agent": {"id": agent_id},
        "search_fields": SEARCH,
        "constraints": {
            "max_amount_per_purchase": 150,
            "allowed_categories": ["travel.flights"],
            "allowed_merchants": merchants or ["mch_vuelaya"],
            "max_uses": 20,
            "conditions": [{"type": "price_below", "value": 150}],
        },
    }


def run(client, mandate_id: str, email: str = TEST_USER_EMAIL):
    return client.post("/agent/run", json={"mandate_id": mandate_id}, headers=bearer(email))


def usage(quota: PerSubjectQuota, subject: str) -> int:
    from sqlalchemy import func, select

    from core.db import read_tx
    from core.db_schema import quota_usage

    with read_tx() as connection:
        return connection.execute(
            select(func.count()).where(quota_usage.c.bucket == quota.bucket, quota_usage.c.subject == subject)
        ).scalar_one()


# ── Tope global (P-16) ────────────────────────────────────────────────────────


@pytest.fixture()
def quotas(monkeypatch):
    clock = FakeClock()
    per_user = PerSubjectQuota(limit=2, window_seconds=3600, clock=clock)
    global_cap = PerSubjectQuota(limit=3, window_seconds=24 * 3600, clock=clock, bucket="agent_run_global")
    monkeypatch.setattr(agent_api, "agent_run_quota", per_user)
    monkeypatch.setattr(agent_api, "agent_run_global_cap", global_cap)
    return per_user, global_cap, clock


@pytest.fixture()
def three_users(signed_poster):
    for mandate_id, email in (("mnd_a", TEST_USER_EMAIL), ("mnd_b", OTHER), ("mnd_c", THIRD)):
        signed_poster.create(mandate(mandate_id), email=email)


def test_global_cap_defaults_to_200_runs_a_day_and_reads_the_environment(monkeypatch):
    default = PerSubjectQuota.agent_runs_global_from_env()
    assert (default.limit, default.window_seconds, default.bucket) == (
        DEFAULT_AGENT_RUN_GLOBAL_DAILY_CAP,
        86400,
        "agent_run_global",
    )
    assert DEFAULT_AGENT_RUN_GLOBAL_DAILY_CAP == 200
    monkeypatch.setenv("AGENT_RUN_GLOBAL_DAILY_CAP", "35")
    assert PerSubjectQuota.agent_runs_global_from_env().limit == 35
    assert agent_api.agent_run_global_cap.bucket != agent_api.agent_run_quota.bucket


@pytest.mark.parametrize("value", ["0", "-5", "lots"])
def test_global_cap_rejects_invalid_values(monkeypatch, value):
    monkeypatch.setenv("AGENT_RUN_GLOBAL_DAILY_CAP", value)
    with pytest.raises(ValueError):
        PerSubjectQuota.agent_runs_global_from_env()


def test_global_cap_stops_every_user_with_a_clear_429(client, three_users, quotas):
    per_user, global_cap, clock = quotas
    assert run(client, "mnd_a").status_code == 200
    assert run(client, "mnd_a").status_code == 200
    assert run(client, "mnd_b", OTHER).status_code == 200
    clock.advance(1800)
    blocked = run(client, "mnd_c", THIRD)  # su primera corrida: su cuota está intacta
    assert blocked.status_code == 429
    assert "all users" in blocked.json()["detail"]
    assert blocked.headers["Retry-After"] == str(24 * 3600 - 1800)
    # La cuota del usuario NO se gastó en una corrida que el tope global rechazó.
    assert usage(per_user, THIRD) == 0
    assert usage(global_cap, GLOBAL_SUBJECT) == 3


def test_a_user_out_of_quota_does_not_spend_the_global_cap(client, three_users, quotas):
    _per_user, global_cap, _clock = quotas
    assert run(client, "mnd_a").status_code == 200
    assert run(client, "mnd_a").status_code == 200
    blocked = run(client, "mnd_a")
    assert blocked.status_code == 429
    assert "all users" not in blocked.json()["detail"]
    assert usage(global_cap, GLOBAL_SUBJECT) == 2
    assert run(client, "mnd_b", OTHER).status_code == 200  # otro usuario sigue pudiendo


def test_global_cap_renews_after_its_24_hour_window(client, three_users, quotas):
    _per_user, _global_cap, clock = quotas
    for mandate_id, email in (("mnd_a", TEST_USER_EMAIL), ("mnd_b", OTHER), ("mnd_c", THIRD)):
        assert run(client, mandate_id, email).status_code == 200
    assert run(client, "mnd_c", THIRD).status_code == 429
    clock.advance(24 * 3600)
    assert run(client, "mnd_c", THIRD).status_code == 200


def test_global_cap_is_persistent_across_processes(client, three_users, quotas):
    _per_user, _global_cap, clock = quotas
    assert run(client, "mnd_a").status_code == 200
    # Otra instancia (otro proceso / reinicio) ve lo mismo: vive en la base.
    restarted = PerSubjectQuota(limit=3, window_seconds=24 * 3600, clock=clock, bucket="agent_run_global")
    assert usage(restarted, GLOBAL_SUBJECT) == 1
    restarted.consume(GLOBAL_SUBJECT)
    restarted.consume(GLOBAL_SUBJECT)
    assert run(client, "mnd_b", OTHER).status_code == 429


def test_scenarios_spend_neither_quota(client, three_users, quotas):
    per_user, global_cap, _clock = quotas
    response = client.post(
        "/agent/run", json={"mandate_id": "mnd_a", "scenario": "trap_offer"}, headers=bearer(TEST_USER_EMAIL)
    )
    assert response.status_code == 200
    assert usage(per_user, TEST_USER_EMAIL) == 0
    assert usage(global_cap, GLOBAL_SUBJECT) == 0


# ── Llave del agente persistente ─────────────────────────────────────────────


def test_api_refuses_to_start_without_agent_key_outside_dev(monkeypatch, caplog):
    monkeypatch.delenv("AGENT_SIGNING_KEY")
    with (
        caplog.at_level("CRITICAL", logger="agentbuyer.startup"),
        pytest.raises(AgentKeyConfigError, match="AGENT_SIGNING_KEY"),
        TestClient(app),
    ):
        pass
    assert "cannot start" in caplog.text


@pytest.mark.parametrize("dev_mode", [True, False])
@pytest.mark.parametrize("bad", ["abc", "zz" * 32, "a9" * 31, "a9" * 33])
def test_malformed_agent_key_never_starts(monkeypatch, dev_mode, bad):
    monkeypatch.setenv("AGENT_SIGNING_KEY", bad)
    if dev_mode:
        monkeypatch.setenv("AUTH_DEV_MODE", "true")
    with pytest.raises(AgentKeyConfigError, match="64 hex"), TestClient(app):
        pass


def test_dev_mode_without_key_uses_an_ephemeral_key(monkeypatch):
    monkeypatch.delenv("AGENT_SIGNING_KEY")
    monkeypatch.setenv("AUTH_DEV_MODE", "true")
    assert validate_agent_key_config() is None
    first = get_or_create_agent_keys("agt_saturday")["pub"]
    agent_keys.clear()  # "reinicio": en desarrollo la llave cambia
    assert get_or_create_agent_keys("agt_saturday")["pub"] != first


def test_configured_key_is_the_platform_agent_identity_and_survives_restarts():
    public = validate_agent_key_config()
    assert public == get_or_create_agent_keys("agt_saturday")["pub"]
    assert get_or_create_agent_keys("agt_saturday")["priv"] == TEST_AGENT_SIGNING_KEY
    attempt = {
        "attempt_id": "att_k",
        "mandate_id": "mnd_k",
        "presented_by_agent": "agt_saturday",
        "nonce": "n",
    }
    attempt["agent_signature"] = sign_attempt("agt_saturday", attempt)
    agent_keys.clear()  # reinicio del proceso
    assert verify_attempt_signature("agt_saturday", attempt) is True


def test_configured_key_accepts_uppercase_and_surrounding_spaces(monkeypatch):
    monkeypatch.setenv("AGENT_SIGNING_KEY", f"  {TEST_AGENT_SIGNING_KEY.upper()}  ")
    assert get_or_create_agent_keys("agt_saturday")["priv"] == TEST_AGENT_SIGNING_KEY


def test_outside_dev_the_server_only_signs_as_its_own_agent():
    with pytest.raises(UnknownAgentError):
        get_or_create_agent_keys("agt_mallory")
    assert agent_public_key("agt_mallory") is None
    assert agent_public_key(None) is None


def test_a_malformed_key_at_runtime_verifies_nothing(monkeypatch):
    attempt = {"attempt_id": "att_m", "nonce": "n"}
    attempt["agent_signature"] = sign_attempt("agt_saturday", attempt)
    monkeypatch.setenv("AGENT_SIGNING_KEY", "not-a-key")
    assert agent_public_key("agt_saturday") is None
    assert verify_attempt_signature("agt_saturday", attempt) is False


def test_a_mandate_for_another_agent_gets_409_and_spends_no_quota(client, signed_poster, quotas):
    per_user, global_cap, _clock = quotas
    signed_poster.create(mandate("mnd_other_agent", agent_id="agt_other"), email=TEST_USER_EMAIL)
    calls = []
    client.app  # noqa: B018 — el cliente ya arrancó
    original = merchant_search._call_web_search
    merchant_search._call_web_search = lambda prompt: calls.append(prompt) or "[]"
    try:
        response = run(client, "mnd_other_agent")
        scenario = client.post(
            "/agent/run",
            json={"mandate_id": "mnd_other_agent", "scenario": "trap_offer"},
            headers=bearer(TEST_USER_EMAIL),
        )
    finally:
        merchant_search._call_web_search = original
    assert response.status_code == 409
    assert "does not operate" in response.json()["detail"]
    assert scenario.status_code == 409
    assert calls == []  # no se buscó nada
    assert usage(per_user, TEST_USER_EMAIL) == 0
    assert usage(global_cap, GLOBAL_SUBJECT) == 0


def test_generate_agent_key_script_prints_a_valid_key(monkeypatch):
    result = subprocess.run(
        [sys.executable, "-m", "scripts.generate_agent_key"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    lines = result.stdout.strip().splitlines()
    assert lines[0].startswith("AGENT_SIGNING_KEY=")
    private_hex = lines[0].split("=", 1)[1]
    monkeypatch.setenv("AGENT_SIGNING_KEY", private_hex)
    public = validate_agent_key_config()
    assert public is not None and public in lines[1]
    assert private_hex not in lines[1]


# ── Fuente de ofertas: demo rotulada o búsqueda real ─────────────────────────


@pytest.fixture()
def real_llm_check(monkeypatch):
    """Deshace el atajo de conftest: la fuente mira la configuración REAL de la llave."""
    monkeypatch.setattr(offer_source, "llm_configured", llm.llm_configured)


@pytest.mark.parametrize(
    ("mode", "key", "expected"),
    [
        ("auto", None, "demo"),
        ("auto", "sk-test-not-a-real-key", "web"),
        ("demo", "sk-test-not-a-real-key", "demo"),
        ("", None, "demo"),
    ],
)
def test_offer_source_resolution(monkeypatch, real_llm_check, mode, key, expected):
    monkeypatch.setenv("OFFER_SOURCE", mode)
    if key:
        monkeypatch.setenv("OPENAI_API_KEY", key)
    assert offer_source.current_offer_source() == expected
    assert offer_source.validate_offer_source_config() == expected


def test_web_source_without_key_refuses_to_start(monkeypatch, real_llm_check):
    monkeypatch.setenv("OFFER_SOURCE", "web")
    with pytest.raises(OfferSourceConfigError, match="OPENAI_API_KEY"), TestClient(app):
        pass


def test_unknown_offer_source_refuses_to_start(monkeypatch):
    monkeypatch.setenv("OFFER_SOURCE", "catalog")
    with pytest.raises(OfferSourceConfigError, match="OFFER_SOURCE"), TestClient(app):
        pass


def test_offer_source_endpoint_reports_the_mode(client, monkeypatch, real_llm_check):
    assert client.get("/agent/offer-source").json() == {"source": "demo"}
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    assert client.get("/agent/offer-source").json() == {"source": "web"}


def stored_mandate(merchants=None, cap=15000, below=15000):
    return {
        "constraints": {
            "allowed_merchants": merchants or ["mch_vuelaya", "mch_despegar"],
            "max_amount_per_purchase_cents": cap,
            "currency": "USD",
            "conditions": [{"type": "price_below", "value_cents": below}] if below else [],
        }
    }


def test_demo_offers_are_labeled_deterministic_and_from_allowed_merchants():
    offers = demo_offers("flights", SEARCH, stored_mandate())
    assert offers == demo_offers("flights", SEARCH, stored_mandate())
    assert len(offers) == 3
    for offer in offers:
        assert offer["details"].startswith(DEMO_OFFER_LABEL)
        assert offer["url"].startswith("https://") and ".example/" in offer["url"]
        assert merchant_id_from_url(offer["url"]) in {"mch_vuelaya", "mch_despegar"}
        assert offer["price_cents"] % 100 == 0 and offer["currency"] == "USD"
    # Límite efectivo 14999 (price_below estricto): dos caben y una no.
    assert [o["price_cents"] for o in offers] == [11600, 13400, 17200]
    assert sum(o["price_cents"] < 15000 for o in offers) == 2


def test_demo_offers_handle_hotels_odd_merchants_and_missing_limits():
    hotel_fields = {
        "destination": "Cordoba",
        "check_in": "2026-12-05",
        "check_out": "2026-12-07",
        "nights": 2,
    }
    hotels = demo_offers(
        "hotels", hotel_fields, stored_mandate(merchants=["mch_buen_viaje"], cap=None, below=None)
    )
    assert hotels and all(merchant_id_from_url(h["url"]) == "mch_buen_viaje" for h in hotels)
    assert "room" in hotels[0]["details"]
    assert hotels[0]["price_cents"] == 7800  # sin límite: base de 100 USD
    assert demo_offers("flights", {"origin": "BUE"}, stored_mandate()) == []
    assert demo_offers("flights", None, stored_mandate()) == []  # type: ignore[arg-type]
    assert merchant_id_from_url(demo_offers("flights", SEARCH, {})[0]["url"]) == "mch_vuelaya"


@pytest.fixture()
def demo_mode(monkeypatch):
    monkeypatch.setenv("OFFER_SOURCE", "demo")

    def no_network(prompt):
        raise AssertionError("demo mode must never call the web search")

    monkeypatch.setattr(merchant_search, "_call_web_search", no_network)


class CapturingSMTP:
    sent: ClassVar[list] = []

    def __init__(self, host, port, timeout=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def login(self, user, password):
        pass

    def sendmail(self, sender, recipients, raw):
        CapturingSMTP.sent.append(raw)


@pytest.fixture()
def smtp(monkeypatch):
    CapturingSMTP.sent = []
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.setenv("SMTP_PASS", "app-password")
    monkeypatch.setattr(notifications.smtplib, "SMTP_SSL", CapturingSMTP)
    return CapturingSMTP


def receipt_text(raw: str) -> str:
    message = email_lib.message_from_string(raw)
    return "\n".join(
        part.get_payload(decode=True).decode("utf-8") for part in message.walk() if not part.is_multipart()
    )


def test_demo_run_is_labeled_in_the_run_the_ledger_and_the_receipt(client, signed_poster, demo_mode, smtp):
    signed_poster.create(mandate("mnd_demo"), email=TEST_USER_EMAIL)
    body = run(client, "mnd_demo").json()

    assert body["discovery_source"] == "demo"
    assert all(o["source"] == "demo" and DEMO_OFFER_LABEL in o["details"] for o in body["flights_seen"])
    assert "DEMO" in body["human_readable"] and "not a real search" in body["human_readable"]
    assert "real search)" not in body["human_readable"]
    assert body["verification"]["verdict"] == "APPROVE" and body["purchase_completed"] is True
    assert body["attempt"]["purchase"]["metadata"]["source"] == "demo"

    events = get_trail_events(mandate_id="mnd_demo")
    run_event = next(e for e in events if e["type"] == "agent_run")
    completed = next(e for e in events if e["type"] == "purchase_completed")
    assert run_event["offer_source"] == "demo" and "DEMO" in run_event["summary"]
    assert completed["offer_source"] == "demo" and "DEMO offer" in completed["summary"]
    assert live_state("mnd_demo")["uses_count"] == 1

    assert len(smtp.sent) == 1
    text = receipt_text(smtp.sent[0])
    assert "DEMO OFFER" in text and "not found by a real search" in text
    assert "Demo offer:" in text  # versión HTML


def test_web_run_says_real_search_and_its_receipt_has_no_demo_label(client, signed_poster, smtp):
    signed_poster.create(mandate("mnd_web"), email=TEST_USER_EMAIL)
    body = run(client, "mnd_web").json()
    assert body["discovery_source"] == "web"
    assert all(o["source"] == "web" for o in body["flights_seen"])
    assert "(real search)" in body["human_readable"] and "DEMO" not in body["human_readable"]
    events = get_trail_events(mandate_id="mnd_web")
    assert next(e for e in events if e["type"] == "agent_run")["offer_source"] == "web"
    assert next(e for e in events if e["type"] == "purchase_completed")["offer_source"] == "web"
    text = receipt_text(smtp.sent[0])
    assert "DEMO" not in text and "Demo offer" not in text


def test_demo_run_without_search_details_reports_no_offers_honestly(client, signed_poster, demo_mode):
    bare = mandate("mnd_bare")
    bare.pop("search_fields")
    signed_poster.create(bare, email=TEST_USER_EMAIL)
    body = run(client, "mnd_bare").json()
    assert body["no_offers"] is True and body["discovery_source"] == "demo"
    event = next(e for e in get_trail_events(mandate_id="mnd_bare") if e["type"] == "agent_run")
    assert event["offer_source"] == "demo" and "No demo offers" in event["summary"]


def test_demo_offers_go_through_the_same_guardian(client, signed_poster, demo_mode):
    """Una oferta de demostración no tiene atajos: el mandato la limita igual."""
    tight = mandate("mnd_tight")
    tight["constraints"]["max_amount_per_purchase"] = 150
    tight["constraints"]["max_uses"] = 1
    signed_poster.create(tight, email=TEST_USER_EMAIL)
    assert run(client, "mnd_tight").json()["purchase_completed"] is True
    second = run(client, "mnd_tight").json()
    assert second["purchase_completed"] is False
    assert second["verification"]["verdict"] in {"REJECT", "ESCALATE"}


def test_an_escalated_demo_offer_keeps_its_label_in_the_receipt():
    assert (
        receipt_details({"metadata": {"source": "demo", "url": "https://vuelaya.example/demo/flights/1"}})[
            "demo_offer"
        ]
        is True
    )
    assert receipt_details({"metadata": {"source": "web"}})["demo_offer"] is False
    assert receipt_details({})["demo_offer"] is False
    base = {
        "recipient_email": "owner@example.com",
        "mandate_id": "mnd_r",
        "attempt_id": "att_r",
        "description": "Flight BUE->COR",
        "merchant_name": "Vuelaya",
        "merchant_id": "mch_vuelaya",
        "amount_cents": 11600,
        "currency": "USD",
        "authorized_at": "2026-12-18T12:00:00+00:00",
        "approved_by_person": True,
    }
    _subject, text, html = render_purchase_receipt(PurchaseReceipt(**base, demo_offer=True))
    assert "DEMO OFFER" in text and "Demo offer:" in html
    _subject, text, html = render_purchase_receipt(PurchaseReceipt(**base))
    assert "DEMO" not in text and "Demo offer" not in html


def test_verify_records_the_demo_flag_for_escalated_demo_offers(client, signed_poster):
    signed_poster.create(mandate("mnd_esc"), email=TEST_USER_EMAIL)
    attempt = {
        "attempt_id": "att_esc_demo",
        "mandate_id": "mnd_esc",
        "presented_by_agent": "agt_saturday",
        "purchase": {
            "merchant_id": "mch_vuelaya",
            "merchant_name": "Vuelaya",
            "category": "travel.flights",
            "amount_cents": 15500,  # supera el tope → ESCALATE
            "currency": "USD",
            "description": f"Flight BUE->COR — {DEMO_OFFER_LABEL}",
            "metadata": {"source": "demo", "url": "https://vuelaya.example/demo/flights/3"},
        },
    }
    result = verify_as_service(client, attempt).json()
    assert result["verdict"] == "ESCALATE"
    stored = next(e for e in get_trail_events(attempt_id="att_esc_demo") if e.get("purchase"))
    assert stored["purchase"]["demo_offer"] is True


# ── SMTP_SECURITY ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("security", "host", "ok"),
    [
        ("ssl", "smtp.example.com", True),
        ("starttls", "smtp.example.com", True),
        ("none", "127.0.0.1", True),
        ("none", "localhost", True),
        ("none", "mailpit", True),
        ("none", "smtp.example.com", False),
        ("plain", "localhost", False),
    ],
)
def test_smtp_security_modes(security, host, ok):
    config = SmtpConfig("sender@example.com", "", host, 1025, 5, security)
    if ok:
        config.validate()
    else:
        with pytest.raises(SmtpConfigError):
            config.validate()


def test_plaintext_smtp_to_a_public_host_refuses_to_start(monkeypatch):
    monkeypatch.setenv("SMTP_SECURITY", "none")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    with pytest.raises(SmtpConfigError), TestClient(app):
        pass


def test_plaintext_capture_never_logs_in_and_starttls_upgrades_before_login(monkeypatch):
    calls: list[str] = []

    class Recorder:
        def __init__(self, host, port, timeout=None):
            calls.append(f"connect {host}:{port}")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def starttls(self, context=None):
            calls.append("starttls")

        def login(self, user, password):
            calls.append("login")

        def sendmail(self, sender, recipients, raw):
            calls.append("send")

    monkeypatch.setattr(notifications.smtplib, "SMTP", Recorder)
    monkeypatch.setenv("SMTP_USER", "sender@example.com")
    monkeypatch.delenv("SMTP_PASS", raising=False)
    monkeypatch.setenv("SMTP_SECURITY", "none")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1025")
    assert SmtpConfig.from_env().configured is True
    result = notifications.enviar_token_otp("someone@example.com", "123456")
    assert result["sent_via"] == "smtp"
    assert calls == ["connect 127.0.0.1:1025", "send"]

    calls.clear()
    monkeypatch.setenv("SMTP_SECURITY", "starttls")
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PASS", "app-password")
    assert notifications.enviar_token_otp("someone@example.com", "123456")["sent_via"] == "smtp"
    assert calls == ["connect smtp.example.com:1025", "starttls", "login", "send"]
    # Sin contraseña, ssl/starttls no están configurados (no se intenta un login vacío).
    monkeypatch.delenv("SMTP_PASS")
    assert SmtpConfig.from_env().configured is False


def test_every_check_detail_is_in_english(client, signed_poster):
    """R14: el panel de verificación mostraba "Agente autorizado." (texto del backend)."""
    signed_poster.create(mandate("mnd_lang"), email=TEST_USER_EMAIL)
    checks = run(client, "mnd_lang").json()["verification"]["checks"]
    identity = next(item for item in checks if item["rule"] == "agent_identity")
    assert identity["detail"] == "Authorized agent."
    spanish = re.compile(r"[áéíóúñ¿¡]|\b(autorizado|mandato|compra|firma)\b", re.IGNORECASE)
    assert [item["detail"] for item in checks if spanish.search(item["detail"])] == []


def test_generate_agent_key_main_prints_a_fresh_pair_each_time(capsys, monkeypatch):
    from scripts import generate_agent_key

    generate_agent_key.main()
    generate_agent_key.main()
    lines = capsys.readouterr().out.strip().splitlines()
    first, second = lines[0].split("=", 1)[1], lines[2].split("=", 1)[1]
    assert first != second
    monkeypatch.setenv("AGENT_SIGNING_KEY", first)
    assert validate_agent_key_config() in lines[1]
