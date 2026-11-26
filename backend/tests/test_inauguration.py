from sqlalchemy import select
from app.models import User

FLOW = "/api/v1/performance/workflow/inauguration"


def test_admin_chooses_inaugurating_user_and_it_plays_once(admin, db):
    me = admin.get("/api/v1/auth/me").json()["data"]
    assert me["inaugurate"] is False
    status = admin.get(FLOW).json()["data"]
    assert status["user_id"] is None and status["accounts"]

    # Only the chosen user can record the inauguration.
    assert admin.post("/api/v1/auth/inaugurated").status_code == 403
    assert admin.put(FLOW, json={"user_id": "nobody"}).status_code == 422

    chosen = admin.put(FLOW, json={"user_id": me["id"]}).json()["data"]
    assert chosen["user_id"] == me["id"] and chosen["inaugurated_at"] is None
    assert admin.get("/api/v1/auth/me").json()["data"]["inaugurate"] is True

    done = admin.post("/api/v1/auth/inaugurated")
    assert done.status_code == 200, done.text
    assert admin.get("/api/v1/auth/me").json()["data"]["inaugurate"] is False
    assert admin.get(FLOW).json()["data"]["inaugurated_at"]

    # Saving the same user again re-arms it; clearing removes it.
    admin.put(FLOW, json={"user_id": me["id"]})
    assert admin.get("/api/v1/auth/me").json()["data"]["inaugurate"] is True
    admin.put(FLOW, json={"user_id": None})
    assert admin.get("/api/v1/auth/me").json()["data"]["inaugurate"] is False
    assert db.scalar(select(User).where(User.id == me["id"]))
