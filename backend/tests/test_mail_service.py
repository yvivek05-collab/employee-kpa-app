from types import SimpleNamespace
from email.message import EmailMessage


def test_mail_uses_tls_and_authenticates(monkeypatch):
    from app.services import mail
    calls = []
    class SMTP:
        def __init__(self, host, port, **kwargs): calls.append(('connect', host, port))
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def starttls(self, **kwargs): calls.append(('tls', bool(kwargs.get('context'))))
        def login(self, username, password): calls.append(('login', username, password))
        def send_message(self, message): calls.append(('sent', message['To']))
    monkeypatch.setattr(mail, 'settings', lambda: SimpleNamespace(smtp_host='smtp.example.org', smtp_port=587, smtp_security='starttls', smtp_username='account', smtp_password='secret'))
    monkeypatch.setattr(mail.smtplib, 'SMTP', SMTP)
    message = EmailMessage()
    message['To'] = 'admin@example.org'
    mail.send_email(message)
    assert calls == [('connect','smtp.example.org',587), ('tls', True), ('login','account','secret'), ('sent','admin@example.org')]


def test_mail_status_requires_super_admin(admin, client):
    # The seeded admin is not the software owner (super admin).
    response = admin.get('/api/v1/admin/smtp')
    assert response.status_code == 403
