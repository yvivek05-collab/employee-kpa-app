from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import (
    String,
    ForeignKey,
    Date,
    DateTime,
    Integer,
    Boolean,
    Numeric,
    Text,
    JSON,
    UniqueConstraint,
    CheckConstraint,
    Index,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Tracked, Identity, utcnow


class ScopedMaster(Tracked):
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ProjectCategory(ScopedMaster, Base):
    __tablename__ = "project_categories"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)


class ProjectStatus(ScopedMaster, Base):
    __tablename__ = "project_statuses"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=False)


class ProjectRole(ScopedMaster, Base):
    __tablename__ = "project_roles"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)


class ProjectPolicy(Base):
    __tablename__ = "project_policies"
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), primary_key=True
    )
    allocation_cap: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    __table_args__ = (CheckConstraint("allocation_cap IS NULL OR allocation_cap > 0"),)


class Project(ScopedMaster, Base):
    __tablename__ = "projects"
    __table_args__ = (
        UniqueConstraint("organization_id", "code"),
        CheckConstraint(
            "planned_completion_date IS NULL OR start_date IS NULL OR planned_completion_date >= start_date"
        ),
        CheckConstraint("project_value IS NULL OR project_value >= 0"),
        # EPC / BOM contracts need CAPEX (gross cost); COM does not. Projects created
        # before contract types existed keep NULL until they are next edited.
        CheckConstraint(
            "contract_type IS NULL OR contract_type IN ('EPC','BOM','COM','BOO')",
            name="ck_projects_contract_type",
        ),
        CheckConstraint(
            "contract_type IS NULL OR contract_type IN ('COM','BOM','BOO') OR project_value IS NOT NULL",
            name="ck_projects_capex_required",
        ),
    )
    contract_type: Mapped[str | None] = mapped_column(String(3))
    loa_date: Mapped[date | None] = mapped_column(Date)
    schedule_count: Mapped[int | None] = mapped_column(Integer)
    schedule_unit: Mapped[str | None] = mapped_column(String(10))
    eot_finish_date: Mapped[date | None] = mapped_column(Date)
    base_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    input_tax: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    lifecycle_status: Mapped[str | None] = mapped_column(String(20))
    spoc_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    short_name: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    project_type: Mapped[str | None] = mapped_column(String(80))
    category_id: Mapped[str | None] = mapped_column(ForeignKey("project_categories.id"))
    status_id: Mapped[str] = mapped_column(ForeignKey("project_statuses.id"))
    plant_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    department_id: Mapped[str | None] = mapped_column(
        ForeignKey("organization_nodes.id")
    )
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    head_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    start_date: Mapped[date | None] = mapped_column(Date)
    planned_completion_date: Mapped[date | None] = mapped_column(Date)
    actual_completion_date: Mapped[date | None] = mapped_column(Date)
    project_value: Mapped[Decimal | None] = mapped_column(Numeric(18, 2))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    customer: Mapped[str | None] = mapped_column(String(160))
    contractor: Mapped[str | None] = mapped_column(String(160))
    priority: Mapped[str] = mapped_column(String(30), default="Normal")
    remarks: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class ProjectAssignment(Tracked, Base):
    __tablename__ = "employee_project_assignments"
    __table_args__ = (
        CheckConstraint("allocation_percentage >= 0 AND allocation_percentage <= 100"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from"),
        Index(
            "ix_project_assignment_employee_project",
            "employee_id",
            "project_id",
            "effective_from",
        ),
    )
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id"), index=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("project_roles.id"))
    responsibility: Mapped[str | None] = mapped_column(Text)
    allocation_percentage: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    primary_project: Mapped[bool] = mapped_column(Boolean, default=False)
    reporting_officer_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    manager_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    remarks: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="Active")
    previous_id: Mapped[str | None] = mapped_column(
        ForeignKey("employee_project_assignments.id")
    )
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class ProjectAssignmentHistory(Identity, Base):
    __tablename__ = "employee_project_assignment_history"
    assignment_id: Mapped[str] = mapped_column(
        ForeignKey("employee_project_assignments.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(40))
    effective_date: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
