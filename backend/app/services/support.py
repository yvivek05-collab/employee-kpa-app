"""Super Admin support access to a company account, only with explicit logged consent.

Requested --(Company Admin approves in the app)--> Approved --start--> Active --> Ended/Expired
Requested --(Company Admin denies)--> Denied;  the Super Admin may cancel before it starts.
Consent can instead be "attested": recorded by the Super Admin with a reference (ticket,
email, letter) when the company has no Company Admin who can approve in the app.
Every action in a support session is written to the company's audit log with the support
session id; start and end (with times) are logged too.
"""
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy import select
from app.db.base import utcnow
from app.core.permissions import scopes
from app.core.security import aware
from app.models import SupportSession, User, Organization, AuthSession
from app.services.audit import add as audit_add
from app.services.tenancy import notify

APPROVAL_VALID_HOURS = 24
SESSION_MINUTES = 60


def _name(db, user_id):
    u = db.get(User, user_id) if user_id else None
    return u.full_name if u else None


def view(db, s):
    lapse(db, s)
    org = db.get(Organization, s.organization_id)
    target = db.get(User, s.target_user_id)
    return {"id": s.id, "company_id": s.organization_id, "company": org.name if org else "", "super_admin": _name(db, s.super_admin_id),
            "target_user": target.full_name if target else "", "target_login": target.email if target else None,
            "reason": s.reason, "consent_method": s.consent_method, "consent_reference": s.consent_reference,
            "consent_by": _name(db, s.consent_by), "status": s.status, "decision_remarks": s.decision_remarks,
            "requested_at": s.requested_at, "decided_at": s.decided_at, "valid_until": s.valid_until,
            "started_at": s.started_at, "ended_at": s.ended_at}


def lapse(db, s):
    """Mark approvals that were never used, and sessions that ran out, as Expired."""
    now = utcnow()
    if s.status == "Approved" and s.valid_until and aware(s.valid_until) < now:
        s.status = "Expired"
    if s.status == "Active" and s.auth_session_id:
        session = db.get(AuthSession, s.auth_session_id)
        if not session or session.revoked or aware(session.expires_at) <= now:
            s.status, s.ended_at = "Expired", s.ended_at or (aware(session.expires_at) if session else now)


def company_admins(db, organization_id):
    return [u for u in db.scalars(select(User).where(User.organization_id == organization_id, User.is_active.is_(True), User.is_super_admin.is_(False)))
            if "organization" in scopes(u, "admin.users")]


def create(db, request, super_user, organization_id, target_user_id, reason, consent_method, consent_reference):
    org = db.get(Organization, organization_id)
    target = db.get(User, target_user_id)
    if not org:
        raise HTTPException(404, "Company not found")
    if not target or target.organization_id != org.id or target.is_super_admin or not target.is_active:
        raise HTTPException(422, "Choose an active user of this company")
    if consent_method not in ("company_admin", "attested"):
        raise HTTPException(422, "Choose how consent is given")
    if consent_method == "attested" and len((consent_reference or "").strip()) < 5:
        raise HTTPException(422, "Give the consent reference (ticket number, email or letter) for consent obtained outside the app")
    if consent_method == "company_admin" and not company_admins(db, org.id):
        raise HTTPException(409, "This company has no active Company Admin to approve in the app. Record consent obtained outside the app instead.")
    s = SupportSession(organization_id=org.id, super_admin_id=super_user.id, target_user_id=target.id, reason=reason.strip(),
                       consent_method=consent_method, consent_reference=(consent_reference or "").strip() or None)
    if consent_method == "attested":
        s.status, s.consent_by, s.decided_at = "Approved", super_user.id, utcnow()
        s.valid_until = utcnow() + timedelta(hours=APPROVAL_VALID_HOURS)
    db.add(s)
    db.flush()
    audit_add(db, request, org.id, super_user.id, "support.access_requested", "SupportSession", s.id,
              new={"super_admin": super_user.full_name, "affected_user": target.full_name, "reason": s.reason,
                   "consent_method": consent_method, "consent_reference": s.consent_reference, "status": s.status})
    if consent_method == "company_admin":
        notify(db, org.id, "company_admin", "support_request", "Support access requested",
               f"The platform administrator ({super_user.full_name}) asks to sign in as {target.full_name}. Reason: {s.reason}. Approve or deny under Admin → Support Access.",
               once_per_day=False)
    return s


