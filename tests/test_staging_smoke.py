"""9A: el humo de caja negra (scripts/staging_smoke.py) corre también EN PROCESO, contra
la app en modo producción (sin AUTH_DEV_MODE) y con un capturador SMTP en memoria en
lugar de Mailpit. Es el mismo recorrido que el job de CI "docker-staging" hace contra la
imagen: aquí se prueba el script y el flujo completo sin red (R15)."""

import email as email_lib
import json
from email.header import decode_header, make_header

import pytest
from fastapi.testclient import TestClient

from api.main import app
from core import notifications
from scripts import staging_smoke


class CaptureMailbox:
    """Buzón en memoria con la interfaz de MailpitMailbox."""

    def __init__(self):
        self.messages: list[dict] = []

    def deliver(self, recipients, raw):
        message = email_lib.message_from_string(raw)
        texts = [
            part.get_payload(decode=True).decode("utf-8")
            for part in message.walk()
            if part.get_content_type() == "text/plain"
        ]
        for recipient in recipients:
            self.messages.append(
                {
                    "ID": f"m{len(self.messages)}",
                    "To": recipient,
                    "Subject": str(make_header(decode_header(message["Subject"]))),
                    "Text": "\n".join(texts),
                }
            )

    def seen(self, recipient):
        return {m["ID"] for m in self.messages if m["To"] == recipient}

    def wait_for(self, recipient, subject, *, after, timeout=20.0):
        for message in self.messages:
            if message["To"] == recipient and message["ID"] not in after and message["Subject"] == subject:
                return message
        raise staging_smoke.SmokeFailure(f"no email {subject!r}")


@pytest.fixture()
def capture(monkeypatch, service_key):
    mailbox = CaptureMailbox()

    class CaptureSMTP:
        def __init__(self, host, port, timeout=None):
            assert host == "127.0.0.1"

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def sendmail(self, sender, recipients, raw):
            mailbox.deliver(recipients, raw)

    monkeypatch.setenv("SMTP_USER", "saturday@agentbuyer.example")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_SECURITY", "none")
    monkeypatch.setenv("OFFER_SOURCE", "demo")
    monkeypatch.setattr(notifications.smtplib, "SMTP", CaptureSMTP)
    return mailbox


def test_the_production_smoke_passes_end_to_end_in_process(capture, tmp_path, capsys):
    report_path = tmp_path / "report.json"
    with TestClient(app) as http:
        code = staging_smoke.main(["--report", str(report_path)], http=http, mail=capture)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert code == 0 and report["ok"] is True
    assert [step["step"] for step in report["steps"]] == [
        "health",
        "offer_source",
        "anonymous_refused",
        "login_by_email_code",
        "enroll_device_key",
        "sign_mandate_v2",
        "agent_buys",
        "service_boundary",
        "revoke_then_blocked",
        "ledger_verifies",
    ]
    assert all(step["ok"] for step in report["steps"])
    subjects = [m["Subject"] for m in capture.messages]
    assert subjects == [
        staging_smoke.LOGIN_SUBJECT,
        staging_smoke.STEP_UP_SUBJECT,
        staging_smoke.RECEIPT_SUBJECT,
    ]
    # R13: el reporte no lleva códigos, tokens ni llaves.
    printed = capsys.readouterr().out
    assert "access_token" not in printed and "Bearer" not in printed


def test_a_failing_step_is_reported_and_exits_non_zero(capture, capsys):
    with TestClient(app) as http:
        code = staging_smoke.main(["--expect-offer-source", "web"], http=http, mail=capture)
    out = capsys.readouterr()
    report = json.loads(out.out)
    assert code == 1 and report["ok"] is False
    assert report["steps"][-1]["step"] == "offer_source" and report["steps"][-1]["ok"] is False
    assert "expected 'web'" in report["steps"][-1]["error"]
    assert "SMOKE FAILED" in out.err


def test_the_smoke_refuses_a_dev_mode_server(capture, monkeypatch, capsys):
    """Si el servidor devuelve el código en la respuesta (dev), el humo de producción falla."""
    monkeypatch.setenv("AUTH_DEV_MODE", "true")
    with TestClient(app) as http:
        code = staging_smoke.main([], http=http, mail=capture)
    report = json.loads(capsys.readouterr().out)
    assert code == 1
    failed = report["steps"][-1]
    assert failed["step"] == "login_by_email_code" and "never return it" in failed["error"]


def test_codes_must_be_unique_and_never_in_the_subject():
    assert staging_smoke.code_from({"Subject": "Hi", "Text": "Your code is: 123456"}) == "123456"
    with pytest.raises(staging_smoke.SmokeFailure):
        staging_smoke.code_from({"Subject": "Code 123456", "Text": "Your code is: 123456"})
    with pytest.raises(staging_smoke.SmokeFailure):
        staging_smoke.code_from({"Subject": "Hi", "Text": "123456 or 654321"})


def test_mailpit_mailbox_reads_the_capture_api_without_network():
    import httpx

    messages = [{"ID": "a1", "Subject": "Other"}, {"ID": "b2", "Subject": staging_smoke.LOGIN_SUBJECT}]

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/search":
            assert request.url.params["query"] == 'to:"p@example.com"'
            return httpx.Response(200, json={"messages": messages})
        assert request.url.path == "/api/v1/message/b2"
        return httpx.Response(
            200, json={"ID": "b2", "Subject": staging_smoke.LOGIN_SUBJECT, "Text": "code: 123456"}
        )

    mailbox = staging_smoke.MailpitMailbox(
        "http://mailpit.invalid/", httpx.Client(transport=httpx.MockTransport(handler))
    )
    assert mailbox.seen("p@example.com") == {"a1", "b2"}
    found = mailbox.wait_for("p@example.com", staging_smoke.LOGIN_SUBJECT, after={"a1"})
    assert staging_smoke.code_from(found) == "123456"
    with pytest.raises(staging_smoke.SmokeFailure, match="no email"):
        mailbox.wait_for("p@example.com", staging_smoke.LOGIN_SUBJECT, after={"a1", "b2"}, timeout=0.01)
