from datetime import date, datetime
from sqlalchemy import (
    String,
    ForeignKey,
    Date,
    DateTime,
    Integer,
    Boolean,
    Text,
    JSON,
    UniqueConstraint,
    CheckConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Tracked, Identity, utcnow
from app.models.projects import ScopedMaster


class OrganizationLevelType(ScopedMaster, Base):
    __tablename__ = "organization_level_types"
    __table_args__ = (UniqueConstraint("organization_id", "code"),)
    level_order: Mapped[int] = mapped_column(Integer, default=1)
    icon: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)


class StructureVersion(Tracked, Base):
    __tablename__ = "organization_structure_versions"
    __table_args__ = (
        UniqueConstraint("organization_id", "number"),
        CheckConstraint(
            "status in ('Draft','Pending Approval','Approved','Published','Archived')"
        ),
    )
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    number: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[date] = mapped_column(Date, index=True)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="Draft")
    approval_required: Mapped[bool] = mapped_column(Boolean, default=True)
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class NodeVersion(Identity, Base):
    __tablename__ = "organization_node_versions"
    __table_args__ = (
        UniqueConstraint("structure_id", "code"),
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from"),
    )
    structure_id: Mapped[str] = mapped_column(
        ForeignKey("organization_structure_versions.id"), index=True
    )
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    type_id: Mapped[str] = mapped_column(ForeignKey("organization_level_types.id"))
    type_name: Mapped[str] = mapped_column(String(160))
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("organization_node_versions.id")
    )
    head_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    description: Mapped[str | None] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Position(Identity, Base):
    __tablename__ = "positions"
    __table_args__ = (
        UniqueConstraint("structure_id", "code"),
        CheckConstraint("sanctioned_strength > 0"),
    )
    structure_id: Mapped[str] = mapped_column(
        ForeignKey("organization_structure_versions.id"), index=True
    )
    node_id: Mapped[str] = mapped_column(ForeignKey("organization_node_versions.id"))
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    reports_to_id: Mapped[str | None] = mapped_column(ForeignKey("positions.id"))
    designation_id: Mapped[str | None] = mapped_column(
        ForeignKey("organization_nodes.id")
    )
    grade_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    position_type: Mapped[str] = mapped_column(String(80), default="Other")
    sanctioned_strength: Mapped[int] = mapped_column(Integer, default=1)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class PositionAssignment(Identity, Base):
    __tablename__ = "position_assignments"
    structure_id: Mapped[str] = mapped_column(
        ForeignKey("organization_structure_versions.id"), index=True
    )
    position_id: Mapped[str] = mapped_column(ForeignKey("positions.id"))
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    assignment_type: Mapped[str] = mapped_column(String(30), default="Primary")
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    order_reference: Mapped[str | None] = mapped_column(String(160))
    remarks: Mapped[str | None] = mapped_column(Text)


class ReportingRelationship(Identity, Base):
    __tablename__ = "employee_reporting_relationships"
    structure_id: Mapped[str] = mapped_column(
        ForeignKey("organization_structure_versions.id"), index=True
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    manager_id: Mapped[str] = mapped_column(ForeignKey("employees.id"), index=True)
    relationship_type: Mapped[str] = mapped_column(String(40))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)


class StructureChange(Identity, Base):
    __tablename__ = "organization_change_requests"
    structure_id: Mapped[str] = mapped_column(
        ForeignKey("organization_structure_versions.id"), index=True
    )
    action: Mapped[str] = mapped_column(String(50))
    reason: Mapped[str] = mapped_column(Text)
    actor_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