def decide(db, request, admin, key, approve, remarks):
    if getattr(request.state, "support_session_id", None):
        raise HTTPException(403, "Support access cannot be approved from a support session")
    s = db.get(SupportSession, key)
    if not s or s.organization_id != admin.organization_id:
        raise HTTPException(404, "Support request not found")
    if s.status != "Requested":
        raise HTTPException(409, f"This request is already {s.status.lower()}")
    if not approve and len((remarks or "").strip()) < 3:
        raise HTTPException(422, "Give a reason for denying the request")
    s.status = "Approved" if approve else "Denied"
    s.consent_by, s.decided_at, s.decision_remarks = admin.id, utcnow(), (remarks or "").strip() or None
    if approve:
        s.valid_until = utcnow() + timedelta(hours=APPROVAL_VALID_HOURS)
    db.flush()
    audit_add(db, request, s.organization_id, admin.id, "support.access_" + ("approved" if approve else "denied"), "SupportSession", s.id,
              new={"consent_by": admin.full_name, "remarks": s.decision_remarks, "valid_until": s.valid_until})
    org = db.get(Organization, s.organization_id)
    notify(db, None, "platform", "support_decision", "Support access " + ("approved" if approve else "denied"),
           f"{org.name}: {admin.full_name} {'approved' if approve else 'denied'} support access to {_name(db, s.target_user_id)}." +
           (f" Remarks: {s.decision_remarks}" if s.decision_remarks else ""), once_per_day=False)
    return s


def start(db, request, super_user, key):
    from app.services.auth import new_refresh
    from app.core.security import access_token
    s = db.get(SupportSession, key)
    if not s or s.super_admin_id != super_user.id:
        raise HTTPException(404, "Support session not found")
    lapse(db, s)
    if s.status != "Approved":
        raise HTTPException(409, f"Support access is {s.status.lower()}; it can start only after consent is given")
    target = db.get(User, s.target_user_id)
    if not target or not target.is_active:
        raise HTTPException(409, "The user is no longer active")
    session = AuthSession(user_id=target.id, expires_at=utcnow() + timedelta(minutes=SESSION_MINUTES), support_session_id=s.id)
    db.add(session)
    db.flush()
    s.status, s.started_at, s.auth_session_id = "Active", utcnow(), session.id
    raw = new_refresh(db, session)
    audit_add(db, request, s.organization_id, super_user.id, "support.session_started", "SupportSession", s.id,
              new={"super_admin": super_user.full_name, "affected_user": target.full_name, "reason": s.reason,
                   "consent_method": s.consent_method, "consent_by": _name(db, s.consent_by), "login_time": s.started_at})
    return {"access_token": access_token(target.id, session.id), "token_type": "bearer"}, raw


def end(db, request, session):
    s = db.get(SupportSession, session.support_session_id)
    session.revoked = True
    if s and s.status == "Active":
        s.status, s.ended_at = "Ended", utcnow()
        audit_add(db, request, s.organization_id, s.super_admin_id, "support.session_ended", "SupportSession", s.id,
                  new={"logout_time": s.ended_at, "affected_user": _name(db, s.target_user_id)})
    return s


def active_info(db, session):
    """Banner details for the support session in use, or None."""
    if not session or not session.support_session_id:
        return None
    s = db.get(SupportSession, session.support_session_id)
    if not s:
        return None
    return {"session_id": s.id, "super_admin": _name(db, s.super_admin_id), "started_at": s.started_at,
            "ends_at": session.expires_at, "reason": s.reason}
