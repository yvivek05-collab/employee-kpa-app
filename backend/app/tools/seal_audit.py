"""Seal new audit-log entries into each company's hash chain.
Runs every 15 minutes on the server (cron, as the application's service account):
    python -m app.tools.seal_audit
"""
from app.db.session import SessionLocal
from app.services.audit_chain import seal


def main():
    with SessionLocal() as db:
        sealed = seal(db)
        db.commit()
    print(f"Audit entries sealed: {sealed}")


if __name__ == "__main__":
    main()
