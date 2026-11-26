from sqlalchemy import func, select
from app.core.security import digest
from app.models import LoginAttempt


def ip_attempts(db):
    db.expire_all()
    return db.scalar(select(func.count()).select_from(LoginAttempt).where(LoginAttempt.key == digest("ip:testclient")))


def test_successful_logins_do_not_count_toward_shared_ip_limit(client, db):
    for _ in range(3):
        response = client.post("/api/v1/auth/login", json={"identifier": "admin@example.org", "password": "TestPassword!123"})
        assert response.status_code == 200, response.text
    assert ip_attempts(db) == 0
    assert client.post("/api/v1/auth/login", json={"identifier": "admin@example.org", "password": "wrong"}).status_code == 401
    assert ip_attempts(db) == 1
