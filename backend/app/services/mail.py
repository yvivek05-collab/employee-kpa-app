"""Shared SMTP delivery for authentication and system notifications."""
import smtplib
import ssl
from email.message import EmailMessage
from app.core.config import settings


def send_email(message: EmailMessage) -> None:
    cfg = settings()
    connection = smtplib.SMTP_SSL if cfg.smtp_security == "ssl" else smtplib.SMTP
    options = {"context": ssl.create_default_context()} if cfg.smtp_security == "ssl" else {}
    with connection(cfg.smtp_host, cfg.smtp_port, timeout=10, **options) as smtp:
        if cfg.smtp_security == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if cfg.smtp_username:
            smtp.login(cfg.smtp_username, cfg.smtp_password)
        smtp.send_message(message)
