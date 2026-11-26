from fastapi.encoders import jsonable_encoder
from app.db.base import utcnow
from app.models import AuditLog


def add(db, request, organization_id, user_id, action, entity_type, entity_id, old=None, new=None):
    """Write one audit row with its fingerprint (see services/audit_chain.py)."""
    from app.services.audit_chain import row_hash
    row = AuditLog(
        organization_id=organization_id,
        user_id=user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_value=jsonable_encoder(old),
        new_value=jsonable_encoder(new),
        request_id=request.state.request_id,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent", "")[:500],
        created_at=utcnow(),
        support_session_id=getattr(request.state, "support_session_id", None),
    )
    row.row_hash = row_hash(row)
    db.add(row)
    return row


def record(db, request, user, action, entity, old=None, new=None):
    return add(db, request, user.organization_id, user.id, action, type(entity).__name__, entity.id, old, new)
