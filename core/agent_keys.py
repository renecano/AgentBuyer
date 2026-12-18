"""Llaves del AGENTE, del lado del servidor (P-02, 4.2, 9A).

El agente es un servicio de la plataforma, no una persona: su llave identifica a ese
servicio y es correcto que la guarde el servidor. Las llaves de las PERSONAS no viven
aquí: cada titular firma en su dispositivo y el servidor solo guarda su pubkey
(core/owner_keys).

Firma del intento (4.2): el agente firma con Ed25519 los bytes canónicos (2.0,
mandate/canonical.py) del intento SIN el campo `agent_signature`. /verify la exige
cuando el intento la declara: un intento firmado por una llave que no es la del
agente que dice presentarlo, o alterado después de firmar, se rechaza.

Llave persistente (9A):
    AGENT_SIGNING_KEY   llave PRIVADA Ed25519 del agente de la plataforma
                        (PLATFORM_AGENT_ID = "agt_saturday"), 64 hex (32 bytes).
    - Fuera de desarrollo es OBLIGATORIA: sin ella (o mal formada) la API no arranca
      (validate_agent_key_config, fail-closed). Así la identidad del agente sobrevive a
      reinicios y despliegues, y no hay otro agente que el servidor pueda firmar.
    - En desarrollo (AUTH_DEV_MODE=true) es opcional: sin ella, cada agente recibe una
      llave nueva al primer uso, en memoria (cambia en cada reinicio).
    Generar:  python -m scripts.generate_agent_key   (imprime la privada y la pública)
    Rotar:    cargar la nueva en el entorno y reiniciar; ver docs/DEPLOY.md.
"""

from __future__ import annotations

import re
import threading
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from core.auth_config import auth_dev_mode_enabled
from mandate.canonical import CanonicalizationError, canonicalize
from mandate.sign import generate_keypair, verify_ed25519_bytes

AGENT_SIGNATURE_FIELD = "agent_signature"
PLATFORM_AGENT_ID = "agt_saturday"
AGENT_SIGNING_KEY_ENV = "AGENT_SIGNING_KEY"
_PRIVATE_HEX = re.compile(r"[0-9a-f]{64}")

_registry: dict[str, dict[str, str]] = {}
_lock = threading.Lock()


class AgentKeyConfigError(RuntimeError):
    """La llave del agente falta (fuera de desarrollo) o está mal formada."""


class UnknownAgentError(ValueError):
    """Fuera de desarrollo el servidor solo firma como el agente de la plataforma."""


def _public_hex(private_hex: str) -> str:
    private = ed25519.Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_hex))
    return (
        private.public_key()
        .public_bytes(encoding=serialization.Encoding.Raw, format=serialization.PublicFormat.Raw)
        .hex()
    )


def _configured_private_hex() -> str | None:
    """La privada de AGENT_SIGNING_KEY normalizada, None si no está, o error si es inválida."""
    import os

    raw = os.getenv(AGENT_SIGNING_KEY_ENV, "").strip().lower()
    if not raw:
        return None
    if not _PRIVATE_HEX.fullmatch(raw):
        raise AgentKeyConfigError(
            f"{AGENT_SIGNING_KEY_ENV} must be an Ed25519 private key as 64 hex characters "
            "(generate one with: python -m scripts.generate_agent_key)."
        )
    return raw


def validate_agent_key_config() -> str | None:
    """Al arrancar (api/main.py): fuera de desarrollo, AGENT_SIGNING_KEY es obligatoria.
    Devuelve la pubkey del agente de la plataforma si está configurada."""
    private_hex = _configured_private_hex()
    if private_hex is None:
        if auth_dev_mode_enabled():
            return None
        raise AgentKeyConfigError(
            f"{AGENT_SIGNING_KEY_ENV} is required outside development: the agent's identity must "
            "survive restarts (generate one with: python -m scripts.generate_agent_key)."
        )
    return _public_hex(private_hex)


def _keys_for(agent_id: str, *, create: bool) -> dict[str, str] | None:
    private_hex = _configured_private_hex()
    if agent_id == PLATFORM_AGENT_ID and private_hex is not None:
        return {"priv": private_hex, "pub": _public_hex(private_hex)}
    with _lock:
        if agent_id in _registry:
            return dict(_registry[agent_id])
        if not create:
            return None
        if not auth_dev_mode_enabled():
            raise UnknownAgentError(
                f"This server only signs as its own agent ({PLATFORM_AGENT_ID}) and needs "
                f"{AGENT_SIGNING_KEY_ENV}; it cannot act as {agent_id!r}."
            )
        priv, pub = generate_keypair()  # solo desarrollo: efímera, en memoria
        _registry[agent_id] = {"priv": priv, "pub": pub}
        return dict(_registry[agent_id])


def ensure_agent_can_sign(agent_id: str) -> None:
    """Lanza UnknownAgentError/AgentKeyConfigError si el servidor no puede firmar como
    `agent_id`. El agente lo comprueba ANTES de buscar (no se gasta una búsqueda)."""
    _keys_for(agent_id, create=True)


def get_or_create_agent_keys(agent_id: str) -> dict[str, str]:
    """{"priv", "pub"} del agente. El de la plataforma sale de AGENT_SIGNING_KEY; en
    desarrollo, un agente sin llave configurada recibe una efímera."""
    keys = _keys_for(agent_id, create=True)
    if keys is None:  # create=True devuelve llaves o lanza: no debería ocurrir
        raise UnknownAgentError(f"No signing key for {agent_id!r}.")
    return keys


def agent_public_key(agent_id: Any) -> str | None:
    """Pubkey del agente, o None si el servidor no lo conoce (no se crea aquí)."""
    if not isinstance(agent_id, str):
        return None
    try:
        keys = _keys_for(agent_id, create=False)
    except AgentKeyConfigError:
        return None  # llave mal formada: ninguna firma verifica (fail-closed)
    return keys["pub"] if keys else None


def attempt_signing_bytes(attempt: dict) -> bytes:
    """Bytes que firma el agente: el intento canónico sin `agent_signature`."""
    unsigned = {key: value for key, value in attempt.items() if key != AGENT_SIGNATURE_FIELD}
    return canonicalize(unsigned)


def sign_attempt(agent_id: str, attempt: dict) -> str:
    """Firma Ed25519 (hex) del agente sobre el intento."""
    private = ed25519.Ed25519PrivateKey.from_private_bytes(
        bytes.fromhex(get_or_create_agent_keys(agent_id)["priv"])
    )
    return private.sign(attempt_signing_bytes(attempt)).hex()


def verify_attempt_signature(agent_id: Any, attempt: dict) -> bool:
    """¿La firma declarada del intento es del agente `agent_id` sobre ESTE intento?
    Fail-closed: agente desconocido, firma ausente o intento no canonicalizable → False."""
    public_key = agent_public_key(agent_id)
    signature = attempt.get(AGENT_SIGNATURE_FIELD)
    if public_key is None or not isinstance(signature, str):
        return False
    try:
        message = attempt_signing_bytes(attempt)
    except CanonicalizationError:
        return False
    return verify_ed25519_bytes(public_key, message, signature)


def clear() -> None:
    """Olvida las llaves efímeras de desarrollo (la configurada vive en el entorno)."""
    with _lock:
        _registry.clear()
