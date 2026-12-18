"""Contrato de API que consume el frontend React (frontend/src) — red de seguridad
para refactorizar el backend sin romper la UI.

Estos tests congelan la FORMA de las respuestas tal como las leen App.tsx,
AccountView.tsx y AuditView.tsx hoy. No validan que la lógica de negocio sea
correcta: cuando un test fija un veredicto o un estado es solo para garantizar
que se ejerce la rama cuya forma se quiere congelar.

Datos: un mandato (mnd_marta_001) FIRMADO por su titular por el camino real (llave
registrada con prueba de posesión, POST /mandates). Hasta el 7.2 era el mandato
semilla que el servidor sellaba al arrancar (P-11: retirado). La búsqueda web SIEMPRE
va mockeada (sin red).
"""

import json
from datetime import datetime
from numbers import Real

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core import mandate_store, merchant_search
from core.mandate_store import get_mandate_signer
from tests.conftest import (
    TEST_USER_EMAIL,
    KeyRegistrar,
    MandateSigner,
    SignedMandatePoster,
    verify_as_service,
)

# 4.2 (P-03): /verify es la verificación del comercio/agente: credencial `service`.
pytestmark = pytest.mark.usefixtures("service_key")

SEED_MANDATE_ID = "mnd_marta_001"  # (nombre histórico: ya no es un seed, ver docstring)
SEED_AGENT_ID = "agt_saturday"
CONTRACT_MANDATE = {
    "mandate_id": SEED_MANDATE_ID,
    "human": {"id": "hum_marta", "name": "Test User", "display_name": "Test User"},
    "agent": {"id": SEED_AGENT_ID, "display_name": "Saturday"},
    "search_fields": {"origin": "BUE", "destination": "COR", "departure_date": "2026-12-05"},
    "constraints": {
        "max_amount_per_purchase": 150,
        "allowed_categories": ["travel.flights"],
        "allowed_merchants": ["mch_vuelaya"],
        "max_uses": 3,
        "conditions": [{"type": "price_below", "value": 150}],
    },
}
VERDICTS = {"APPROVE", "ESCALATE", "REJECT"}
LIVE_STATUSES = {"active", "revoked", "expired"}
LIABLE_PARTIES = {"HUMAN", "MERCHANT", "FRAUDSTER", "AGENT"}

WEB_OFFERS = [
    {
        "merchant": "VuelaYa",
        "price": 130.0,
        "currency": "USD",
        "details": "BUE-COR directo",
        "url": "https://vuelaya.example/1",
    },
    {
        "merchant": "VuelaYa",
        "price": 140.0,
        "currency": "USD",
        "details": "BUE-COR 1 escala",
        "url": "https://vuelaya.example/2",
    },
]


# ── Aislamiento ──────────────────────────────────────────────────────────────


