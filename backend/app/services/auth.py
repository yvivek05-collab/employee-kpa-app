import secrets
import smtplib
from email.message import EmailMessage
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select, func, update, delete
from app.models import (
    User,
    Employee,
    AuthSession,
    RefreshToken,
    PasswordReset,
    LoginAttempt,
    AuditLog,
    Organization,
)
from app.core.config import settings
from app.core.security import (
    access_token,
    digest,
    check_password,
    hash_password,
    aware,
    DUMMY_HASH,
)
from app.db.base import utcnow
from app.services.audit import record


def throttle(db, key, limit):
    cutoff = utcnow() - timedelta(minutes=settings().lock_minutes)
    count = db.scalar(
        select(func.count())
        .select_from(LoginAttempt)
        .where(LoginAttempt.key == digest(key), LoginAttempt.created_at > cutoff)
    )
    if count >= limit:
        raise HTTPException(429, "Too many attempts. Please try again later")
    attempt = LoginAttempt(key=digest(key))
    db.add(attempt)
    db.commit()
    return attempt


def new_refresh(db, session):
    raw = secrets.token_urlsafe(48)
    db.add(RefreshToken(session_id=session.id, digest=digest(raw)))
    return raw


CAPTCHA_AFTER = 3  # failed attempts for one login ID before the security check is required


def tv_only(user):
    """The dedicated, unprivileged display account; never exempt a privileged user."""
    return bool(user and (user.email or '').casefold() in ('tv', 'digital') and user.display_unit
                and not user.is_super_admin and not user.grants and not user.employee_id)


def failures(db, key):
    cutoff = utcnow() - timedelta(minutes=settings().lock_minutes)
    return db.scalar(select(func.count()).select_from(LoginAttempt).where(
        LoginAttempt.key == digest(key), LoginAttempt.created_at > cutoff)) or 0


def resolve_user(db, data, identifier, admin_alias):
    """Account for a login ID: username / email first, then an unambiguous Personal Number."""
    user = db.scalar(select(User).where(User.email == identifier))
    if not user and not admin_alias:
        # Employee numbers are organization-scoped; only an unambiguous number may sign in.
        query = (
            select(User)
            .join(Employee, User.employee_id == Employee.id)
            .where(Employee.employee_number == data.identifier)
        )
        if getattr(data, "company", None):
            query = query.join(Organization, Organization.id == Employee.organization_id).where(
                func.lower(Organization.code) == data.company.strip().lower())
        matches = db.scalars(query.limit(2)).all()
        if len(matches) > 1:
            raise HTTPException(409, "This login ID is used in more than one company. Enter your Company Code.")
        user = matches[0] if len(matches) == 1 else None
    return user


def normalised(data):
    identifier = data.identifier.lower()
    # Resolve the configured alias before throttling so both names share a limit.
    admin_alias = identifier == "admin" and bool(settings().admin_login_email)
    if admin_alias:
        identifier = settings().admin_login_email.lower()
    return identifier, admin_alias


def usable(db, request, user, employee_ok):
    """Refuse inactive accounts and blocked companies (after the secret was checked)."""
    if not user.is_super_admin:
        from app.services.tenancy import company_block_reason
        reason = company_block_reason(db.get(Organization, user.organization_id))
        if reason:
            record(db, request, user, "auth.login_blocked_company", user, new={"reason": reason})
            db.commit()
            raise HTTPException(403, reason)


def start_session(db, request, user, identifier, ip_attempt, how="password"):
    db.execute(
        delete(LoginAttempt).where(LoginAttempt.key == digest("login:" + identifier))
    )
    # Only failures count toward the shared IP limit, so many staff signing in
    # from one office network (NAT) are not locked out by successful logins.
    db.execute(delete(LoginAttempt).where(LoginAttempt.id == ip_attempt.id))
    session = AuthSession(
        user_id=user.id,
        expires_at=utcnow() + timedelta(days=settings().refresh_token_expire_days),
    )
    db.add(session)
    db.flush()
    raw = new_refresh(db, session)
    record(db, request, user, "auth.login", session, new={"method": how})
    return {
        "access_token": access_token(user.id, session.id),
        "token_type": "bearer",
    }, raw


def login(db, request, data):
    identifier, admin_alias = normalised(data)
    earlier = failures(db, "login:" + identifier)
    throttle(db, "login:" + identifier, settings().failed_login_limit)  # lockout comes first
    ip_attempt = throttle(db, "ip:" + (request.client.host if request.client else ""), 100)
    # Verify a supplied challenge on every attempt. Existing API clients may omit it
    # until the normal failed-attempt threshold requires the security check.
    token = getattr(data, "captcha_token", None)
    answer = getattr(data, "captcha_answer", None)
    user = resolve_user(db, data, identifier, admin_alias)
    captcha_exempt_tv = tv_only(user) and (user.email or '').casefold() == 'tv'
    if not captcha_exempt_tv and (earlier >= CAPTCHA_AFTER or token or answer):
        from app.services import captcha
        captcha.verify(db, token, answer)
    valid = check_password(data.password, user.password_hash if user else DUMMY_HASH)
    employee = db.get(Employee, user.employee_id) if user and user.employee_id else None
    if (
        not valid
        or not user
        or not user.is_active
        or (employee and employee.status not in ("Active", "Transferred"))
    ):
        if user:
            record(db, request, user, "auth.login_failed", user)
            db.commit()
        if failures(db, "login:" + identifier) >= CAPTCHA_AFTER:
            raise HTTPException(401, "Invalid credentials or unavailable account. Complete the security check to try again.")
        raise HTTPException(401, "Invalid credentials or unavailable account")
    usable(db, request, user, True)
    return start_session(db, request, user, identifier, ip_attempt)


