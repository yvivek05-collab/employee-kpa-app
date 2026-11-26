"""Move evidence files that are still stored inside the database into the evidence folder.

Run as the application's service account (it owns the folder):
    python -m app.tools.move_evidence
Safe to run again: only files still in the database are moved, each checked against its
SHA-256 before the database copy is cleared. Prints how many files were moved.
"""
import hashlib
from sqlalchemy import select, func
from sqlalchemy.orm import undefer
from app.db.session import SessionLocal
from app.models import PerformanceEvidence
from app.services.evidence_files import base_dir


def move(db, batch=50):
    """Move every database-stored file of this session's database; returns (moved, skipped)."""
    moved = skipped = 0
    if True:
        while True:
            rows = db.scalars(select(PerformanceEvidence).options(undefer(PerformanceEvidence.content)).where(
                PerformanceEvidence.storage_path.is_(None), func.length(PerformanceEvidence.content) > 0,
            ).order_by(PerformanceEvidence.id).offset(skipped).limit(batch)).all()
            if not rows:
                break
            for row in rows:
                content = row.content
                if hashlib.sha256(content).hexdigest() != row.sha256:
                    skipped += 1  # left in the database; reported below
                    continue
                stamp = row.created_at
                relative = f"{row.organization_id}/{stamp:%Y}/{stamp:%m}/{row.id}"
                target = base_dir() / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
                if hashlib.sha256(target.read_bytes()).hexdigest() != row.sha256:
                    target.unlink(missing_ok=True)
                    skipped += 1
                    continue
                row.storage_path, row.stored_bytes, row.content = relative, len(content), b""
                moved += 1
            db.commit()
    return moved, skipped


def main():
    with SessionLocal() as db:
        moved, skipped = move(db)
    print(f"Evidence files moved to {base_dir()}: {moved}" + (f" (left in database after a checksum mismatch: {skipped})" if skipped else ""))


if __name__ == "__main__":
    main()
