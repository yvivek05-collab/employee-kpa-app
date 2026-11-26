"""Backdate only the Demo User 1 assignment so annual demo targets can be created."""

import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select
from app.db.session import SessionLocal
from app.models import AuditLog, BusinessRole, Employee, EmployeeBusinessRole, EmployeeKpaPlan, User


EMPLOYEE_NUMBER = "DEMO_USER_1"
ROLE_NAME = "Demo User 1 KPA"
CYCLE_START = date(2026, 1, 1)


def main():
    with SessionLocal() as db:
        employee = db.scalar(select(Employee).where(Employee.employee_number == EMPLOYEE_NUMBER))
        administrator = db.scalar(select(User).where(User.email == "admin@example.org"))
        if not employee or not administrator:
            raise SystemExit("Demo employee or administrator was not found.")
        assignment = db.scalar(select(EmployeeBusinessRole).join(
            BusinessRole, EmployeeBusinessRole.role_id == BusinessRole.id
        ).where(
            EmployeeBusinessRole.employee_id == employee.id,
            BusinessRole.name == ROLE_NAME,
            EmployeeBusinessRole.effective_to.is_(None),
        ))
        if not assignment:
            raise SystemExit("Active Demo User 1 KPA role assignment was not found.")
        plans = list(db.scalars(select(EmployeeKpaPlan).where(
            EmployeeKpaPlan.assignment_id == assignment.id,
            EmployeeKpaPlan.kpa_code.like("DEMO_KPA_%"),
        )))
        if not plans:
            raise SystemExit("Demo KPA plans were not found.")
        old_assignment_date = str(assignment.effective_from)
        old_plan_dates = {plan.id: str(plan.effective_from) for plan in plans}
        assignment.effective_from = CYCLE_START
        assignment.updated_by = administrator.id
        for plan in plans:
            plan.effective_from = CYCLE_START
            plan.updated_by = administrator.id
        db.add(AuditLog(
            organization_id=administrator.organization_id,
            user_id=administrator.id,
            action="demo.kpa_assignment_backdated",
            entity_type="EmployeeBusinessRole",
            entity_id=assignment.id,
            old_value={"assignment_effective_from": old_assignment_date, "plan_effective_from": old_plan_dates},
            new_value={"effective_from": str(CYCLE_START), "employee_number": EMPLOYEE_NUMBER, "plans": len(plans)},
            request_id=str(uuid4()),
            ip_address="127.0.0.1",
            user_agent="local-demo-setup",
        ))
        db.commit()
        print(f"Backdated {len(plans)} Demo User 1 KPAs to {CYCLE_START.isoformat()}.")


if __name__ == "__main__":
    main()
