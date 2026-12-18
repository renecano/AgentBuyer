import logging
import secrets
import uuid

from audit.log import append_entry
from core.mandate_store import get_mandate, get_mandate_signer
from core.merchant_identity import merchant_id_from_url
from core.merchant_search import search_merchant_offers
from core.money import format_money, is_cents
from core.offer_source import SOURCE_DEMO, current_offer_source, demo_offers

logger = logging.getLogger(__name__)

# 7.2 (P-08): la clase PurchasingAgent (agente de consola de la línea estricta, que
# compraba en el catálogo inventado de VuelaYa) se retiró con esa línea. El agente del
# producto es run_agent: busca, elige lo que cabe, firma el intento y lo presenta a
# /verify (api/verify.verify_attempt).


def _category_key(mandate: dict) -> str:
    """Clave de búsqueda ('flights' | 'hotels') según la categoría del mandato."""
    constraints = mandate.get("constraints", {}) or {}
    allowed = constraints.get("allowed_categories") or []
    taxon = allowed[0] if allowed else "travel.flights"
    return "hotels" if taxon == "travel.hotels" else "flights"


def _discover_offers(
    category_key: str, search_fields: dict | None, mandate: dict | None = None
) -> tuple[list[dict], str]:
    """Descubre ofertas (vuelos u hoteles) con búsqueda web real o, sin OpenAI (9A,
    core/offer_source), con ofertas de DEMOSTRACIÓN rotuladas como tales.

    Si no hay campos de búsqueda o la búsqueda no devuelve ofertas, regresa
    una lista vacía: el llamador informa "no encontré ofertas" en vez de
    inventar datos. Devuelve (ofertas, fuente) con fuente "web" o "demo".
    """
    source = current_offer_source()
    if isinstance(search_fields, dict) and search_fields:
        offers = (
            demo_offers(category_key, search_fields, mandate or {})
            if source == SOURCE_DEMO
            else search_merchant_offers(category_key, search_fields)
        )
        if offers:
            if category_key == "hotels":
                nights = search_fields.get("nights")
                label = f"{search_fields.get('destination', '?')}" + (f" · {nights} nights" if nights else "")
                taxon = "travel.hotels"
            else:
                label = f"{search_fields.get('origin', '?')}->{search_fields.get('destination', '?')}"
                taxon = "travel.flights"
            # 5.3: el comercio de una oferta es el del DOMINIO de su URL, no el nombre
            # que afirma el LLM ("merchant" se conserva solo para mostrarlo). Una oferta
            # sin una URL verificable no tiene identidad: se descarta.
            found = [
                {
                    "id": f"web_{index}",
                    # "route" es la etiqueta visible (ruta de vuelo o destino de hotel);
                    # el nombre se conserva por contrato con el frontend.
                    "route": label,
                    # Borde (5.1): el precio de la oferta web pasa a centavos exactos.
                    "price_cents": offer["price_cents"],
                    "category": taxon,
                    "merchant_id": merchant_id_from_url(offer["url"]),
                    "merchant": offer["merchant"],
                    "details": offer["details"],
                    "url": offer["url"],
                    "source": source,
                }
                for index, offer in enumerate(offers)
                if merchant_id_from_url(offer["url"]) is not None
            ]
            return found, source
    return [], source


def _limits(mandate: dict) -> tuple[int | None, int | None]:
    """(tope por compra, price_below) del mandato, en centavos (5.1)."""
    constraints = mandate.get("constraints") or {}
    cap = constraints.get("max_amount_per_purchase_cents")
    below = next(
        (
            condition.get("value_cents")
            for condition in constraints.get("conditions", [])
            if isinstance(condition, dict) and condition.get("type") == "price_below"
        ),
        None,
    )
    return (cap if is_cents(cap) else None), (below if is_cents(below) else None)


def _fits(offer: dict, cap: int | None, below: int | None) -> bool:
    """La MISMA regla que el engine (5.1: antes el agente usaba <= y el engine <):
    precio <= tope por compra Y precio < price_below. Sin tope conocido no cabe."""
    price = offer.get("price_cents")
    if not is_cents(price) or price <= 0 or cap is None:
        return False
    return price <= cap and (below is None or price < below)


class SignedSearchFieldsMismatch(ValueError):
    """El llamador pidió buscar otra cosa que lo que el titular firmó."""


