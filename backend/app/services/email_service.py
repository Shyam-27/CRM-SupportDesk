from dataclasses import dataclass
from email.message import EmailMessage
import logging
import smtplib

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class EmailDispatchResult:
    sent: bool
    mode: str
    error: str | None = None


def send_email_safe(
    *,
    to_email: str,
    subject: str,
    body: str,
) -> EmailDispatchResult:
    """Send an email via SMTP when configured, else log cleanly via stub adapter."""
    settings = get_settings()

    if not settings.EMAIL_ENABLED or not settings.SMTP_HOST.strip():
        logger.info(
            "Email stub dispatch (SMTP disabled/unconfigured): to=%s subject=%s",
            to_email,
            subject,
        )
        return EmailDispatchResult(sent=False, mode="stub_logger")

    msg = EmailMessage()
    msg["From"] = settings.EMAIL_FROM
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=5) as server:
            server.ehlo()
            if settings.SMTP_PORT == 587:
                server.starttls()
                server.ehlo()
            if settings.SMTP_USER and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)
        return EmailDispatchResult(sent=True, mode="smtp")
    except Exception as exc:
        logger.warning(
            "SMTP delivery failed without blocking workflow: to=%s error=%s",
            to_email,
            type(exc).__name__,
        )
        return EmailDispatchResult(
            sent=False,
            mode="smtp_failed_fallback",
            error=type(exc).__name__,
        )
