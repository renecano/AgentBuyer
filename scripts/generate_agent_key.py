"""Genera la llave del agente de la plataforma (AGENT_SIGNING_KEY, 9A).

    python -m scripts.generate_agent_key

Imprime la llave PRIVADA (va al gestor de secretos del host, nunca al repo) y la
PÚBLICA (para reconocerla en el log de arranque y en el registro de rotaciones).
Una llave distinta por entorno. Rotación: docs/DEPLOY.md.
"""

from __future__ import annotations

from mandate.sign import generate_keypair


def main() -> None:
    private_hex, public_hex = generate_keypair()
    print(f"AGENT_SIGNING_KEY={private_hex}")
    print(f"# public key (not secret): {public_hex}")


if __name__ == "__main__":
    main()
