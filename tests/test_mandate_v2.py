"""Paso 8.3 (P-18): mandato firmado v2 con presupuesto mensual, de punta a punta.

- El backend acepta v1 y v2: el `purpose` del cuerpo dice cuál (sin él, v1). Los
  mandatos v1 guardados antes del 8.3 (sin `purpose` en el documento) siguen
  verificando sin migrarse.
- Una firma v1 nunca verifica como v2 ni al revés, ni al crear ni en /verify.
- El presupuesto firmado (monthly_budget_cents) se aplica por mes calendario UTC: con
  el presupuesto agotado, la siguiente compra NO se aprueba sola (escala a la persona,
  como cualquier límite del engine) y no consume nada; al cambiar el mes vuelve a
  haber presupuesto. Reloj inyectado, sin esperas (R15).
"""

import copy
import secrets
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

import api.verify as verify_api
import core.mandate_store as store_module
import core.signed_mandates as signed_module
from api.main import app
from core import mandate_store
from tests.conftest import (
    REACT_MANDATE_INPUTS,
    TEST_USER_EMAIL,
    KeyRegistrar,
    MandateSigner,
    verify_as_service,
)
from tests.storage import live_state, stored_document, tamper_document

pytestmark = pytest.mark.usefixtures("service_key")

V1 = "agentbuyer:mandate:v1"
V2 = "agentbuyer:mandate:v2"
V1_INPUTS = {key: value for key, value in REACT_MANDATE_INPUTS.items() if key != "purpose"}


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    mandate_store.mandate_store.clear()
    with TestClient(app) as test_client:
        yield test_client
    mandate_store.mandate_store.clear()


@pytest.fixture()
def clock(monkeypatch):
    """UN reloj para el alta (ventana de created_at), /verify (frescura del intento) y
    el almacén (mes en curso y vencimiento)."""

    class Clock:
        now = datetime(2027, 1, 20, 12, 0, tzinfo=UTC)

    for module in (signed_module, verify_api, store_module):
        monkeypatch.setattr(module, "_utcnow", lambda: Clock.now)
    return Clock


@pytest.fixture()
def signer(client, key_registrar, clock):
    signer = MandateSigner(client, key_registrar, TEST_USER_EMAIL, now=lambda: clock.now)
    signer.register()
    return signer


@pytest.fixture()
def v1_signer(client, key_registrar, clock):
    signer = MandateSigner(
        client, key_registrar, TEST_USER_EMAIL, now=lambda: clock.now, base_inputs=V1_INPUTS
    )
    signer.register()
    return signer


def create(client, body: dict):
    return client.post("/mandates", json=body, headers=KeyRegistrar.bearer(TEST_USER_EMAIL))