def _clear_backend_state() -> None:
    # Único punto acoplado a internals del backend: si el refactor cambia dónde
    # vive el estado, solo hay que ajustar esta función, no las aserciones.
    mandate_store.mandate_store.clear()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Por defecto la búsqueda web no devuelve nada (nunca se llama a OpenAI)."""
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda prompt: "[]")


@pytest.fixture()
def client(monkeypatch):
    # React inicia sesión por OTP y manda el token en todas sus llamadas. El cliente se
    # autentica como el TITULAR del mandato porque los endpoints por-mandato exigen
    # propiedad: es la misma persona que en el navegador abre SU mandato.
    _clear_backend_state()
    with TestClient(app, headers=KeyRegistrar.bearer(TEST_USER_EMAIL)) as test_client:
        SignedMandatePoster(test_client, KeyRegistrar(test_client, monkeypatch)).create(CONTRACT_MANDATE)
        yield test_client
    _clear_backend_state()


@pytest.fixture()
def web_offers(monkeypatch):
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda prompt: json.dumps(WEB_OFFERS))


# ── Aserciones de forma (espejo de los tipos de frontend/src) ────────────────


def _is_number(value) -> bool:
    return isinstance(value, Real) and not isinstance(value, bool)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_iso_timestamp(value) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def assert_mandate_record(record: dict) -> None:
    """App.tsx `MandateRecord` + AccountView.tsx `MandateRecord`."""
    assert isinstance(record, dict)
    assert {"mandate", "live_state"} <= set(record)

    mandate = record["mandate"]
    assert isinstance(mandate["mandate_id"], str) and mandate["mandate_id"]

    human = mandate["human"]
    assert isinstance(human, dict)
    for key in ("id", "display_name"):
        assert isinstance(human[key], str)
    # App.tsx lee human.name como opcional: el seed lo trae, MandateCreator no.
    assert human.get("name") is None or isinstance(human["name"], str)

    agent = mandate["agent"]
    assert isinstance(agent, dict)
    assert isinstance(agent["id"], str)

    constraints = mandate["constraints"]
    assert isinstance(constraints, dict)
    # 5.1 (P-09, cambio deliberado): dinero en centavos enteros; React convierte al mostrar.
    assert _is_int(constraints["max_amount_per_purchase_cents"])
    assert isinstance(constraints["currency"], str)
    assert isinstance(constraints["allowed_categories"], list)
    assert all(isinstance(item, str) for item in constraints["allowed_categories"])
    assert isinstance(constraints["allowed_merchants"], list)
    assert all(isinstance(item, str) for item in constraints["allowed_merchants"])
    assert _is_int(constraints["max_uses"])
    assert isinstance(constraints["conditions"], list)
    for condition in constraints["conditions"]:
        assert isinstance(condition["type"], str)
        assert _is_int(condition["value_cents"])

    search_fields = mandate["search_fields"]
    assert isinstance(search_fields, dict)
    for key in ("origin", "destination", "departure_date"):
        assert isinstance(search_fields[key], str)

    live_state = record["live_state"]
    assert isinstance(live_state, dict)
    assert isinstance(live_state["status"], str)
    assert live_state["status"] == live_state["status"].lower()
    assert live_state["status"] in LIVE_STATUSES
    assert _is_int(live_state["uses_count"])
    assert _is_int(live_state["amount_spent_cents"])
    assert live_state["revoked_at"] is None or _is_iso_timestamp(live_state["revoked_at"])

    # 8.3: lo que pinta "THIS MONTH (UTC)" en Mission Control y la cuenta (App.tsx
    # `MonthUsage`). Lo traen las lecturas (GET /mandates, /mandates/{id}); el alta no.
    if "month_usage" in record:
        usage = record["month_usage"]
        assert set(usage) == {"month", "uses", "spent_cents"}
        assert isinstance(usage["month"], str) and len(usage["month"]) == 7 and usage["month"][4] == "-"
        assert _is_int(usage["uses"]) and _is_int(usage["spent_cents"])
    budget = constraints.get("monthly_budget_cents")
    assert budget is None or (_is_int(budget) and budget > 0)


def assert_verification(verification: dict) -> None:
    """App.tsx `Verification` + `Check`."""
    assert isinstance(verification, dict)
    assert isinstance(verification["attempt_id"], str)
    assert isinstance(verification["mandate_id"], str)
    assert verification["verdict"] in VERDICTS
    assert isinstance(verification["human_readable"], str)
    checks = verification["checks"]
    assert isinstance(checks, list) and checks
    for check in checks:
        assert isinstance(check["rule"], str)
        assert isinstance(check["pass"], bool)
        assert isinstance(check["detail"], str)


def assert_flight(flight: dict) -> None:
    """App.tsx `Flight`."""
    assert isinstance(flight["id"], str)
    assert isinstance(flight["route"], str)
    assert _is_int(flight["price_cents"])
    assert isinstance(flight["category"], str)
    assert isinstance(flight["merchant_id"], str)
    assert isinstance(flight["merchant"], str)
    assert isinstance(flight["details"], str)
    assert isinstance(flight["url"], str)
    assert flight["source"] == "web"


def assert_audit_events(events: list) -> None:
    """AuditView.tsx / AccountView.tsx `AuditEvent` (newest first)."""
    assert isinstance(events, list)
    for event in events:
        assert isinstance(event["event_id"], str) and event["event_id"]
        assert _is_iso_timestamp(event["timestamp"])
        assert isinstance(event["type"], str)
        assert isinstance(event["mandate_id"], str)
        assert isinstance(event["summary"], str)
        # verdict y attempt_id son opcionales; verdict puede venir null (DISPUTE_RESOLVED).
        assert event.get("verdict") is None or event["verdict"] in VERDICTS
        assert event.get("attempt_id") is None or isinstance(event["attempt_id"], str)
    timestamps = [datetime.fromisoformat(event["timestamp"]) for event in events]
    assert timestamps == sorted(timestamps, reverse=True), "el trail debe venir del más nuevo al más viejo"


def assert_dispute(dispute: dict) -> None:
    """AccountView.tsx `DisputeClaim`."""
    assert isinstance(dispute["dispute_id"], str) and dispute["dispute_id"]
    assert isinstance(dispute["attempt_id"], str)
    assert isinstance(dispute["verdict"], str)
    assert dispute["liable_party"] in LIABLE_PARTIES
    assert isinstance(dispute["refund_issued"], bool)
    assert isinstance(dispute["explanation"], str)


# ── Helpers de escenario (mismos payloads que envía React) ──────────────────


def demo_attempt(attempt_id: str, amount_cents: int, mandate_id: str = SEED_MANDATE_ID) -> dict:
    """Intento como lo presenta el comercio/agente a /verify. Desde el 4.2 React ya no
    llama /verify (antes: demoPurchase() en App.tsx); la demo usa /agent/run con un
    escenario. La forma de la respuesta sigue siendo la que React lee en run.verification."""
    return {
        "attempt_id": attempt_id,
        "mandate_id": mandate_id,
        "presented_by_agent": SEED_AGENT_ID,
        "purchase": {
            "merchant_id": "mch_vuelaya",
            "category": "travel.flights",
            "amount_cents": amount_cents,
            "currency": "USD",
            "description": "Contract test flight",
            "metadata": {"price_cents": amount_cents, "source": "demo"},
        },
    }


def mandate_creator_payload(signer: MandateSigner, mandate_id: str = "mnd_test_user_contract") -> dict:
    """Mismo payload que submitMandate() en MandateCreator.tsx desde el 3.4: el FIRMADO
    con la llave del dispositivo (lib/signedMandate.ts). Lo genera el helper que firma
    como el cliente (tests/conftest.py: MandateSigner). human.email es el email
    verificado por OTP; los montos son el texto que tecleó la persona."""
    return signer.body(mandate_id=mandate_id)


def run_agent(client: TestClient) -> dict:
    """Mismo body que runAgent() en App.tsx."""
    record = client.get(f"/mandates/{SEED_MANDATE_ID}").json()
    response = client.post(
        "/agent/run",
        json={
            "mandate_id": SEED_MANDATE_ID,
            "search_fields": record["mandate"]["search_fields"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def populate_trail(client: TestClient) -> None:
    """Genera los tipos de evento que la UI renderiza: agent_run,
    verification, purchase_completed, DISPUTE_*, revocation."""
    run = run_agent(client)
    assert verify_as_service(client, demo_attempt("att_contract_escalate", 30000)).status_code == 200
    assert (
        client.post(
            "/disputes/file",
            json={
                "attempt_id": run["attempt_id"],
                "mandate_id": SEED_MANDATE_ID,
                "claimant_id": "hum_marta",
                "reason": "I don't recognize this charge.",
            },
        ).status_code
        == 200
    )
    assert client.post(f"/mandates/{SEED_MANDATE_ID}/revoke").status_code == 200


# ── GET /mandates/{id} ───────────────────────────────────────────────────────


def test_get_mandate_returns_mandate_record(client):
    response = client.get(f"/mandates/{SEED_MANDATE_ID}")
    assert response.status_code == 200
    assert_mandate_record(response.json())


# ── POST /mandates (MandateCreator.tsx:404) ─────────────────────────────────


def test_create_mandate_from_mandate_creator_shape(client, key_registrar):
    """Forma ACTUAL (3.4): el wizard FIRMA el mandato con la llave registrada del
    dispositivo y lo envía en el formato del 3.2. 201 y el registro {mandate, live_state}:
    lo firmado, normalizado, más el payment_token que el servidor emite después.

    Cambio deliberado de contrato (R4) respecto del anterior: antes React mandaba el
    payload SIN firma (montos como número, `valid_until` que se ignoraba) y el servidor
    lo sellaba con una llave suya (kind=system_seal). Ahora manda key_id, nonce,
    created_at, signature y expires_at (que se hace cumplir), los montos como texto
    decimal, y el mandato queda kind=human. React sigue ignorando el body: solo mira
    response.ok y navega con el mandate_id que generó él mismo."""
    signer = MandateSigner(client, key_registrar, TEST_USER_EMAIL)
    signer.register()
    payload = mandate_creator_payload(signer)
    response = client.post("/mandates", json=payload)

    assert response.status_code == 201, response.text
    record = response.json()
    assert_mandate_record(record)
    stored = record["mandate"]
    assert get_mandate_signer(payload["mandate_id"])["kind"] == "human"
    # Se guarda LO FIRMADO: mismas claves que envió el wizard + el token del servidor.
    assert set(stored) == set(payload) | {"payment_token"}
    for key in (
        "purpose",  # 8.3: el wizard firma v2 y lo declara
        "mandate_id",
        "human",
        "agent",
        "search_fields",
        "expires_at",
        "created_at",
        "nonce",
        "key_id",
        "signature",
    ):
        assert stored[key] == payload[key], key
    # Los montos firmados (texto) quedan como números para el engine actual.
    assert stored["constraints"]["max_amount_per_purchase_cents"] == 15000
    assert stored["constraints"]["conditions"] == [{"type": "price_below", "value_cents": 15000}]
    assert stored["constraints"]["off_session_consent"] is True
    assert stored["payment_token"]["token_type"] == "SCOPED_VIRTUAL_TOKEN"
    assert stored["payment_token"]["bound_mandate_id"] == payload["mandate_id"]
    assert (
        stored["payment_token"]["bound_message_hash"]
        == get_mandate_signer(payload["mandate_id"])["message_hash"]
    )
    assert record["live_state"] == {
        "status": "active",
        "uses_count": 0,
        "amount_spent_cents": 0,
        "revoked_at": None,
    }

    # El id del cliente es el que usa Mission Control a continuación (GET /mandates/{id}).
    follow_up = client.get(f"/mandates/{payload['mandate_id']}")
    assert follow_up.status_code == 200
    assert_mandate_record(follow_up.json())
    assert payload["purpose"] == "agentbuyer:mandate:v2"
    assert follow_up.json()["month_usage"]["spent_cents"] == 0

    # Un id repetido es un error no-ok con `detail` (React muestra "El sistema respondió 409").
    duplicate = client.post("/mandates", json=payload)
    assert duplicate.status_code == 409
    assert isinstance(duplicate.json()["detail"], str)


# ── POST /mandates/{id}/approve_escalation (App.tsx:336) ────────────────────

# 5.1 (cambio deliberado): el agente ya no intenta una oferta que no cabe en el
# tope (antes esta oferta de 300 USD escalaba). La escalación real por el agente es la
# del comercio fuera del mandato: la oferta cabe en el precio, pero el titular solo
# autorizó a VuelaYa, así que el guardián le pregunta antes de comprar.
OFF_MANDATE_OFFERS = [
    {
        "merchant": "Despegar",
        "price": 120.0,
        "currency": "USD",
        "details": "BUE-COR directo",
        "url": "https://despegar.example/1",
    },
]


@pytest.mark.parametrize(
    "decision, expected_verdict",
    [("approve", "APPROVE"), ("decline", "REJECT")],
    ids=["approve", "decline"],
)
def test_approve_escalation_shape(client, monkeypatch, decision, expected_verdict):
    """Mismo flujo que React: /agent/run escala, y reviewEscalation() envía
    {purchase_attempt_id, decision} esperando la forma `verification`."""
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda prompt: json.dumps(OFF_MANDATE_OFFERS))
    run = run_agent(client)
    assert run["verification"]["verdict"] == "ESCALATE"  # garantiza que hay algo que revisar

    url = f"/mandates/{SEED_MANDATE_ID}/approve_escalation"
    body = {"purchase_attempt_id": run["attempt_id"], "decision": decision}
    response = client.post(url, json=body)

    assert response.status_code == 200, response.text
    verification = response.json()
    assert_verification(verification)
    assert verification["verdict"] == expected_verdict  # garantiza cada rama
    assert verification["attempt_id"] == run["attempt_id"]
    assert verification["mandate_id"] == SEED_MANDATE_ID

    # Los errores llegan como no-ok con `detail` string, que App.tsx traduce y muestra.
    repeated = client.post(url, json=body)
    assert repeated.status_code == 409
    assert isinstance(repeated.json()["detail"], str)

    unknown = client.post(url, json={"purchase_attempt_id": "att_contract_unknown", "decision": decision})
    assert unknown.status_code == 404
    assert isinstance(unknown.json()["detail"], str)


# ── POST /agent/run ──────────────────────────────────────────────────────────


def test_agent_run_with_offers_shape(client, web_offers):
    run = run_agent(client)

    assert isinstance(run["attempt_id"], str)
    assert isinstance(run["flights_seen"], list) and run["flights_seen"]
    for flight in run["flights_seen"]:
        assert_flight(flight)
    assert run["selected_flight"] is not None  # garantiza la rama con selección
    assert_flight(run["selected_flight"])
    assert_verification(run["verification"])
    assert isinstance(run["purchase_completed"], bool)
    assert isinstance(run["human_readable"], str)
    # Hoy "no_offers" solo existe en la rama sin ofertas (React lo trata como opcional).
    assert run.get("no_offers") in (None, False)


def test_agent_run_without_offers_shape(client):
    run = run_agent(client)  # no_network devuelve [] → rama sin ofertas

    assert run["no_offers"] is True
    assert run["attempt_id"] is None
    assert run["flights_seen"] == []
    assert run["selected_flight"] is None
    assert run["purchase_completed"] is False
    assert isinstance(run["human_readable"], str)
    assert "verification" not in run


# ── POST /verify (4.2: identidad service; React lee esta forma vía /agent/run) ─


@pytest.mark.parametrize(
    "attempt, expected_verdict",
    [
        (demo_attempt("att_contract_approve", 10000), "APPROVE"),
        (demo_attempt("att_contract_escalate", 30000), "ESCALATE"),
        (demo_attempt("att_contract_reject", 10000, mandate_id="mnd_contract_missing"), "REJECT"),
    ],
    ids=["approve", "escalate", "reject"],
)
def test_verify_returns_verification_shape(client, attempt, expected_verdict):
    response = verify_as_service(client, attempt)
    assert response.status_code == 200
    verification = response.json()
    assert_verification(verification)
    assert verification["verdict"] == expected_verdict  # garantiza que se ejerce cada rama


# ── POST /mandates/{id}/revoke (P-17: /reset se retiró en el 7.2) ─────────────


def test_revoke_returns_mandate_record(client):
    response = client.post(f"/mandates/{SEED_MANDATE_ID}/revoke")
    assert response.status_code == 200
    assert_mandate_record(response.json())


# ── GET /audit y /audit/{id} ─────────────────────────────────────────────────


def test_audit_trail_shape(client, web_offers):
    populate_trail(client)
    response = client.get("/audit")
    assert response.status_code == 200
    events = response.json()
    assert events  # hay eventos de todos los tipos que genera populate_trail
    assert_audit_events(events)


def test_mandate_audit_trail_shape(client, web_offers):
    populate_trail(client)
    response = client.get(f"/audit/{SEED_MANDATE_ID}")
    assert response.status_code == 200
    events = response.json()
    assert events
    assert_audit_events(events)
    assert all(event["mandate_id"] == SEED_MANDATE_ID for event in events)


# ── 4.1: las llamadas de React van con el token de la sesión ────────────────


@pytest.mark.parametrize(
    "method, path, body",
    [
        ("POST", "/agent/run", {"mandate_id": SEED_MANDATE_ID}),
        ("GET", "/audit", None),
        ("POST", "/disputes/file", {"attempt_id": "att_x", "mandate_id": SEED_MANDATE_ID}),
    ],
)
def test_react_routes_require_the_session_token(client, method, path, body):
    """Cambio deliberado de contrato (4.1): /agent/run, GET /audit y /disputes/file
    eran anónimas; ahora exigen el token que React ya envía en todas sus llamadas
    (lib/api.ts lo adjunta solo). Sin él, 401 → la UI vuelve al login."""
    response = TestClient(app).request(method, path, json=body)
    assert response.status_code == 401


# ── POST /disputes/file ──────────────────────────────────────────────────────


def test_dispute_on_completed_purchase_shape(client, web_offers):
    run = run_agent(client)
    response = client.post(
        "/disputes/file",
        json={
            "attempt_id": run["attempt_id"],
            "mandate_id": SEED_MANDATE_ID,
            "claimant_id": "hum_marta",
            "reason": "I don't recognize this charge.",
        },
    )
    assert response.status_code == 200
    assert_dispute(response.json())


def test_dispute_on_unknown_attempt_shape(client):
    response = client.post(
        "/disputes/file",
        json={
            "attempt_id": "att_contract_unknown",
            "mandate_id": SEED_MANDATE_ID,
            "claimant_id": "hum_marta",
            "reason": "I don't recognize this charge.",
        },
    )
    assert response.status_code == 200
    assert_dispute(response.json())
