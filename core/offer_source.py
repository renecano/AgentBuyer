"""De dónde salen las ofertas del agente (9A): búsqueda web real o demostración ROTULADA.

    OFFER_SOURCE = auto (default) | web | demo
    - web:  búsqueda real (core/merchant_search, OpenAI). Exige OPENAI_API_KEY: sin
            ella la API no arranca (fail-closed; un despliegue que promete búsqueda real
            no puede degradarse en silencio a ofertas inventadas).
    - demo: ofertas de DEMOSTRACIÓN generadas aquí, sin red y sin gasto.
    - auto: web si hay OPENAI_API_KEY; si no, demo.

Honestidad (R12): una oferta de demostración nunca se presenta como búsqueda real.
Lleva `source: "demo"`, un comercio en un dominio reservado (*.example, RFC 2606) y el
texto "Demo offer — not from a real search"; la corrida, el ledger y el recibo lo dicen
explícitamente. Por lo demás recorre el MISMO camino que una oferta real (elección,
firma del agente, /verify, presupuesto, ledger): así la demo completa funciona sin
llave y lo que se demuestra es el producto, no un atajo.
"""

from __future__ import annotations

import os

from core.llm import llm_configured
from core.merchant_search import _validate_fields

OFFER_SOURCE_ENV = "OFFER_SOURCE"
SOURCE_WEB = "web"
SOURCE_DEMO = "demo"
_MODES = ("auto", SOURCE_WEB, SOURCE_DEMO)
DEMO_OFFER_LABEL = "Demo offer — not from a real search"
_DEMO_VARIANTS = ("morning departure", "afternoon departure", "flexible fare")
_DEMO_HOTEL_VARIANTS = ("standard room", "room with breakfast", "flexible rate")
# Precio de cada oferta como fracción del límite del mandato: dos caben y una no, para
# que la demo muestre también una oferta que el agente descarta por precio.
_DEMO_PRICE_FACTORS = (0.78, 0.9, 1.15)
_DEFAULT_DEMO_MERCHANTS = ("mch_vuelaya",)


class OfferSourceConfigError(RuntimeError):
    """OFFER_SOURCE inválido, o "web" sin OPENAI_API_KEY."""


def _mode() -> str:
    raw = os.getenv(OFFER_SOURCE_ENV, "auto").strip().lower() or "auto"
    if raw not in _MODES:
        raise OfferSourceConfigError(f"{OFFER_SOURCE_ENV} must be one of: {', '.join(_MODES)} (got {raw!r}).")
    return raw


def current_offer_source() -> str:
    """ "web" o "demo": la fuente efectiva de las ofertas en este momento."""
    mode = _mode()
    if mode == "auto":
        return SOURCE_WEB if llm_configured() else SOURCE_DEMO
    return mode


def validate_offer_source_config() -> str:
    """Al arrancar (api/main.py). Devuelve la fuente efectiva o lanza OfferSourceConfigError."""
    mode = _mode()
    if mode == SOURCE_WEB and not llm_configured():
        raise OfferSourceConfigError(
            f"{OFFER_SOURCE_ENV}=web needs OPENAI_API_KEY (real search). Set the key, or use "
            f"{OFFER_SOURCE_ENV}=demo for clearly labeled demo offers."
        )
    return current_offer_source()


def _merchant_name(merchant_id: str) -> str:
    return merchant_id.removeprefix("mch_").replace("_", " ").title()


def _demo_domain(merchant_id: str) -> str:
    # Dominio reservado (RFC 2606): no existe, y su identidad (core/merchant_identity)
    # vuelve a dar el mismo merchant_id: "mch_vuelaya" → "vuelaya.example".
    return merchant_id.removeprefix("mch_").replace("_", "-") + ".example"


def demo_offers(category: str, fields: dict, mandate: dict) -> list[dict]:
    """Tres ofertas de demostración para `category` ("flights" | "hotels"), con el
    formato de core/merchant_search ({merchant, price_cents, currency, details, url}).

    Deterministas (mismos datos → mismas ofertas), de los comercios que el mandato
    permite y con precios relativos a su límite: dos caben y una no. Sin campos de
    búsqueda suficientes no hay ofertas (igual que la búsqueda real)."""
    if not isinstance(fields, dict) or _validate_fields(category, fields) is not None:
        return []
    constraints = mandate.get("constraints") or {}
    merchants = [
        m for m in (constraints.get("allowed_merchants") or []) if isinstance(m, str) and m.startswith("mch_")
    ]
    merchants = merchants or list(_DEFAULT_DEMO_MERCHANTS)
    cap = constraints.get("max_amount_per_purchase_cents")
    below = next(
        (
            condition.get("value_cents")
            for condition in constraints.get("conditions") or []
            if isinstance(condition, dict) and condition.get("type") == "price_below"
        ),
        None,
    )
    limits = [
        value for value in (cap, (below - 1) if isinstance(below, int) else None) if isinstance(value, int)
    ]
    limit = min(limits) if limits else 10_000
    currency = constraints.get("currency") or "USD"
    variants = _DEMO_HOTEL_VARIANTS if category == "hotels" else _DEMO_VARIANTS
    offers = []
    for index, factor in enumerate(_DEMO_PRICE_FACTORS):
        merchant_id = merchants[index % len(merchants)]
        # Dólares enteros: una tarifa de demostración no finge centavos de una real.
        price_cents = max(100, int(limit * factor) // 100 * 100)
        offers.append(
            {
                "merchant": _merchant_name(merchant_id),
                "price_cents": price_cents,
                "currency": currency,
                "details": f"{DEMO_OFFER_LABEL} · {variants[index]}",
                "url": f"https://{_demo_domain(merchant_id)}/demo/{category}/{index + 1}",
            }
        )
    return offers