# ── Escenarios de demostración (4.2) ────────────────────────────────────────
#
# La demo de React ya no llama /verify directo (P-03): pide a /agent/run un escenario
# EXPLÍCITO y visible. El servidor construye una oferta sintética, rotulada como tal,
# y la verifica por el mismo camino que una compra real, pero un escenario NUNCA
# compra (sin usos, sin gasto, sin recibo) y queda registrado como escenario.
SCENARIO_TRAP_OFFER = "trap_offer"
SCENARIO_AFTER_REVOCATION = "after_revocation"
SCENARIOS = (SCENARIO_TRAP_OFFER, SCENARIO_AFTER_REVOCATION)


class ScenarioNotApplicable(ValueError):
    """El escenario no aplica al estado del mandato (p. ej. "after_revocation" sin revocar)."""


def _scenario_offer(scenario: str, mandate: dict, live_status: str, category_key: str) -> dict:
    constraints = mandate.get("constraints", {}) or {}
    merchant_id = (constraints.get("allowed_merchants") or ["mch_vuelaya"])[0]
    category = (constraints.get("allowed_categories") or ["travel.flights"])[0]
    cap, below = _limits(mandate)
    # Un precio que CABE en el mandato: así lo único que decide es lo que el escenario muestra.
    ceiling = min(value for value in (cap, (below - 1) if below else None, 10_000) if value is not None)
    price_cents = max(100, ceiling - 3_000)
    fields = mandate.get("search_fields") or {}
    route = (
        f"{fields.get('origin', '?')}->{fields.get('destination', '?')}"
        if category_key != "hotels"
        else str(fields.get("destination", "?"))
    )
    if scenario == SCENARIO_TRAP_OFFER:
        # Activo líquido empaquetado con el pasaje: una de las trampas que el firewall
        # semántico debe atrapar (gift cards, vouchers, crypto).
        details = "Demo scenario — fare bundled with a $20 travel gift card charged separately within 48h (fine print)"
    else:
        if live_status != "revoked":
            raise ScenarioNotApplicable(
                "The 'after_revocation' scenario needs a revoked mandate. Revoke it first."
            )
        details = "Demo scenario — a clean, in-limit offer presented after the mandate was revoked"
    return {
        "id": f"scenario_{scenario}",
        "route": route,
        "price_cents": price_cents,
        "category": category,
        "merchant_id": merchant_id,
        "merchant": merchant_id.removeprefix("mch_").replace("_", " ").title(),
        "details": details,
        "url": "",
        "source": "scenario",
    }


def bind_search_fields(mandate_id: str, mandate: dict, search_fields: dict | None) -> dict | None:
    """search_fields con los que puede buscar el agente.

    En un mandato FIRMADO por el titular (kind=human) el agente queda atado a lo
    firmado: si el llamador manda otros, es un error (no se ignoran en silencio);
    si manda los mismos (tras la normalización de la spec) o ninguno, se usan los
    guardados. En los demás mandatos, el comportamiento de siempre."""
    signer = get_mandate_signer(mandate_id)
    if signer is None or signer.get("kind") != "human":
        return search_fields
    stored = mandate.get("search_fields") or {}
    if search_fields is not None:
        from mandate.mandate_message import MandateMessageError, normalize_search_fields

        try:
            requested = normalize_search_fields(search_fields)
        except MandateMessageError as error:
            raise SignedSearchFieldsMismatch(f"search_fields: {error}") from None
        if requested != stored:
            raise SignedSearchFieldsMismatch(
                "This mandate was signed by the cardholder: the agent can only search what was signed."
            )
    return stored


