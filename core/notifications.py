"""Correo saliente: códigos OTP y recibos de compras autorizadas (7.1).

Cambios del 7.1 (P-06, P-07):
- Sin IMAP: el inbox (GET /inbox/messages) se retiró, y con él la lectura del Gmail.
- El recibo ya no lo dispara un endpoint ni un webhook: es un servicio interno que
  llama la compra (core/agent_loop.py). Antes se armaba con f-strings SIN escapar (la
  descripción de la oferta, que viene del LLM, entraba cruda al HTML) e inventaba casi
  todo: un PNR que nadie emitió, un vuelo "a 3 días a las 14:00", mch_vuelaya y
  FLT-COR-130 fijos, "TOTAL PAID", "Fiscal receipt". Ahora es una plantilla en archivo
  (templates/emails, Jinja2 con autoescape) con los datos reales de la compra.
- El destinatario es el DUEÑO VERIFICADO del mandato (el email del token con el que se
  creó), no el campo `human.email` que manda el cliente: ese campo no está firmado y
  permitía dirigir los recibos a cualquier dirección.
- Todo envío SMTP tiene timeout (SMTP_TIMEOUT_SECONDS): un servidor colgado no
  bloquea la compra ni el login.

Configuración (variables de entorno, ver .env.example):
    SMTP_USER / SMTP_PASS     credenciales (sin ellas no se envía nada)
    SMTP_HOST / SMTP_PORT     servidor SMTP con TLS implícito (default smtp.gmail.com:465)
    SMTP_TIMEOUT_SECONDS      timeout de conexión y envío (default 10)
"""

from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from urllib.parse import urlparse

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from core.email_otp import env_positive_int
from core.logging_config import mask_email

logger = logging.getLogger(__name__)

TEMPLATES_PATH = Path(__file__).resolve().parents[1] / "templates" / "emails"
DEFAULT_SMTP_HOST = "smtp.gmail.com"
DEFAULT_SMTP_PORT = 465
DEFAULT_SMTP_TIMEOUT_SECONDS = 10
RECEIPT_SUBJECT = "Purchase authorized under your permission"
# 9A: cómo se protege la conexión SMTP. "ssl" (TLS implícito, 465) es el default;
# "starttls" (587) es lo que ofrecen la mayoría de los proveedores transaccionales;
# "none" es SOLO para un capturador local (staging local, docs/DEPLOY.md): no envía
# credenciales nunca y solo se acepta con un host de loopback o un nombre de servicio
# de red privada sin puntos (p. ej. "mailpit" en docker compose).
SMTP_SECURITY_MODES = ("ssl", "starttls", "none")
_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class SmtpConfigError(RuntimeError):
    """SMTP_SECURITY inválido, o "none" hacia un host que no es local."""


