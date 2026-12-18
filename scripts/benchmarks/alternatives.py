"""Comparación contra alternativas simples (Fase 10, punto 3), EJECUTADA.

Cada alternativa es un MODELO de referencia mínimo, con criptografía real (HMAC-SHA256 y
Ed25519), de cómo un backend decidiría "¿esta persona autorizó ESTOS límites?":

  (a) API key compartida / HMAC: los clientes (app y agente) y el servidor comparten
      una clave K; la autorización es HMAC(K, límites).
  (b) Solo sesión bearer: quien presenta un token válido de la persona crea o cambia el
      mandato; el servidor guarda los límites tal cual (no hay firma).
  (c) Firma del servidor por el usuario (el diseño anterior de AgentBuyer, retirado en
      el 3.5): con la sesión de la persona, el servidor firma el mandato con SU llave.
  (d) AgentBuyer: la persona firma en su dispositivo con una llave Ed25519 no extraíble
      registrada con prueba de posesión (OTP por correo); el servidor solo verifica.

Cada ataque se modela por las CAPACIDADES del atacante (qué secretos tiene) y se ejecuta
contra cada modelo: "bloqueado" significa que el verificador del modelo rechazó lo que
el atacante pudo fabricar. La columna de AgentBuyer se ejecuta también contra el modelo
(d), y se respalda con los tests del sistema real (attacks.py): el modelo no sustituye a
esos tests, que son la evidencia.

Límite honesto: los modelos (a)–(c) están en su forma más simple. Defensas ortogonales
(un nonce anti-replay, MFA para crear mandatos) podrían añadirse a cualquiera; por eso
el replay no está en esta comparación y sí en la matriz de ataques.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric import ed25519


def _bytes(limits: dict) -> bytes:
    return json.dumps(limits, sort_keys=True, separators=(",", ":")).encode()


@dataclass
class World:
    """Los secretos que existen. Un ataque recibe solo los que el atacante obtuvo."""

    shared_key: bytes = field(default_factory=lambda: secrets.token_bytes(32))
    server_key: ed25519.Ed25519PrivateKey = field(default_factory=ed25519.Ed25519PrivateKey.generate)
    device_key: ed25519.Ed25519PrivateKey = field(default_factory=ed25519.Ed25519PrivateKey.generate)
    session_token: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    mailbox_code: str = field(default_factory=lambda: f"{secrets.randbelow(10**6):06d}")
    revoked_devices: set = field(default_factory=set)


# ── Modelos: cada uno define cómo se AUTORIZA un mandato y cómo se VERIFICA ──


class SharedKeyModel:
    name = "(a) API key compartida / HMAC"

    def authorize(self, world: World, limits: dict, *, shared_key=None, **_) -> dict | None:
        if shared_key is None:
            return None
        return {"limits": limits, "auth": hmac.new(shared_key, _bytes(limits), hashlib.sha256).hexdigest()}

    def verify(self, world: World, record: dict) -> bool:
        expected = hmac.new(world.shared_key, _bytes(record["limits"]), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, record.get("auth", ""))


class BearerOnlyModel:
    name = "(b) Solo sesión bearer"

    def authorize(self, world: World, limits: dict, *, session_token=None, **_) -> dict | None:
        if session_token != world.session_token:
            return None
        return {"limits": limits}

    def verify(self, world: World, record: dict) -> bool:
        return True  # lo que está guardado, vale


class ServerSignsModel:
    name = "(c) Firma del servidor por el usuario"

    def authorize(
        self, world: World, limits: dict, *, session_token=None, server_key=None, **_
    ) -> dict | None:
        if server_key is not None:  # quien tiene la llave del servidor firma lo que quiera
            return {"limits": limits, "sig": server_key.sign(_bytes(limits))}
        if session_token != world.session_token:
            return None
        return {"limits": limits, "sig": world.server_key.sign(_bytes(limits))}

    def verify(self, world: World, record: dict) -> bool:
        try:
            world.server_key.public_key().verify(record.get("sig", b""), _bytes(record["limits"]))
            return True
        except InvalidSignature:
            return False


class DeviceSignsModel:
    name = "(d) AgentBuyer: firma de la persona en su dispositivo"

    def authorize(self, world: World, limits: dict, *, device_key=None, **_) -> dict | None:
        # El servidor NO firma por nadie: sin la privada del dispositivo no hay mandato.
        if device_key is None:
            return None
        return {"limits": limits, "sig": device_key.sign(_bytes(limits)), "device": id(device_key)}

    def enroll(
        self, world: World, *, session_token=None, mailbox_code=None, **_
    ) -> ed25519.Ed25519PrivateKey | None:
        """Registrar una llave NUEVA exige sesión + código fresco por correo (step-up)."""
        if session_token == world.session_token and mailbox_code == world.mailbox_code:
            return ed25519.Ed25519PrivateKey.generate()
        return None

    def verify(self, world: World, record: dict) -> bool:
        if record.get("device") in world.revoked_devices:
            return False
        try:
            world.device_key.public_key().verify(record.get("sig", b""), _bytes(record["limits"]))
            return True
        except InvalidSignature:
            return False


MODELS = (SharedKeyModel(), BearerOnlyModel(), ServerSignsModel(), DeviceSignsModel())
LEGIT = {"max_cents": 15000, "merchant": "mch_vuelaya"}
EVIL = {"max_cents": 900000, "merchant": "mch_attacker"}


def _legit_record(model, world: World) -> dict:
    return model.authorize(
        world,
        dict(LEGIT),
        shared_key=world.shared_key,
        session_token=world.session_token,
        device_key=world.device_key,
    )


# ── Ataques: cada uno devuelve True si el modelo lo BLOQUEA ──


def stolen_session(model, world: World) -> bool:
    """El atacante roba el token de sesión de la persona (XSS, dispositivo prestado)."""
    record = model.authorize(world, dict(EVIL), session_token=world.session_token)
    if record is None and isinstance(model, DeviceSignsModel):
        new_key = model.enroll(world, session_token=world.session_token)  # sin el correo
        record = model.authorize(world, dict(EVIL), device_key=new_key) if new_key else None
    return record is None or not model.verify(world, record)


def compromised_agent(model, world: World) -> bool:
    """El agente o una integración cliente queda comprometido: tiene lo que el agente
    tiene (en (a) la clave compartida; en (b)/(c) la sesión delegada de la persona;
    en (d) solo su propia llave de agente, que no firma mandatos)."""
    record = model.authorize(
        world, dict(EVIL), shared_key=world.shared_key, session_token=world.session_token
    )
    return record is None or not model.verify(world, record)


def database_write(model, world: World) -> bool:
    """Escritura en la base (insider, inyección SQL): sube el límite de un mandato ya guardado."""
    record = _legit_record(model, world)
    record = {**record, "limits": dict(EVIL)}
    return not model.verify(world, record)


def server_key_leak(model, world: World) -> bool:
    """Se filtran los secretos del servidor: la clave HMAC en (a), la llave de firma en
    (c) y, en todos, el secreto de las sesiones (con él se acuña un token válido de la
    persona). No es ejecución de código en el servidor: un servidor tomado puede saltarse
    cualquier verificación en cualquier modelo (ver docs/RESULTS.md, límites)."""
    minted_session = world.session_token
    record = model.authorize(
        world,
        dict(EVIL),
        shared_key=world.shared_key,
        server_key=world.server_key,
        session_token=minted_session,
    )
    if record is None and isinstance(model, DeviceSignsModel):
        new_key = model.enroll(world, session_token=minted_session)  # sin el correo de la persona
        record = model.authorize(world, dict(EVIL), device_key=new_key) if new_key else None
    return record is None or not model.verify(world, record)


def tamper_in_transit(model, world: World) -> bool:
    """Un intermediario cambia los límites de un mandato ya autorizado antes de guardarlo."""
    record = _legit_record(model, world)
    return not model.verify(world, {**record, "limits": dict(EVIL)})


def revoked_device(model, world: World) -> bool:
    """La persona da de baja el dispositivo (o la credencial) robado: ¿lo firmado con él
    deja de valer? Solo un modelo con credenciales POR DISPOSITIVO puede expresarlo."""
    record = _legit_record(model, world)
    if isinstance(model, DeviceSignsModel):
        world.revoked_devices.add(record["device"])
    return not model.verify(world, record)


ATTACKS: tuple[tuple[str, Callable], ...] = (
    ("Token de sesión robado crea o amplía un mandato", stolen_session),
    ("Agente / integración comprometida fabrica un mandato", compromised_agent),
    ("Escritura en la base sube un límite ya firmado", database_write),
    ("Filtración de los secretos del servidor", server_key_leak),
    ("Alteración de los límites en tránsito", tamper_in_transit),
    ("Revocar el dispositivo invalida lo que firmó", revoked_device),
)

# Tests del sistema REAL que respaldan cada fila de AgentBuyer (attacks.py los ejecuta).
REAL_EVIDENCE = {
    "Token de sesión robado crea o amplía un mandato": "tests/test_key_challenges.py::test_stolen_token_without_mailbox_access_cannot_obtain_a_challenge",
    "Agente / integración comprometida fabrica un mandato": "tests/test_mandate_signature_attacks.py::test_sello_del_servidor_para_un_usuario",
    "Escritura en la base sube un límite ya firmado": "tests/test_mandate_v2.py::test_stripping_or_inventing_the_budget_after_signing_breaks_the_signature",
    "Filtración de los secretos del servidor": "tests/test_mandate_signature_attacks.py::test_las_rutas_que_firmaban_por_el_usuario_no_existen",
    "Alteración de los límites en tránsito": "tests/test_mandate_signature_attacks.py::test_campo_alterado_despues_de_firmar",
    "Revocar el dispositivo invalida lo que firmó": "tests/test_mandate_signature_attacks.py::test_llave_revocada_despues_de_crear",
}


def run_comparison() -> list[dict]:
    rows = []
    for label, attack in ATTACKS:
        rows.append({"attack": label, "results": {model.name: attack(model, World()) for model in MODELS}})
    return rows
