"""Mensaje firmado del mandato v2 (paso 8.3, P-18) contra shared/mandate_signing_vectors_v2.json.

v2 = v1 + constraints.monthly_budget (opcional) firmado como monthly_budget_cents. El
MISMO archivo lo verifica frontend/src/lib/mandateMessage.test.ts. Aquí además: una
firma v1 nunca verifica como v2 ni al revés, y D-17 sigue en ambas versiones.
"""

import copy
import json
from decimal import Decimal
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric import ed25519

from mandate.mandate_message import (
    MANDATE_PURPOSE,
    MANDATE_PURPOSE_V2,
    MANDATE_PURPOSES,
    MandateMessageError,
    mandate_signing_message,
    mandate_signing_payload,
)
from mandate.sign import verify_ed25519_bytes

SHARED_DIR = Path(__file__).resolve().parent.parent / "shared"


def _load(name, parse_float):
    return json.loads((SHARED_DIR / name).read_text(encoding="utf-8"), parse_float=parse_float)


V2 = _load("mandate_signing_vectors_v2.json", Decimal)
V2_FLOATS = _load("mandate_signing_vectors_v2.json", float)
V1 = _load("mandate_signing_vectors.json", Decimal)
RFC = V2["rfc8032_test1"]
PUBLIC = RFC["public_key_hex"]
PRIVATE = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(RFC["secret_key_hex"]))
PARSERS = [pytest.param(V2, id="decimal"), pytest.param(V2_FLOATS, id="float")]


def _by_name(document, section):
    return {entry["name"]: entry for entry in document[section]}


def test_los_purposes_son_los_de_la_spec():
    assert V2["purpose"] == MANDATE_PURPOSE_V2 == "agentbuyer:mandate:v2"
    assert V2["v1_purpose"] == MANDATE_PURPOSE == V1["purpose"]
    assert MANDATE_PURPOSES == (MANDATE_PURPOSE, MANDATE_PURPOSE_V2)
    assert RFC == V1["rfc8032_test1"]  # la misma llave de prueba que v1


@pytest.mark.parametrize("document", PARSERS)
@pytest.mark.parametrize("name", [vector["name"] for vector in V2["vectors"]])
def test_vector_v2_bytes_y_firma_exactos(document, name):
    vector = _by_name(document, "vectors")[name]
    message = mandate_signing_message(**copy.deepcopy(vector["inputs"]))

    assert message.decode("utf-8") == vector["expected_message"]
    assert message.hex() == vector["expected_message_utf8_hex"]
    signature = PRIVATE.sign(message).hex()
    assert signature == vector["expected_signature_hex"]
    assert verify_ed25519_bytes(PUBLIC, message, signature)
    assert json.loads(message)["purpose"] == MANDATE_PURPOSE_V2


@pytest.mark.parametrize("document", PARSERS)
@pytest.mark.parametrize("name", [entry["name"] for entry in V2["invalid"]])
def test_invalido_v2_falla_en_el_campo_esperado(document, name):
    entry = _by_name(document, "invalid")[name]
    with pytest.raises(MandateMessageError) as caught:
        mandate_signing_message(**copy.deepcopy(entry["inputs"]))
    assert caught.value.field == entry["error_field"]


def test_el_presupuesto_se_firma_en_centavos_enteros():
    constraints = mandate_signing_payload(**copy.deepcopy(V2["vectors"][1]["inputs"]))["constraints"]
    assert constraints["monthly_budget_cents"] == 120050
    assert type(constraints["monthly_budget_cents"]) is int


def test_sin_presupuesto_la_clave_no_aparece_y_solo_cambia_el_purpose():
    """v2 sin presupuesto = v1 con otro purpose, byte a byte: nada más se movió."""
    inputs = copy.deepcopy(_by_name(V2, "vectors")["v2_sin_presupuesto"]["inputs"])
    payload = mandate_signing_payload(**inputs)
    assert "monthly_budget_cents" not in payload["constraints"]
    v1_message = V1["vectors"][0]["expected_message"]
    assert inputs.pop("purpose") == MANDATE_PURPOSE_V2
    assert inputs == V1["vectors"][0]["inputs"]
    assert mandate_signing_message(**inputs, purpose=MANDATE_PURPOSE_V2).decode() == v1_message.replace(
        MANDATE_PURPOSE, MANDATE_PURPOSE_V2
    )


def test_sin_purpose_la_spec_es_v1():
    inputs = copy.deepcopy(V1["vectors"][0]["inputs"])
    assert mandate_signing_message(**inputs).decode() == V1["vectors"][0]["expected_message"]


# ── Una versión nunca verifica como la otra ─────────────────────────────────


def test_una_firma_v1_no_verifica_como_v2_ni_al_reves():
    inputs = copy.deepcopy(V1["vectors"][0]["inputs"])
    v1_message = mandate_signing_message(**inputs, purpose=MANDATE_PURPOSE)
    v2_message = mandate_signing_message(**inputs, purpose=MANDATE_PURPOSE_V2)
    assert v1_message != v2_message
    v1_signature = PRIVATE.sign(v1_message).hex()
    v2_signature = PRIVATE.sign(v2_message).hex()
    assert verify_ed25519_bytes(PUBLIC, v1_message, v1_signature)
    assert verify_ed25519_bytes(PUBLIC, v2_message, v2_signature)
    assert not verify_ed25519_bytes(PUBLIC, v2_message, v1_signature)
    assert not verify_ed25519_bytes(PUBLIC, v1_message, v2_signature)


def test_las_firmas_fijadas_de_v1_y_v2_no_se_cruzan():
    v1_vector = V1["vectors"][0]
    v2_vector = _by_name(V2, "vectors")["v2_sin_presupuesto"]
    v1_bytes = v1_vector["expected_message"].encode()
    v2_bytes = v2_vector["expected_message"].encode()
    assert not verify_ed25519_bytes(PUBLIC, v2_bytes, v1_vector["expected_signature_hex"])
    assert not verify_ed25519_bytes(PUBLIC, v1_bytes, v2_vector["expected_signature_hex"])


@pytest.mark.parametrize("purpose", [None, "", "agentbuyer:mandate:V2", "agentbuyer:mandate:v2 ", 2])
def test_un_purpose_fuera_de_la_lista_se_rechaza(purpose):
    with pytest.raises(MandateMessageError) as caught:
        mandate_signing_message(**copy.deepcopy(V1["vectors"][0]["inputs"]), purpose=purpose)
    assert caught.value.field == "purpose"
