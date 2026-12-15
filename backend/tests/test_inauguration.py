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


def test_inauguration_voice_settings_do_not_rearm_or_complete_ceremony(admin):
    me = admin.get('/api/v1/auth/me').json()['data']
    assert admin.put(FLOW, json={'user_id':me['id']}).status_code == 200
    settings = {'mode':'recording', 'voice':'', 'message':'Thank you, {name}. Welcome to the portal.', 'audio':'data:audio/mpeg;base64,SUQz'}
    saved = admin.put(FLOW + '/voice', json=settings)
    assert saved.status_code == 200, saved.text
    state = admin.get(FLOW).json()['data']
    assert state['inaugurated_at'] is None
    assert state['voice_settings'] == settings
    assert admin.get('/api/v1/auth/me').json()['data']['inauguration_voice'] == settings
    invalid = admin.put(FLOW + '/voice', json={**settings, 'audio':'data:text/html;base64,SGk='})
    assert invalid.status_code == 422
    assert admin.get(FLOW).json()['data']['inaugurated_at'] is None
    assert admin.post('/api/v1/auth/inaugurated').status_code == 200
    assert admin.get('/api/v1/auth/me').json()['data']['inauguration_voice'] is None
