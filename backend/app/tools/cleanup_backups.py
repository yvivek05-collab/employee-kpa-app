"""Expire evidence-backup download links and remove ZIPs after their retention period.
Runs hourly on the server (cron, as the application's service account):
    python -m app.tools.cleanup_backups
"""
from sqlalchemy import select
from app.db.session import SessionLocal
from app.models import BackupJob
from app.services.backups import tidy


def main():
    with SessionLocal() as db:
        jobs = list(db.scalars(select(BackupJob).where(BackupJob.status.in_(("Queued", "Running", "Ready", "Link expired")))))
        changed = sum(1 for job in jobs if tidy(db, job))
        db.commit()
    print(f"Backups updated: {changed}")


if __name__ == "__main__":
    main()