# Autoescape para las plantillas HTML; el texto plano no es HTML. StrictUndefined: una
# variable que falta es un error, no un hueco silencioso en el correo.
_templates = Environment(
    loader=FileSystemLoader(str(TEMPLATES_PATH)),
    autoescape=select_autoescape(enabled_extensions=("html.j2",), default_for_string=False, default=False),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


@dataclass(frozen=True)
class SmtpConfig:
    user: str
    password: str
    host: str
    port: int
    timeout_seconds: int
    security: str = "ssl"

    @classmethod
    def from_env(cls) -> SmtpConfig:
        return cls(
            user=os.environ.get("SMTP_USER", ""),
            password=os.environ.get("SMTP_PASS", ""),
            host=(os.environ.get("SMTP_HOST") or "").strip() or DEFAULT_SMTP_HOST,
            port=env_positive_int("SMTP_PORT", DEFAULT_SMTP_PORT),
            timeout_seconds=env_positive_int("SMTP_TIMEOUT_SECONDS", DEFAULT_SMTP_TIMEOUT_SECONDS),
            security=(os.environ.get("SMTP_SECURITY") or "ssl").strip().lower(),
        )

    def validate(self) -> None:
        """Fail-closed: un modo desconocido, o texto plano hacia un host público."""
        if self.security not in SMTP_SECURITY_MODES:
            raise SmtpConfigError(f"SMTP_SECURITY must be one of: {', '.join(SMTP_SECURITY_MODES)}.")
        host = self.host.strip().lower()
        if self.security == "none" and host not in _LOOPBACK_HOSTS and "." in host:
            raise SmtpConfigError(
                "SMTP_SECURITY=none is only for a local capture server (loopback or a private "
                "service name such as 'mailpit'); use ssl or starttls for a real SMTP server."
            )

    @property
    def configured(self) -> bool:
        # Sin TLS no hay login (nunca se mandan credenciales en claro): basta el remitente.
        if self.security == "none":
            return bool(self.user)
        return bool(self.user and self.password)

    @property
    def sender(self) -> str:
        return f"Saturday Agent <{self.user}>" if self.user else "Saturday Agent <no-reply@example.com>"


def validate_smtp_config() -> None:
    """Al arrancar (api/main.py): la configuración SMTP presente debe ser válida."""
    SmtpConfig.from_env().validate()


def _deliver(config: SmtpConfig, message, recipient: str) -> None:
    """Envía por SMTP con timeout según SMTP_SECURITY. Lanza la excepción del envío."""
    config.validate()
    if config.security == "none":
        with smtplib.SMTP(config.host, config.port, timeout=config.timeout_seconds) as plain:
            plain.sendmail(config.user, [recipient], message.as_string())
        return
    if config.security == "starttls":
        with smtplib.SMTP(config.host, config.port, timeout=config.timeout_seconds) as server:
            server.starttls(context=ssl.create_default_context())
            server.login(config.user, config.password)
            server.sendmail(config.user, [recipient], message.as_string())
        return
    with smtplib.SMTP_SSL(config.host, config.port, timeout=config.timeout_seconds) as secure:
        secure.login(config.user, config.password)
        secure.sendmail(config.user, [recipient], message.as_string())


# ── Códigos OTP ─────────────────────────────────────────────────────────────

# Qué autoriza cada código: el correo lo dice, para que la persona sepa qué está
# aprobando. Un código de "registrar llave" que no pidió es la señal de que alguien
# usa su sesión.
OTP_PURPOSE_LOGIN = "login"
OTP_PURPOSE_REGISTER_KEY = "register-key"
_OTP_EMAIL_TEXT = {
    OTP_PURPOSE_LOGIN: (
        "Your Aegis verification code",
        "🛡️ Zero-Trust Verification Code (Aegis):\n\nYour 6-digit verification code is: {code}\n\n",
    ),
    OTP_PURPOSE_REGISTER_KEY: (
        "Confirm a new security key",
        (
            "Someone signed in to your account is registering a new security key for signing "
            "purchase permissions.\n\nIf it was you, your confirmation code is: {code}\n\n"
            "If it wasn't you, do NOT use this code: someone may have access to your session. "
            "Sign out and sign back in.\n\n"
        ),
    ),
}


def enviar_token_otp(
    correo_destino: str, codigo_otp: str, minutos_validez: int = 10, proposito: str = OTP_PURPOSE_LOGIN
) -> dict:
    """
    Sends the 6-digit verification code (OTP) from the configured SMTP account.

    The code travels ONLY in the email body: never in the subject, logs, or the
    returned dict. Returns sent_via="smtp" only when delivery actually succeeded.
    `proposito` selects what the email says the code authorizes (login vs. registering a key).
    """
    dest = (correo_destino or "").strip().lower()
    if not dest or "@" not in dest:
        return {"status": 400, "message": "Invalid email address.", "sent_via": "error"}
    if proposito not in _OTP_EMAIL_TEXT:
        raise ValueError(f"Unknown OTP purpose: {proposito!r}.")

    config = SmtpConfig.from_env()
    subject, intro = _OTP_EMAIL_TEXT[proposito]
    msg = MIMEText(
        intro.format(code=codigo_otp)
        + f"This code expires in {minutos_validez} minutes and can be used only once. "
        f"Do not share it with anyone.",
        "plain",
        "utf-8",
    )
    msg["Subject"] = subject
    msg["From"] = config.sender
    msg["To"] = dest

    if config.configured:
        try:
            _deliver(config, msg, dest)
            logger.info("verification code emailed to %s", mask_email(dest))
            return {"status": 200, "message": "Verification code sent.", "sent_via": "smtp"}
        except Exception as err:  # noqa: BLE001 — cualquier fallo de envío; un traceback llevaría el correo
            # Solo el tipo de error: el detalle del servidor SMTP podría reflejar el mensaje.
            logger.warning("verification code email to %s failed: %s", mask_email(dest), type(err).__name__)
            return {"status": 500, "message": "Email delivery failed.", "sent_via": "error"}

    return {"status": 200, "message": "SMTP not configured; email not sent.", "sent_via": "memory"}


# ── Recibo de una compra autorizada ─────────────────────────────────────────


@dataclass(frozen=True)
class PurchaseReceipt:
    """Datos REALES de una compra aprobada (los que verificó /verify y registró el ledger)."""

    recipient_email: str  # dueño verificado del mandato
    mandate_id: str
    attempt_id: str
    description: str  # descripción de la oferta (dato no confiable: se escapa)
    merchant_name: str  # nombre que mostró la oferta (no confiable: se escapa)
    merchant_id: str  # derivado del dominio de la oferta (core/merchant_identity)
    amount_cents: int
    currency: str
    authorized_at: str  # instante del evento del ledger
    offer_url: str | None = None
    ledger_event_id: str | None = None
    holder_name: str | None = None
    # 8.3: la compra la aprobó la PERSONA al revisar una escalación (no el mandato solo).
    # El recibo lo dice tal cual (R12): no fue Saturday quien la autorizó.
    approved_by_person: bool = False
    # 9A: la oferta fue de DEMOSTRACIÓN (sin OpenAI, core/offer_source), no de una
    # búsqueda real. El recibo lo dice tal cual (R12).
    demo_offer: bool = False


def _http_url(url: str | None) -> str | None:
    """Solo enlaces http(s); cualquier otro esquema (javascript:, data:) no se enlaza."""
    if not isinstance(url, str):
        return None
    try:
        parsed = urlparse(url.strip())
    except ValueError:
        return None
    return url.strip() if parsed.scheme in ("http", "https") and parsed.hostname else None


def render_purchase_receipt(receipt: PurchaseReceipt) -> tuple[str, str, str]:
    """(asunto, texto, html). El asunto es fijo: sin datos personales ni de la compra."""
    from core.money import format_money

    context = {
        "holder_name": (receipt.holder_name or "").strip() or None,
        "description": receipt.description,
        "amount": format_money(receipt.amount_cents),
        "currency": receipt.currency,
        "merchant_name": receipt.merchant_name,
        "merchant_id": receipt.merchant_id,
        "offer_url": _http_url(receipt.offer_url),
        "authorized_at": receipt.authorized_at,
        "mandate_id": receipt.mandate_id,
        "attempt_id": receipt.attempt_id,
        "ledger_event_id": receipt.ledger_event_id,
        "approved_by_person": receipt.approved_by_person,
        "demo_offer": receipt.demo_offer,
    }
    text = _templates.get_template("purchase_receipt.txt.j2").render(context)
    html = _templates.get_template("purchase_receipt.html.j2").render(context)
    return RECEIPT_SUBJECT, text, html


def send_purchase_receipt(receipt: PurchaseReceipt) -> dict:
    """Envía el recibo al dueño del mandato. Nunca rompe la compra: devuelve el
    resultado (sent / skipped / failed) para que quien llama lo registre."""
    dest = (receipt.recipient_email or "").strip().lower()
    if not dest or "@" not in dest:
        return {"status": "skipped", "reason": "The mandate has no verified owner email."}
    subject, text, html = render_purchase_receipt(receipt)
    config = SmtpConfig.from_env()
    if not config.configured:
        return {"status": "skipped", "reason": "SMTP is not configured."}

    message = MIMEMultipart("alternative")
    message["Subject"] = subject
    message["From"] = config.sender
    message["To"] = dest
    message.attach(MIMEText(text, "plain", "utf-8"))
    message.attach(MIMEText(html, "html", "utf-8"))
    try:
        _deliver(config, message, dest)
    except Exception as error:  # noqa: BLE001 — timeout, rechazo, credenciales…; solo el tipo sale
        return {"status": "failed", "reason": type(error).__name__}
    return {"status": "sent"}


def deliver_purchase_receipt(receipt: PurchaseReceipt) -> dict:
    """send_purchase_receipt para quien acaba de registrar una compra: NUNCA lanza
    (el recibo no deshace ni rompe una compra aprobada) y deja en el log, sin datos
    personales, por qué no salió. Lo usan la compra del agente y la aprobación humana
    de una escalación (8.3): las dos avisan al dueño igual."""
    try:
        result = send_purchase_receipt(receipt)
    except Exception as error:  # noqa: BLE001 — el recibo nunca deshace ni rompe una compra aprobada
        result = {"status": "failed", "reason": type(error).__name__}
    if result["status"] != "sent":
        logger.info(
            "receipt for %s not sent: %s (%s)",
            receipt.attempt_id,
            result["status"],
            result.get("reason", ""),
        )
    return result
