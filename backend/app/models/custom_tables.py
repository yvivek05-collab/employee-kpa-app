"""Custom Table Builder: tables an administrator designs (headers, data types, rules, formulas)
and publishes to a module menu, their versions, rows, row files and an append-only audit trail.

Nothing here is ever physically deleted: tables and rows are marked deleted / archived, and
every structure change is a new version, so existing data is never lost."""
from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base, Identity, utcnow


class CustomTable(Identity, Base):
    __tablename__ = "custom_tables"
    __table_args__ = (UniqueConstraint("organization_id", "code", name="uq_custom_tables_code"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    code: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    menu: Mapped[str] = mapped_column(String(40))  # see services/custom_rules.MENUS
    scope: Mapped[str] = mapped_column(String(10), default="common")  # common / project
    links: Mapped[list] = mapped_column(JSON, default=list)  # project, department, employee, ...
    status: Mapped[str] = mapped_column(String(10), default="Draft")  # Draft/Published/Inactive/Archived/Deleted
    permissions: Mapped[dict] = mapped_column(JSON, default=dict)  # holder -> [rights]
    current_version: Mapped[int | None] = mapped_column(Integer)  # published version number
    status_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))


class CustomTableVersion(Identity, Base):
    __tablename__ = "custom_table_versions"
    __table_args__ = (UniqueConstraint("table_id", "version_no", name="uq_custom_table_version"),)
    table_id: Mapped[str] = mapped_column(ForeignKey("custom_tables.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12), default="Draft")  # Draft / Published / Superseded / Discarded
    definition: Mapped[dict] = mapped_column(JSON, default=dict)
    reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_by: Mapped[str | None] = mapped_column(String(36))


class CustomTableRow(Identity, Base):
    __tablename__ = "custom_table_rows"
    __table_args__ = (Index("ix_custom_rows_table", "table_id", "deleted_at"),)
    table_id: Mapped[str] = mapped_column(ForeignKey("custom_tables.id"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    serial_no: Mapped[int] = mapped_column(Integer)
    data: Mapped[dict] = mapped_column(JSON, default=dict)  # column key -> value
    links: Mapped[dict] = mapped_column(JSON, default=dict)  # link kind -> id / value
    project_id: Mapped[str | None] = mapped_column(ForeignKey("projects.id"), index=True)
    department_id: Mapped[str | None] = mapped_column(String(36))
    status: Mapped[str] = mapped_column(String(10), default="Draft")  # Draft / Submitted / Approved / Rejected
    version_no: Mapped[int] = mapped_column(Integer, default=1)  # table version it was last saved under
    remarks: Mapped[str] = mapped_column(Text, default="")
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_by: Mapped[str | None] = mapped_column(String(36))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(String(36))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[str | None] = mapped_column(String(36))
    delete_reason: Mapped[str] = mapped_column(Text, default="")
    lock: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": lock}


class CustomTableFile(Identity, Base):
    __tablename__ = "custom_table_files"
    __table_args__ = (Index("ix_custom_files_row", "row_id"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    table_id: Mapped[str] = mapped_column(ForeignKey("custom_tables.id"))
    row_id: Mapped[str] = mapped_column(ForeignKey("custom_table_rows.id"))
    column_key: Mapped[str | None] = mapped_column(String(40))  # NULL = attached to the whole row
    file_name: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer, default=0)
    stored_bytes: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    scan_status: Mapped[str] = mapped_column(String(20), default="not_scanned")
    storage_path: Mapped[str | None] = mapped_column(String(400))
    content = None  # files live on disk (services/evidence_files), never in the database
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_by: Mapped[str | None] = mapped_column(String(36))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_by: Mapped[str | None] = mapped_column(String(36))


class CustomTableAudit(Identity, Base):
    """Append-only: the server's database role cannot change or delete these rows."""
    __tablename__ = "custom_table_audit"
    __table_args__ = (Index("ix_custom_audit_table", "table_id", "at"), Index("ix_custom_audit_row", "row_id"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    table_id: Mapped[str] = mapped_column(ForeignKey("custom_tables.id"))
    row_id: Mapped[str | None] = mapped_column(String(36))
    version_no: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    user_id: Mapped[str | None] = mapped_column(String(36))
    user_name: Mapped[str] = mapped_column(String(160), default="")
    user_role: Mapped[str] = mapped_column(String(300), default="")
    action: Mapped[str] = mapped_column(String(40))
    field: Mapped[str] = mapped_column(String(200), default="")
    old_value: Mapped[object | None] = mapped_column(JSON)
    new_value: Mapped[object | None] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(Text, default="")
