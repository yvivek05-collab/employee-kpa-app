from datetime import date, datetime
from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    CheckConstraint,
    Integer,
    JSON,
    Text,
    Index,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, Tracked, Identity, utcnow


class Organization(Tracked, Base):
    __tablename__ = "organizations"
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    timezone: Mapped[str] = mapped_column(String(80), default="Asia/Kolkata")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # SaaS company settings, managed only by the platform Super Admin.
    # is_active stays the switch every request checks; status explains it.
    status: Mapped[str] = mapped_column(String(20), default="Active", server_default="Active")
    plan: Mapped[str] = mapped_column(String(20), default="Premium", server_default="Premium")
    subscription_start: Mapped[date | None] = mapped_column(Date)
    subscription_end: Mapped[date | None] = mapped_column(Date)
    renewal_status: Mapped[str] = mapped_column(String(20), default="Manual", server_default="Manual")
    grace_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    user_limit: Mapped[int | None] = mapped_column(Integer)  # NULL = unlimited
    storage_quota_mb: Mapped[int | None] = mapped_column(Integer)  # NULL = unlimited
    modules: Mapped[dict | None] = mapped_column(JSON)  # NULL = every module enabled
    admin_permissions: Mapped[dict | None] = mapped_column(JSON)  # NULL = every control allowed
    white_label: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Storage: Super Admin may block new uploads; alerts at these usage percentages
    # (NULL = 80, 90, 100); storage_alert_level = highest level already notified.
    storage_blocked: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    storage_alert_levels: Mapped[list | None] = mapped_column(JSON)
    storage_alert_level: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Evidence formats the Super Admin permits this company (NULL = every supported format).
    evidence_formats: Mapped[list | None] = mapped_column(JSON)
    # Branding changes by the Company Admin wait for Super Admin approval when on.
    branding_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    # Evidence backups: {link_hours, retention_days, password_required} (NULL = defaults).
    backup_settings: Mapped[dict | None] = mapped_column(JSON)
    # Audit archive (Super Admin): entries before this moment were downloaded and are
    # hidden from the audit screens. Nothing is deleted, so the sealed chain stays intact.
    audit_archived_before: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}
    __table_args__ = (
        CheckConstraint("status in ('Active','Suspended','Archived')", name="ck_organizations_status"),
        CheckConstraint("plan in ('Basic','Standard','Premium')", name="ck_organizations_plan"),
        CheckConstraint("user_limit IS NULL OR user_limit >= 0", name="ck_organizations_user_limit"),
        CheckConstraint("storage_quota_mb IS NULL OR storage_quota_mb >= 0", name="ck_organizations_storage"),
    )


class Notification(Identity, Base):
    """In-app notice for the platform Super Admin (organization_id NULL means platform-wide
    inbox) or for one company's administrators."""
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_org_time", "organization_id", "created_at"),)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    audience: Mapped[str] = mapped_column(String(20))  # 'platform' | 'company_admin'
    kind: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrganizationNode(Tracked, Base):
    __tablename__ = "organization_nodes"
    __table_args__ = (
        UniqueConstraint("organization_id", "kind", "code"),
        CheckConstraint(
            "kind in ('plant','department','section','designation','grade','location')"
        ),
    )
    organization_id: Mapped[str] = mapped_column(
        ForeignKey("organizations.id"), index=True
    )
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    kind: Mapped[str] = mapped_column(String(30))
    code: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(160))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}


