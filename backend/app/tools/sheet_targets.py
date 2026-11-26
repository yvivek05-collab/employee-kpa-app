"""Copy saved KPA Target Sheet values to employees' monthly targets (safe to repeat).

    python -m app.tools.sheet_targets
Only empty months are filled; manual, role-master, submitted and locked targets are untouched.
"""
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import AppraisalCycle, KpaFyTarget
from app.services import sheet_targets


def main():
    total = 0
    with SessionLocal() as db:
        for cycle in db.scalars(select(AppraisalCycle).where(AppraisalCycle.status.in_(("Draft", "Open")))):
            actor = db.scalar(select(KpaFyTarget.updated_by).where(KpaFyTarget.cycle_id == cycle.id)
                              .order_by(KpaFyTarget.updated_at.desc()).limit(1))
            if actor:
                total += sheet_targets.apply(db, cycle.organization_id, cycle, actor)
        db.commit()
    print(f"    Monthly targets set from the KPA Target Sheet: {total}")


if __name__ == "__main__":
    main()