def buy(client, mandate_id: str, cents: int) -> dict:
    """Una compra como la presenta el agente: vuelo en mch_vuelaya por `cents`."""
    response = verify_as_service(
        client,
        {
            "attempt_id": f"att_{secrets.token_hex(6)}",
            "mandate_id": mandate_id,
            "presented_by_agent": "agt_saturday",
            "purchase": {
                "merchant_id": "mch_vuelaya",
                "merchant_name": "VuelaYa",
                "category": "travel.flights",
                "amount_cents": cents,
                "currency": "USD",
                "description": "Flight BUE-COR",
                "metadata": {"price_cents": cents, "url": "https://www.vuelaya.example/offer"},
            },
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def check(verification: dict, rule: str) -> dict:
    return next(item for item in verification["checks"] if item["rule"] == rule)


def month_usage(client, mandate_id: str) -> dict:
    record = client.get(f"/mandates/{mandate_id}", headers=KeyRegistrar.bearer(TEST_USER_EMAIL))
    assert record.status_code == 200
    return record.json()["month_usage"]


# ── v1 y v2 verifican cada uno lo suyo ──────────────────────────────────────


def test_a_v2_mandate_with_a_budget_is_stored_as_signed_and_buys(client, signer):
    body = signer.body(constraints__monthly_budget="300")
    assert body["purpose"] == V2
    response = create(client, body)
    assert response.status_code == 201, response.text

    stored = stored_document(body["mandate_id"])
    assert stored["purpose"] == V2
    assert stored["constraints"]["monthly_budget_cents"] == 30000
    assert "monthly_budget" not in stored["constraints"]  # se guarda lo FIRMADO (centavos)

    verification = buy(client, body["mandate_id"], 12000)
    assert verification["verdict"] == "APPROVE", verification
    assert check(verification, "signature")["pass"] is True
    assert check(verification, "monthly_budget")["pass"] is True


def test_a_v2_mandate_without_a_budget_buys_with_no_monthly_check(client, signer):
    body = signer.body()
    assert create(client, body).status_code == 201
    assert "monthly_budget_cents" not in stored_document(body["mandate_id"])["constraints"]
    verification = buy(client, body["mandate_id"], 12000)
    assert verification["verdict"] == "APPROVE"
    assert not any(item["rule"] == "monthly_budget" for item in verification["checks"])


def test_a_v1_body_without_purpose_is_still_accepted_and_buys(client, v1_signer):
    body = v1_signer.body()
    assert "purpose" not in body
    assert create(client, body).status_code == 201
    assert stored_document(body["mandate_id"])["purpose"] == V1
    assert buy(client, body["mandate_id"], 12000)["verdict"] == "APPROVE"


def test_a_v1_mandate_stored_before_8_3_still_verifies_without_migration(client, v1_signer):
    """Un documento guardado antes del 8.3 no tiene `purpose`: es v1 y sigue verificando."""
    body = v1_signer.body()
    assert create(client, body).status_code == 201
    tamper_document(body["mandate_id"], lambda document: document.pop("purpose"))
    assert "purpose" not in stored_document(body["mandate_id"])
    verification = buy(client, body["mandate_id"], 12000)
    assert verification["verdict"] == "APPROVE", verification
    assert check(verification, "signature")["pass"] is True


def test_v1_cannot_declare_a_monthly_budget(client, signer):
    """El presupuesto solo existe en v2: el mismo cuerpo declarado como v1 se rechaza
    (D-17) antes incluso de mirar la firma."""
    body = signer.body(constraints__monthly_budget="300")
    del body["purpose"]
    response = create(client, body)
    assert response.status_code == 422
    assert response.json()["detail"].startswith("constraints:")
    assert "monthly_budget" in response.json()["detail"]


@pytest.mark.parametrize("purpose", ["agentbuyer:mandate:v3", "agentbuyer:register-key:v1", "", None])
def test_an_unknown_purpose_is_rejected(client, signer, purpose):
    body = signer.body()
    body["purpose"] = purpose
    response = create(client, body)
    assert response.status_code == 422
    assert response.json()["detail"].startswith("purpose:")


# ── Una versión nunca pasa por la otra ──────────────────────────────────────


def test_a_v1_signature_presented_as_v2_is_rejected(client, v1_signer):
    body = v1_signer.body()
    body["purpose"] = V2  # mismos campos, otra versión: el mensaje v2 no es el firmado
    response = create(client, body)
    assert response.status_code == 403
    assert "signature" in response.json()["detail"]


def test_a_v2_signature_presented_as_v1_is_rejected(client, signer):
    body = signer.body()  # v2 sin presupuesto: las constraints también son válidas en v1
    del body["purpose"]
    response = create(client, body)
    assert response.status_code == 403


def test_relabeling_a_stored_mandate_breaks_the_signature(client, signer, v1_signer):
    v2_body = signer.body()
    v1_body = v1_signer.body()
    assert create(client, v2_body).status_code == 201
    assert create(client, v1_body).status_code == 201

    tamper_document(v2_body["mandate_id"], lambda document: document.__setitem__("purpose", V1))
    tamper_document(v1_body["mandate_id"], lambda document: document.__setitem__("purpose", V2))
    for mandate_id in (v2_body["mandate_id"], v1_body["mandate_id"]):
        verification = buy(client, mandate_id, 12000)
        assert verification["verdict"] == "REJECT"
        assert check(verification, "signature")["pass"] is False
        assert live_state(mandate_id)["uses_count"] == 0


def test_stripping_or_inventing_the_budget_after_signing_breaks_the_signature(client, signer):
    """El presupuesto está FIRMADO: quitarlo (para gastar sin tope) o ponerlo donde no
    se firmó invalida el mandato; no se aplica "lo que diga la base"."""
    budgeted = signer.body(constraints__monthly_budget="300")
    unbudgeted = signer.body()
    assert create(client, budgeted).status_code == 201
    assert create(client, unbudgeted).status_code == 201

    tamper_document(
        budgeted["mandate_id"], lambda document: document["constraints"].pop("monthly_budget_cents")
    )
    tamper_document(
        unbudgeted["mandate_id"],
        lambda document: document["constraints"].__setitem__("monthly_budget_cents", 99_999_00),
    )
    for mandate_id in (budgeted["mandate_id"], unbudgeted["mandate_id"]):
        verification = buy(client, mandate_id, 12000)
        assert verification["verdict"] == "REJECT"
        assert check(verification, "signature")["pass"] is False


def test_raising_the_signed_budget_breaks_the_signature(client, signer):
    body = signer.body(constraints__monthly_budget="300")
    assert create(client, body).status_code == 201
    tamper_document(
        body["mandate_id"],
        lambda document: document["constraints"].__setitem__("monthly_budget_cents", 90000),
    )
    assert buy(client, body["mandate_id"], 12000)["verdict"] == "REJECT"


# ── Presupuesto agotado y cambio de mes ─────────────────────────────────────


def test_with_the_budget_used_up_the_next_purchase_is_not_approved(client, signer):
    body = signer.body(constraints__monthly_budget="300")
    assert create(client, body).status_code == 201
    mandate_id = body["mandate_id"]

    assert buy(client, mandate_id, 12000)["verdict"] == "APPROVE"
    assert buy(client, mandate_id, 12000)["verdict"] == "APPROVE"
    assert month_usage(client, mandate_id) == {"month": "2027-01", "uses": 2, "spent_cents": 24000}

    over = buy(client, mandate_id, 12000)  # 240 + 120 > 300
    assert over["verdict"] == "ESCALATE"  # no se aprueba sola: decide la persona
    assert check(over, "monthly_budget")["pass"] is False
    assert "monthly budget" in check(over, "monthly_budget")["detail"]
    # Nada se consumió.
    assert live_state(mandate_id)["uses_count"] == 2
    assert live_state(mandate_id)["amount_spent_cents"] == 24000
    assert month_usage(client, mandate_id)["spent_cents"] == 24000

    # Justo hasta el presupuesto sí cabe (≤): 240 + 60 = 300.
    assert buy(client, mandate_id, 6000)["verdict"] == "APPROVE"
    assert month_usage(client, mandate_id)["spent_cents"] == 30000
    assert buy(client, mandate_id, 1)["verdict"] == "ESCALATE"


def test_the_budget_holds_for_the_rest_of_the_month_and_renews_with_the_next(client, signer, clock):
    clock.now = datetime(2027, 1, 31, 12, 0, tzinfo=UTC)
    body = signer.body(constraints__monthly_budget="200", constraints__max_uses=10)
    assert create(client, body).status_code == 201
    mandate_id = body["mandate_id"]

    assert buy(client, mandate_id, 14000)["verdict"] == "APPROVE"  # price_below 150 es estricto
    assert buy(client, mandate_id, 10000)["verdict"] == "ESCALATE"  # 140 + 100 > 200

    clock.now = datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC)  # el mismo mes, último segundo
    assert buy(client, mandate_id, 10000)["verdict"] == "ESCALATE"

    clock.now = datetime(2027, 2, 1, 0, 0, 0, tzinfo=UTC)  # cambia el mes (UTC)
    assert month_usage(client, mandate_id) == {"month": "2027-02", "uses": 0, "spent_cents": 0}
    renewed = buy(client, mandate_id, 10000)
    assert renewed["verdict"] == "APPROVE", [c for c in renewed["checks"] if not c["pass"]]
    assert month_usage(client, mandate_id) == {"month": "2027-02", "uses": 1, "spent_cents": 10000}
    # El gasto de por vida no se reinicia.
    assert live_state(mandate_id)["amount_spent_cents"] == 24000


def test_the_contract_shape_of_a_wizard_mandate_with_a_budget(client, signer):
    """El cuerpo que arma el wizard con presupuesto (texto tecleado) y lo que se lee."""
    body = signer.body(constraints__monthly_budget="500.50")
    assert body["constraints"]["monthly_budget"] == "500.50"
    assert create(client, body).status_code == 201
    record = client.get(
        f"/mandates/{body['mandate_id']}", headers=KeyRegistrar.bearer(TEST_USER_EMAIL)
    ).json()
    assert record["mandate"]["constraints"]["monthly_budget_cents"] == 50050
    assert record["mandate"]["purpose"] == V2
    listed = client.get("/mandates", headers=KeyRegistrar.bearer(TEST_USER_EMAIL)).json()
    assert [
        item["month_usage"] for item in listed if item["mandate"]["mandate_id"] == body["mandate_id"]
    ] == [{"month": "2027-01", "uses": 0, "spent_cents": 0}]


def test_the_signer_helper_signs_v2_like_the_wizard():
    """Guardia del helper de tests: si dejara de firmar v2, los tests de arriba
    probarían v1 sin decirlo."""
    assert copy.deepcopy(REACT_MANDATE_INPUTS)["purpose"] == V2
