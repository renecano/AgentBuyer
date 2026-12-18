"""Integración del descubrimiento real: /merchant/search y /agent/run con
search_fields. La red SIEMPRE va mockeada (se parcha _call_web_search)."""

import json

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core import mandate_store, merchant_search

WEB_OFFERS = [
    {
        "merchant": "Despegar",
        "price": 55.95,
        "currency": "USD",
        "details": "Aeromexico NLU-CUN directo",
        "url": "https://despegar.example/1",
    },
    {
        "merchant": "Kayak",
        "price": 54.71,
        "currency": "USD",
        "details": "Aeromexico MEX-CUN 22:00",
        "url": "https://kayak.example/2",
    },
]

SEARCH_FIELDS = {"origin": "MEX", "destination": "CUN", "departure_date": "2026-09-15"}


@pytest.fixture()
def client(auth_headers):
    # El cliente va autenticado como un usuario real: crear mandatos exige token
    # (POST /mandates), igual que hace React hoy. La auth no se desactiva.
    with TestClient(app, headers=auth_headers) as test_client:
        mandate_store.mandate_store.clear()
        yield test_client
    mandate_store.mandate_store.clear()


def web_mandate(allowed_merchants: list[str]) -> dict:
    return {
        "mandate_id": "mnd_web_001",
        "human": {"id": "hum_test", "name": "Test"},
        "agent": {"id": "agt_saturday"},  # 9A: el agente que este servidor opera
        "constraints": {
            "max_amount_per_purchase": 150.00,
            "allowed_categories": ["travel.flights"],
            "allowed_merchants": allowed_merchants,
            "max_uses": 3,
            "conditions": [{"type": "price_below", "value": 150.00}],
        },
        # 3.5: lo firma el titular (signed_poster, como el navegador).
    }


def test_merchant_search_endpoint_returns_offers(client, monkeypatch, auth_headers):
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda p: json.dumps(WEB_OFFERS))
    response = client.post(
        "/merchant/search", json={"category": "flights", "fields": SEARCH_FIELDS}, headers=auth_headers
    )
    assert response.status_code == 200
    offers = response.json()
    assert len(offers) == 2 and offers[0]["merchant"] == "Despegar"


def test_merchant_search_endpoint_validates_body(client, auth_headers):
    assert (
        client.post(
            "/merchant/search", json={"category": "yates", "fields": {}}, headers=auth_headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/merchant/search", json={"category": "flights", "fields": "x"}, headers=auth_headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/merchant/search",
            json={"category": "flights", "fields": SEARCH_FIELDS, "max_results": 99},
            headers=auth_headers,
        ).status_code
        == 422
    )


def test_agent_run_uses_web_offers_when_search_fields_present(client, signed_poster, monkeypatch):
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda p: json.dumps(WEB_OFFERS))
    # 3.5: el mandato firmado lleva sus search_fields; el request puede repetirlos
    # (iguales) pero no cambiarlos (test_signed_mandates: 422 si difieren).
    signed_poster.create({**web_mandate(["mch_despegar", "mch_kayak"]), "search_fields": SEARCH_FIELDS})

    result = client.post(
        "/agent/run", json={"mandate_id": "mnd_web_001", "search_fields": SEARCH_FIELDS}
    ).json()

    assert result["discovery_source"] == "web"
    assert result["purchase_completed"] is True
    # Eligió la más barata de las ofertas web reales, no del catálogo mock.
    assert result["selected_flight"]["merchant_id"] == "mch_kayak"
    assert result["selected_flight"]["price_cents"] == 5471
    assert result["attempt"]["purchase"]["metadata"]["source"] == "web"


def test_agent_run_reports_no_offers_when_search_fails(client, signed_poster, monkeypatch):
    """Sin catálogo demo de respaldo: si la búsqueda falla, NO se inventa nada."""

    def broken(prompt):
        raise RuntimeError("sin red")

    monkeypatch.setattr(merchant_search, "_call_web_search", broken)
    signed_poster.create({**web_mandate(["mch_vuelaya"]), "search_fields": SEARCH_FIELDS})

    result = client.post(
        "/agent/run", json={"mandate_id": "mnd_web_001", "search_fields": SEARCH_FIELDS}
    ).json()

    assert result["no_offers"] is True
    assert result["selected_flight"] is None
    assert result["flights_seen"] == []
    assert result["purchase_completed"] is False


def test_agent_run_without_search_fields_reports_no_offers(client, signed_poster):
    """Sin campos de búsqueda (ni en el request ni en el mandato) no hay red
    que consultar → no hay vuelos ni intento, nunca datos falsos."""
    signed_poster.create(web_mandate(["mch_vuelaya"]))
    result = client.post("/agent/run", json={"mandate_id": "mnd_web_001"}).json()
    assert result["no_offers"] is True
    assert result["selected_flight"] is None
    assert result["purchase_completed"] is False


HOTEL_OFFERS = [
    {
        "merchant": "Expedia",
        "price": 89.0,
        "currency": "USD",
        "details": "Hotel Azur Real — Centro, desayuno incluido",
        "url": "https://expedia.example/h1",
    },
    {
        "merchant": "Despegar",
        "price": 74.5,
        "currency": "USD",
        "details": "Amérian Córdoba Park Hotel",
        "url": "https://despegar.example/h2",
    },
]

HOTEL_FIELDS = {
    "destination": "Cordoba, Argentina",
    "check_in": "2026-09-15",
    "check_out": "2026-09-18",
    "nights": 3,
}


def hotel_mandate() -> dict:
    mandate = web_mandate(["mch_vuelaya", "mch_despegar", "mch_kayak", "mch_expedia"])
    mandate["constraints"]["allowed_categories"] = ["travel.hotels"]
    mandate["search_fields"] = HOTEL_FIELDS
    return mandate


def test_agent_run_buys_hotels_with_stored_fields(client, signed_poster, monkeypatch):
    """Mandato de hoteles: descubre con la categoría correcta y compra la más barata."""
    prompts = []

    def fake_search(prompt):
        prompts.append(prompt)
        return json.dumps(HOTEL_OFFERS)

    monkeypatch.setattr(merchant_search, "_call_web_search", fake_search)
    signed_poster.create(hotel_mandate())

    result = client.post("/agent/run", json={"mandate_id": "mnd_web_001"}).json()

    assert "hotels in Cordoba" in prompts[0]
    assert result["purchase_completed"] is True
    assert result["selected_flight"]["merchant_id"] == "mch_despegar"
    assert result["selected_flight"]["price_cents"] == 7450
    assert result["selected_flight"]["category"] == "travel.hotels"
    assert result["attempt"]["purchase"]["category"] == "travel.hotels"
    assert "3 nights" in result["selected_flight"]["route"]


def test_agent_run_uses_mandate_stored_search_fields(client, signed_poster, monkeypatch):
    """Si el request no trae search_fields, se usan los guardados en el mandato."""
    monkeypatch.setattr(merchant_search, "_call_web_search", lambda p: json.dumps(WEB_OFFERS))
    mandate = web_mandate(["mch_despegar", "mch_kayak"])
    mandate["search_fields"] = SEARCH_FIELDS
    signed_poster.create(mandate)

    result = client.post("/agent/run", json={"mandate_id": "mnd_web_001"}).json()

    assert result["discovery_source"] == "web"
    assert result["selected_flight"]["merchant_id"] == "mch_kayak"
    assert result["purchase_completed"] is True