def request_otp(db, request, data):
    """Email a one-time sign-in code (only when a mail server is configured)."""
    cfg = settings()
    if not cfg.smtp_host:
        raise HTTPException(503, "One-time code sign-in is not available: no mail server is configured. Sign in with your password.")
    identifier, admin_alias = normalised(data)
    throttle(db, "otp:" + identifier, 3)
    user = resolve_user(db, data, identifier, admin_alias)
    if not user or not user.is_active or not user.email or "@" not in user.email:
        return  # same answer either way: no account information is revealed
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.add(PasswordReset(user_id=user.id, digest=digest(f"otp:{user.id}:{code}"), expires_at=utcnow() + timedelta(minutes=10)))
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = cfg.smtp_from, user.email, "Your sign-in code"
    message.set_content(f"Your one-time sign-in code is {code}. It is valid for 10 minutes.\nIf you did not ask for it, ignore this email.")
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if cfg.smtp_username:
                smtp.login(cfg.smtp_username, cfg.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(503, "The sign-in code could not be sent. Try again later or sign in with your password.")
    record(db, request, user, "auth.otp_requested", user)


def verify_otp(db, request, data):
    identifier, admin_alias = normalised(data)
    throttle(db, "login:" + identifier, settings().failed_login_limit)
    ip_attempt = throttle(db, "ip:" + (request.client.host if request.client else ""), 100)
    user = resolve_user(db, data, identifier, admin_alias)
    entry = db.scalar(select(PasswordReset).where(
        PasswordReset.digest == digest(f"otp:{user.id}:{data.code}") if user else False).with_for_update()) if user else None
    employee = db.get(Employee, user.employee_id) if user and user.employee_id else None
    if not entry or entry.used or aware(entry.expires_at) <= utcnow() or not user.is_active or (employee and employee.status not in ("Active", "Transferred")):
        if user:
            record(db, request, user, "auth.otp_failed", user)
            db.commit()
        raise HTTPException(401, "The code is wrong or has expired")
    entry.used = True
    usable(db, request, user, True)
    return start_session(db, request, user, identifier, ip_attempt, how="otp")

def refresh(db, request, raw):
    token = db.scalar(
        select(RefreshToken).where(RefreshToken.digest == digest(raw)).with_for_update()
    )
    if not token:
        raise HTTPException(401, "Session expired")
    session = db.scalar(
        select(AuthSession).where(AuthSession.id == token.session_id).with_for_update()
    )
    if token.used:
        session.revoked = True
        db.commit()
        raise HTTPException(401, "Refresh token reuse detected. Sign in again")
    if (
        session.revoked
        or aware(session.expires_at) <= utcnow()
        or aware(session.last_seen_at)
        + timedelta(minutes=settings().session_idle_minutes)
        <= utcnow()
    ):
        raise HTTPException(401, "Session expired")
    user = db.get(User, session.user_id)
    employee = db.get(Employee, user.employee_id) if user.employee_id else None
    if (
        not user.is_active
        or (not user.is_super_admin and not db.get(Organization, user.organization_id).is_active)
        or (employee and employee.status not in ("Active", "Transferred"))
    ):
        raise HTTPException(401, "Account unavailable")
    token.used = True
    session.last_seen_at = utcnow()
    raw = new_refresh(db, session)
    record(db, request, user, "auth.refresh", session)
    return {
        "access_token": access_token(user.id, session.id),
        "token_type": "bearer",
    }, raw


def revoke_all(db, user):
    db.execute(
        update(AuthSession).where(AuthSession.user_id == user.id).values(revoked=True)
    )


def forgot(db, request, email):
    throttle(db, "reset:" + str(email).lower(), 3)
    throttle(db, "reset-ip:" + (request.client.host if request.client else ""), 20)
    cfg = settings()
    if not cfg.smtp_host:
        raise HTTPException(
            503, "Password reset email is not configured. Contact your administrator"
        )
    user = db.scalar(
        select(User).where(User.email == str(email).lower(), User.is_active.is_(True))
    )
    if not user:
        return
    raw = secrets.token_urlsafe(48)
    db.add(
        PasswordReset(
            user_id=user.id,
            digest=digest(raw),
            expires_at=utcnow() + timedelta(minutes=30),
        )
    )
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = (
        cfg.smtp_from,
        user.email,
        "Reset your KPA password",
    )
    message.set_content(
        f"Reset your password within 30 minutes: {cfg.frontend_url}/reset-password#token={raw}\nIf you did not request this, ignore this email."
    )
    try:
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=10) as smtp:
            smtp.starttls()
            if cfg.smtp_username:
                smtp.login(cfg.smtp_username, cfg.smtp_password)
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise HTTPException(503, "Password reset email is temporarily unavailable")
    record(db, request, user, "auth.reset_requested", user)


def reset(db, request, token, password):
    entry = db.scalar(
        select(PasswordReset)
        .where(PasswordReset.digest == digest(token))
        .with_for_update()
    )
    if not entry or entry.used or aware(entry.expires_at) <= utcnow():
        raise HTTPException(400, "Reset link is invalid or expired")
    user = db.get(User, entry.user_id)
    user.password_hash = hash_password(password)
    user.must_change_password = False
    db.execute(
        update(PasswordReset).where(PasswordReset.user_id == user.id).values(used=True)
    )
    revoke_all(db, user)
    record(db, request, user, "auth.password_reset", user)
