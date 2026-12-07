from datetime import datetime
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    String,
    UniqueConstraint,
    CheckConstraint,
    Text,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base, Identity, Tracked, utcnow


class User(Tracked, Base):
    __tablename__ = "users"
    email: Mapped[str | None] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str] = mapped_column(Text)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    employee_id: Mapped[str | None] = mapped_column(
        ForeignKey("employees.id"), unique=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    display_unit: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    show_dashboard: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    show_reports: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # Super Admin (software owner level): every permission everywhere, plus the
    # Branding tab. The built-in owner "Ayansh" exists on every installation
    # (services/owner.py); only a Super Admin can create, change or remove one.
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    # The built-in software owner (its login ID can be changed, so it is marked here).
    is_owner: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
    grants: Mapped[list["UserRole"]] = relationship(lazy="selectin")


class Role(Identity, Base):
    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("organization_id", "name", name="uq_roles_organization_name"),)
    name: Mapped[str] = mapped_column(String(80))
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    permissions: Mapped[list["RolePermission"]] = relationship(lazy="selectin")


class Permission(Identity, Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), unique=True)


class RolePermission(Base):
    __tablename__ = "role_permissions"
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"), primary_key=True)
    permission_id: Mapped[str] = mapped_column(
        ForeignKey("permissions.id"), primary_key=True
    )
    permission: Mapped[Permission] = relationship(lazy="joined")


class UserRole(Identity, Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "role_id"),
        CheckConstraint("scope in ('self','reports','department','organization')"),
    )
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id"))
    scope: Mapped[str] = mapped_column(String(20))
    role: Mapped[Role] = relationship(lazy="joined")


class AuthSession(Identity, Base):
    __tablename__ = "auth_sessions"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    # A Super Admin support session acting as this user (see SupportSession).
    support_session_id: Mapped[str | None] = mapped_column(String(36))


class RefreshToken(Identity, Base):
    __tablename__ = "refresh_tokens"
    session_id: Mapped[str] = mapped_column(ForeignKey("auth_sessions.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class PasswordReset(Identity, Base):
    __tablename__ = "password_resets"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class LoginAttempt(Identity, Base):
    __tablename__ = "login_attempts"
    key: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
