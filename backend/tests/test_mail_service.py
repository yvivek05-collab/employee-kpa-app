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
    monkeypatch.setattr(mail, 'mail_settings', lambda: SimpleNamespace(smtp_host='smtp.example.org', smtp_port=587, smtp_security='starttls', smtp_username='account', smtp_password='secret'))
    monkeypatch.setattr(mail.smtplib, 'SMTP', SMTP)
    message = EmailMessage()
    message['To'] = 'admin@example.org'
    mail.send_email(message)
    assert calls == [('connect','smtp.example.org',587), ('tls', True), ('login','account','secret'), ('sent','admin@example.org')]


def test_mail_status_requires_super_admin(admin, client):
    # The seeded admin is not the software owner (super admin).
    response = admin.get('/api/v1/admin/smtp')
    assert response.status_code == 403


def test_saved_settings_are_private_and_keep_existing_password(monkeypatch, tmp_path):
    from app.services import mail
    monkeypatch.setattr(mail, 'settings', lambda: SimpleNamespace(evidence_dir=str(tmp_path), smtp_host='', smtp_port=587, smtp_security='starttls', smtp_username='', smtp_password='', smtp_from='noreply@example.org'))
    values = {'smtp_host':'smtp.gmail.com', 'smtp_port':587, 'smtp_security':'starttls', 'smtp_username':'test@example.org', 'smtp_password':'app-secret', 'smtp_from':'test@example.org'}
    mail.save_mail_settings(values)
    assert mail.mail_settings().smtp_password == 'app-secret'
    assert (tmp_path / '.private' / 'smtp.json').is_file()
