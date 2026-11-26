from sqlalchemy import ForeignKey, String, Text, Integer, JSON, UniqueConstraint, DateTime
from datetime import datetime
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, utcnow


class DeletedStructure(Base):
    __tablename__ = 'deleted_structure_versions'
    structure_id: Mapped[str] = mapped_column(ForeignKey('organization_structure_versions.id'), primary_key=True)
    actor_id: Mapped[str] = mapped_column(ForeignKey('users.id'))
    reason: Mapped[str] = mapped_column(Text)
    deleted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HierarchyState(Base):
    __tablename__ = 'hierarchy_states'
    structure_id: Mapped[str] = mapped_column(ForeignKey('organization_structure_versions.id'), primary_key=True)


class HierarchyPerson(Identity, Base):
    __tablename__ = 'hierarchy_people'
    __table_args__ = (UniqueConstraint('structure_id', 'employee_id'),)
    structure_id: Mapped[str] = mapped_column(ForeignKey('organization_structure_versions.id'), index=True)
    employee_id: Mapped[str] = mapped_column(ForeignKey('employees.id'))
    manager_id: Mapped[str | None] = mapped_column(ForeignKey('employees.id'))
    node_id: Mapped[str | None] = mapped_column(ForeignKey('organization_node_versions.id'))
    department_id: Mapped[str | None] = mapped_column(ForeignKey('organization_nodes.id'))
    designation_id: Mapped[str | None] = mapped_column(ForeignKey('organization_nodes.id'))
    position: Mapped[str] = mapped_column(String(160))
    remarks: Mapped[str | None] = mapped_column(Text)
    project_ids: Mapped[list] = mapped_column(JSON, default=list)


class HierarchyResponsibility(Identity, Base):
    __tablename__ = 'hierarchy_responsibilities'
    person_id: Mapped[str] = mapped_column(ForeignKey('hierarchy_people.id'), index=True)
    text: Mapped[str] = mapped_column(Text)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    kpa_ids: Mapped[list] = mapped_column(JSON, default=list)
