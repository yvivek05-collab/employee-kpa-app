"""Shared SMTP delivery for authentication and system notifications."""
import smtplib
import ssl
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from email.message import EmailMessage
from app.core.config import settings


def mail_settings():
    cfg = settings()
    path = Path(cfg.evidence_dir) / ".private" / "smtp.json"
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            return SimpleNamespace(**json.load(stream))
    return SimpleNamespace(smtp_host=cfg.smtp_host, smtp_port=cfg.smtp_port, smtp_security=cfg.smtp_security,
                           smtp_username=cfg.smtp_username, smtp_password=cfg.smtp_password, smtp_from=cfg.smtp_from)


def save_mail_settings(values):
    path = Path(settings().evidence_dir) / ".private" / "smtp.json"
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".smtp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(values, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def send_email(message: EmailMessage) -> None:
    cfg = mail_settings()
    connection = smtplib.SMTP_SSL if cfg.smtp_security == "ssl" else smtplib.SMTP
    options = {"context": ssl.create_default_context()} if cfg.smtp_security == "ssl" else {}
    with connection(cfg.smtp_host, cfg.smtp_port, timeout=10, **options) as smtp:
        if cfg.smtp_security == "starttls":
            smtp.starttls(context=ssl.create_default_context())
        if cfg.smtp_username:
            smtp.login(cfg.smtp_username, cfg.smtp_password)
        smtp.send_message(message)