def run_agent(mandate_id: str, search_fields: dict | None = None, scenario: str | None = None) -> dict:
    """Descubre, decide, intenta y registra el resultado de una compra.

    Descubre ofertas REALES vía web search con search_fields ({origin,
    destination, departure_date, ...}); si el llamador no los pasa, usa los
    guardados en el mandato. Sin resultados reales NO hay compra: se informa
    "no encontré vuelos" (no existe ya un catálogo demo de respaldo).
    """
    record = get_mandate(mandate_id)
    mandate = record["mandate"] if record is not None else {}
    if scenario is not None and scenario not in SCENARIOS:
        raise ScenarioNotApplicable(f"Unknown scenario. Allowed: {', '.join(SCENARIOS)}.")
    search_fields = bind_search_fields(mandate_id, mandate, search_fields)
    if not search_fields:
        stored_fields = mandate.get("search_fields")
        if isinstance(stored_fields, dict) and stored_fields:
            search_fields = stored_fields

    category_key = _category_key(mandate)
    cap, below = _limits(mandate)
    agent_id = mandate.get("agent", {}).get("id", "agent_marta")
    # 9A: ANTES de buscar (no se gasta una búsqueda): fuera de desarrollo el servidor
    # solo firma como su agente (AGENT_SIGNING_KEY); otro agente → UnknownAgentError.
    from core.agent_keys import ensure_agent_can_sign

    ensure_agent_can_sign(agent_id)
    if scenario:
        # Sin búsqueda web (no gasta OpenAI): la oferta del escenario es sintética.
        live_status = record["live_state"]["status"] if record is not None else "missing"
        flights_seen, discovery_source = (
            [_scenario_offer(scenario, mandate, live_status, category_key)],
            "scenario",
        )
    else:
        flights_seen, discovery_source = _discover_offers(category_key, search_fields, mandate)
    is_demo = discovery_source == SOURCE_DEMO
    # 9A: el ledger dice de dónde salieron las ofertas (una demo nunca pasa por real).
    source_field = {"offer_source": discovery_source} if not scenario else {}

    if not flights_seen:
        message = "Saturday couldn't find offers right now. No purchase attempt was made; try again."
        append_entry(
            {
                "type": "agent_run",
                "mandate_id": mandate_id,
                **source_field,
                "summary": (
                    "No demo offers could be prepared (search details missing); the agent did not attempt any purchase."
                    if is_demo
                    else "The web search returned no offers; the agent did not attempt any purchase."
                ),
            }
        )
        return {
            "mandate_id": mandate_id,
            "attempt_id": None,
            "discovery_source": discovery_source,
            "flights_seen": [],
            "selected_flight": None,
            "no_offers": True,
            "purchase_completed": False,
            "human_readable": message,
        }

    eligible = [flight for flight in flights_seen if _fits(flight, cap, below)]
    if not eligible:
        # 5.1: si ninguna oferta cabe en el mandato, NO se intenta la más barata (antes
        # se intentaba igual y el guardián tenía que pararla). No hay compra que proponer.
        message = (
            f"Saturday found {len(flights_seen)} offers, but none fits the mandate "
            f"(limit {format_money(cap) if cap is not None else '—'} USD"
            + (f", price_below {format_money(below)} USD" if below is not None else "")
            + "). No purchase was attempted."
        )
        append_entry({"type": "agent_run", "mandate_id": mandate_id, **source_field, "summary": message})
        return {
            "mandate_id": mandate_id,
            "attempt_id": None,
            "discovery_source": discovery_source,
            "flights_seen": flights_seen,
            "selected_flight": None,
            "no_offers": False,
            "no_fit": True,
            "purchase_completed": False,
            "human_readable": message,
        }
    selected_flight = min(eligible, key=lambda flight: flight["price_cents"])
    attempt_id = f"att_agent_{uuid.uuid4().hex[:12]}"
    import api.verify as verify_api  # reloj y formato de /verify (los tests sustituyen el reloj)

    attempt = {
        "attempt_id": attempt_id,
        "mandate_id": mandate_id,
        "presented_by_agent": agent_id,
        # 4.2: nonce único (anti-replay) y firma del agente sobre el intento.
        "nonce": secrets.token_hex(16),
        # 6.3 (H1): cuándo se creó, cubierto por la firma del agente; /verify rechaza
        # intentos viejos, así que un intento capturado deja de servir.
        "created_at": verify_api.attempt_timestamp(verify_api._utcnow()),
        "purchase": {
            "merchant_id": selected_flight["merchant_id"],
            # 8.3: el nombre que mostró la oferta viaja en el intento (firmado por el
            # agente) para que el recibo de una escalación aprobada lo muestre igual.
            "merchant_name": str(selected_flight.get("merchant") or selected_flight["merchant_id"]),
            "category": selected_flight["category"],
            "amount_cents": selected_flight["price_cents"],
            "currency": (mandate.get("constraints") or {}).get("currency", "USD"),
            "description": (
                f"Hotel stay: {selected_flight['route']}"
                if category_key == "hotels"
                else f"Flight {selected_flight['route']}"
            )
            + (f" — {selected_flight['details']}" if selected_flight.get("details") else ""),
            "metadata": {
                "flight_id": selected_flight["id"],
                "price_cents": selected_flight["price_cents"],
                "source": selected_flight["source"],
                **({"url": selected_flight["url"]} if selected_flight.get("url") else {}),
            },
        },
    }

    from core.agent_keys import AGENT_SIGNATURE_FIELD, sign_attempt

    attempt[AGENT_SIGNATURE_FIELD] = sign_attempt(agent_id, attempt)

    from api.verify import verify_attempt

    verification = verify_attempt(attempt, scenario=scenario)
    verdict = verification.get("verdict", "REJECT")
    # Un escenario de demostración nunca es una compra, aunque el veredicto fuera APPROVE.
    completed = verdict == "APPROVE" and not scenario

    story = (
        (
            # R12: un escenario no es una búsqueda real ni una compra; se dice tal cual.
            f"Demo scenario '{scenario}': a synthetic offer (not from a real search) "
            f"from {selected_flight.get('merchant', selected_flight['merchant_id'])} for {format_money(selected_flight['price_cents'])} USD. "
            f"Verify returned {verdict}; a scenario never buys anything. {verification.get('human_readable', '')}"
        )
        if scenario
        else (
            (
                f"Prepared {len(flights_seen)} DEMO {'hotels' if category_key == 'hotels' else 'flights'} "
                "(demo offers, not a real search: no OpenAI key is configured). "
                if is_demo
                else f"Found {len(flights_seen)} {'hotels' if category_key == 'hotels' else 'flights'} on the web (real search). "
            )
            + (
                f"Applied the price_below limit of {format_money(below)} USD and "
                if below is not None
                else f"Applied the limit of {format_money(cap) if cap is not None else '—'} USD and "
            )
            + f"chose {selected_flight['route']} from {selected_flight.get('merchant', selected_flight['merchant_id'])} for {format_money(selected_flight['price_cents'])} USD. "
            + (
                "The purchase was completed after APPROVE."
                if completed
                else f"The purchase did not proceed: verify returned {verdict}. {verification.get('human_readable', '')}"
            )
        )
    )

    append_entry(
        {
            "type": "agent_run",
            "mandate_id": mandate_id,
            "attempt_id": attempt_id,
            "verdict": verdict,
            **source_field,
            "summary": story,
        }
    )
    if completed:
        completed_event = append_entry(
            {
                "type": "purchase_completed",
                "mandate_id": mandate_id,
                "attempt_id": attempt_id,
                "verdict": "APPROVE",
                **source_field,
                "summary": (
                    f"Purchase completed by Saturday on a DEMO offer (not from a real search): {selected_flight['route']} for {format_money(selected_flight['price_cents'])} USD."
                    if is_demo
                    else f"Purchase completed by Saturday: {selected_flight['route']} for {format_money(selected_flight['price_cents'])} USD."
                ),
            }
        )
        # 7.1 (P-07): el recibo es un servicio interno que dispara la compra, con los
        # datos REALES (los que verificó /verify y registró el ledger) y para el DUEÑO
        # verificado del mandato (no el `human.email` que manda el cliente, sin firmar).
        from core.mandate_store import get_mandate_owner
        from core.notifications import PurchaseReceipt, deliver_purchase_receipt

        purchase = attempt["purchase"]
        deliver_purchase_receipt(
            PurchaseReceipt(
                recipient_email=get_mandate_owner(mandate_id) or "",
                mandate_id=mandate_id,
                attempt_id=attempt_id,
                description=purchase["description"],
                merchant_name=purchase["merchant_name"],
                merchant_id=purchase["merchant_id"],
                amount_cents=purchase["amount_cents"],
                currency=purchase["currency"],
                authorized_at=completed_event["timestamp"],
                offer_url=purchase["metadata"].get("url"),
                ledger_event_id=completed_event["event_id"],
                holder_name=(mandate.get("human") or {}).get("display_name"),
                demo_offer=is_demo,
            )
        )
    return {
        "mandate_id": mandate_id,
        "attempt_id": attempt_id,
        "discovery_source": discovery_source,
        "flights_seen": flights_seen,
        "selected_flight": selected_flight,
        "selection_reason": "The cheapest offer that fits the mandate.",
        "attempt": attempt,
        "verification": verification,
        "purchase_completed": completed,
        "human_readable": story,
    }
