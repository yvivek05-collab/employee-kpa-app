import os

os.environ["JWT_SECRET"] = "test-only-secret-at-least-thirty-two-characters"
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["COOKIE_SECURE"] = "false"
os.environ["KPA_SEED_BUILTIN_ROLES"] = "1"  # the tests use the old built-in sample roles
os.environ["ADMIN_LOGIN_EMAIL"] = "admin@example.org"
import tempfile
os.environ["EVIDENCE_DIR"] = tempfile.mkdtemp(prefix="kpa-evidence-")  # files never touch the project
os.environ["BACKUP_DIR"] = os.path.join(os.environ["EVIDENCE_DIR"], "_backups")
os.environ["KPA_BACKUP_SYNC"] = "1"  # backups are built at once in tests, not in a thread
os.environ["CLAMD_SOCKET"] = os.path.join(os.environ["EVIDENCE_DIR"], "no-clamd")
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.seed import seed


def install_database_functions(engine):
    """create_all skips migration-defined functions; install them from the migration itself."""
    import importlib.util
    from pathlib import Path
    from sqlalchemy import text

    path = Path(__file__).parents[1] / "migrations" / "versions" / "20261105_custom_role_delete.py"
    spec = importlib.util.spec_from_file_location("custom_role_delete", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with engine.begin() as connection:
        connection.execute(text("DROP FUNCTION IF EXISTS delete_custom_role(varchar, varchar)"))
        connection.execute(text(module.FUNCTION_SQL))


def account_for(db, employee_id=None, **fields):
    """Every employee now gets a login automatically (SAIL Personal Number). Fixtures that
    used to insert one reuse it and set the given fields instead."""
    from sqlalchemy import select
    from app.models import User
    user = db.scalar(select(User).where(User.employee_id == employee_id)) if employee_id else None
    if user is None:
        user = User(employee_id=employee_id, **fields)
    else:
        for key, value in fields.items():
            setattr(user, key, value)
        user.must_change_password = False
    return user


@pytest.fixture
def db():
    test_url = os.environ.get("KPA_TEST_DATABASE_URL")
    if test_url and not test_url.endswith("/kpa_test_suite"):
        raise RuntimeError(
            "Integration tests require a dedicated kpa_test_suite database"
        )
    engine = (
        create_engine(test_url)
        if test_url
        else create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    )

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        if not test_url:
            connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    if test_url:
        install_database_functions(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory() as session:
        seed(session, "admin@example.org", "TestPassword!123")

    def override():
        with factory() as session:
            try:
                yield session
                session.commit()
            except Exception:
                session.rollback()
                raise

    app.dependency_overrides[get_db] = override
    with factory() as session:
        yield session
    app.dependency_overrides.clear()
    engine.dispose()


@pytest.fixture
def client(db):
    with TestClient(app) as client:
        client.headers["Origin"] = "http://localhost:5173"
        yield client


@pytest.fixture
def admin(client):
    response = client.post(
        "/api/v1/auth/login",
        json={"identifier": "admin@example.org", "password": "TestPassword!123"},
    )
    assert response.status_code == 200, response.text
    client.headers["Authorization"] = (
        "Bearer " + response.json()["data"]["access_token"]
    )
    return client
