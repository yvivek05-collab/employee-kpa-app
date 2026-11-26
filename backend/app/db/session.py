from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.config import settings

_url = settings().database_url
# PostgreSQL safety limits (2026-11-21): a request waiting for a lock gives up after 60 s with an error instead of
# hanging the page forever, and a transaction left idle for 5 minutes is ended by the database.
_connect_args = {"options": "-c lock_timeout=60000 -c idle_in_transaction_session_timeout=300000"} if _url.startswith("postgresql") else {}
engine = create_engine(_url, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    # Always declare as Depends(get_db, scope="function"): the commit must finish before the
    # response is sent, otherwise a client can act on (or be told about) uncommitted data.
    with SessionLocal() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