class Employee(Tracked, Base):
    __tablename__ = "employees"
    __table_args__ = (
        UniqueConstraint("organization_id", "employee_number"),
        UniqueConstraint(
            "organization_id", "plant_employee_id", name="uq_employee_local_plant_id"
        ),
        CheckConstraint(
            "status in ('Active','Inactive','Transferred','Retired','Separated')"
        ),
        Index("ix_employee_org_department", "organization_id", "department_id"),
    )
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    employee_number: Mapped[str] = mapped_column(String(40))
    employee_type: Mapped[str] = mapped_column(String(24), default="Regular Employee", server_default="Regular Employee")
    designation_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plant_employee_id: Mapped[str | None] = mapped_column(String(40))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by: Mapped[str | None] = mapped_column(String(36))
    full_name: Mapped[str | None] = mapped_column(String(160), index=True)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    mobile: Mapped[str | None] = mapped_column(String(30))
    plant_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    department_id: Mapped[str | None] = mapped_column(
        ForeignKey("organization_nodes.id")
    )
    section_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    designation_id: Mapped[str | None] = mapped_column(
        ForeignKey("organization_nodes.id")
    )
    grade_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    location_id: Mapped[str | None] = mapped_column(ForeignKey("organization_nodes.id"))
    reporting_officer_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    reviewing_officer_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    hr_representative_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    date_of_joining: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="Active")
    version: Mapped[int] = mapped_column(Integer, default=1)
    __mapper_args__ = {"version_id_col": version}
    history: Mapped[list["AssignmentHistory"]] = relationship(
        back_populates="employee", foreign_keys="AssignmentHistory.employee_id"
    )


class AssignmentHistory(Identity, Base):
    __tablename__ = "employee_assignment_history"
    __table_args__ = (
        CheckConstraint("effective_to IS NULL OR effective_to >= effective_from"),
        Index("ix_history_employee_date", "employee_id", "effective_from"),
        Index(
            "uq_current_employee_assignment",
            "employee_id",
            unique=True,
            postgresql_where=text("effective_to IS NULL"),
            sqlite_where=text("effective_to IS NULL"),
        ),
    )
    employee_id: Mapped[str] = mapped_column(ForeignKey("employees.id"))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    assignment: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(Text)
    changed_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    employee: Mapped[Employee] = relationship(
        back_populates="history", foreign_keys=[employee_id]
    )


class AuditLog(Identity, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_org_time", "organization_id", "created_at"),
                      Index("ix_audit_chain", "organization_id", "chain_seq", unique=True))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(36))
    old_value: Mapped[dict | None] = mapped_column(JSON)
    new_value: Mapped[dict | None] = mapped_column(JSON)
    request_id: Mapped[str] = mapped_column(String(36))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    # Tamper evidence (services/audit_chain.py): row_hash fingerprints the row when it is
    # written; the sealer links rows per company (chain_seq, chain_hash = sha256(prev + row)).
    row_hash: Mapped[str | None] = mapped_column(String(64))
    chain_seq: Mapped[int | None] = mapped_column(Integer)
    chain_hash: Mapped[str | None] = mapped_column(String(64))
    sealed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the action was done by the platform Super Admin in a support session.
    support_session_id: Mapped[str | None] = mapped_column(String(36))


class SupportSession(Identity, Base):
    """Super Admin support access to a company account, only with logged consent.
    Requested -> Approved (by the Company Admin, or consent attested with a reference)
    -> Active -> Ended / Expired; or Denied / Cancelled."""
    __tablename__ = "support_sessions"
    __table_args__ = (Index("ix_support_org_time", "organization_id", "requested_at"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    super_admin_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    target_user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text)
    consent_method: Mapped[str] = mapped_column(String(20))  # company_admin | attested
    consent_reference: Mapped[str | None] = mapped_column(String(300))
    consent_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(20), default="Requested")
    decision_remarks: Mapped[str | None] = mapped_column(Text)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    auth_session_id: Mapped[str | None] = mapped_column(String(36))


class BackupJob(Identity, Base):
    """An evidence backup (ZIP) generated in the background (services/backups.py)."""
    __tablename__ = "backup_jobs"
    __table_args__ = (Index("ix_backup_org_time", "organization_id", "created_at"),)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20))  # employee | kpa
    filters: Mapped[dict] = mapped_column(JSON)
    options: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="Queued")  # Queued Running Ready Failed Expired Deleted
    total_files: Mapped[int] = mapped_column(Integer, default=0)
    done_files: Mapped[int] = mapped_column(Integer, default=0)
    failed_files: Mapped[int] = mapped_column(Integer, default=0)
    estimated_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    file_path: Mapped[str | None] = mapped_column(String(300))
    encrypted: Mapped[bool] = mapped_column(Boolean, default=False)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # download link ends
    delete_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # retention ends
    downloads: Mapped[int] = mapped_column(Integer, default=0)
