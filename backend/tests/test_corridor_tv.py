def test_corridor_tv_playlist(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    visibility = "/api/v1/performance/workflow/security/accounts/" + admin.get("/api/v1/auth/me").json()["data"]["id"] + "/page-visibility"
    assert admin.get(path).is_success
    assert admin.put(visibility, json={"show_dashboard": True, "show_reports": True, "display_unit": True}).is_success
    pages = [{"title": "Weekly progress", "text": "Civil works update"},
             {"title": "Notice", "text": "Review at 10 AM"}]
    assert admin.get(path).json()["data"] == []
    assert admin.put(path, json={"previous": [], "pages": pages}).is_success
    assert admin.get(path).json()["data"] == pages
    assert admin.put(path, json={"previous": [], "pages": []}).status_code == 409
    assert admin.put(path, json={"previous": pages, "pages": pages[::-1]}).is_success
    assert admin.get(path).json()["data"] == pages[::-1]
    assert admin.put(path, json={"previous": pages[::-1], "pages": []}).is_success


def test_display_character_selection(admin):
    path = "/api/v1/monitoring/admin/corridor-tv/character"
    assert admin.get(path).json()["data"] == {"character": None, "greeting": ""}
    assert admin.put(path, json={"character":"engineer", "greeting":"Happy Diwali!"}).status_code == 200
    assert admin.get(path).json()["data"] == {"character":"engineer", "greeting":"Happy Diwali!"}
    for character in ("engineer-woman", "lion"):
        assert admin.put(path, json={"character":character, "greeting":"Happy New Year!"}).status_code == 200
        assert admin.get(path).json()["data"]["character"] == character
    assert admin.put(path, json={"character":"unknown", "greeting":"Hello"}).status_code == 422
    assert admin.put(path, json={"character":"robot", "greeting":"  "}).status_code == 422
    assert admin.put(path, json={"character":None, "greeting":""}).status_code == 200


def test_display_sound_upload_and_remove(admin, monkeypatch, tmp_path):
    from app.api.v1 import monitoring
    monkeypatch.setattr(monitoring, "display_audio_path", lambda org: tmp_path / str(org) / "sound.mp3")
    path = "/api/v1/monitoring/admin/corridor-tv/audio"
    assert admin.get(path).status_code == 204
    assert admin.put(path, content=b"not an mp3").status_code == 422
    sound = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * (21 * 1024 * 1024)
    assert admin.put(path, content=sound, headers={"content-type":"audio/mpeg"}).status_code == 200
    response = admin.get(path)
    assert response.status_code == 200 and response.content == sound
    assert response.headers["content-type"].startswith("audio/mpeg")
    wav = b"RIFF\x04\x00\x00\x00WAVE" + b"test"
    assert admin.put(path, content=wav, headers={"content-type":"audio/wav"}).status_code == 200
    response = admin.get(path)
    assert response.status_code == 200 and response.content == wav
    assert response.headers["content-type"].startswith("audio/wav")
    assert admin.delete(path).status_code == 200
    assert admin.get(path).status_code == 204


def test_holiday_cards_survive_playlist_save(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    pages = [{"title":"New Year", "text":"Happy New Year", "holiday":"new-year", "inSlideshow":True},
             {"title":"Diwali", "text":"Happy Diwali", "holiday":"diwali", "eventDate":"2026-11-08", "inSlideshow":True}]
    assert admin.put(path, json={"previous":[], "pages":pages}).status_code == 200
    assert admin.get(path).json()["data"] == pages
    assert admin.put(path, json={"previous":pages, "pages":[{**pages[0], "holiday":"unknown"}]}).status_code == 422


def test_delay_reason_required_only_when_expected_finish_is_later():
    from datetime import date
    import pytest
    from fastapi import HTTPException
    from app.api.v1.monitoring import require_delay_reason

    scheduled = date(2026, 12, 1)
    require_delay_reason(scheduled, scheduled, "")
    require_delay_reason(scheduled, date(2026, 12, 2), "Delivery delayed")
    with pytest.raises(HTTPException) as exc:
        require_delay_reason(scheduled, date(2026, 12, 2), "  ")
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException):
        require_delay_reason(scheduled, date(2026, 12, 2), "[formatted-reason]<p><br></p>")
    require_delay_reason(scheduled, date(2026, 12, 2), "[formatted-reason]<p><b>Delivery delayed</b></p>")


def test_formatted_delay_reason_is_readable_in_reports():
    from app.services.delay_reason import plain_delay_reason
    assert plain_delay_reason("[formatted-reason]<p><b>Delayed</b><br>Delivery</p><script>bad()</script>") == "Delayed\nDelivery"
    assert plain_delay_reason("Legacy plain text") == "Legacy plain text"


def test_project_fields_allow_long_delay_and_scope():
    from app.api.v1.monitoring import ProjectIn, ProgressIn
    from datetime import date
    project = ProjectIn(name="Long project", description="scope " * 1000, delay_reason="reason " * 1000)
    assert len(project.description) > 4000 and len(project.delay_reason) > 500
    assert len(ProgressIn(pct=0, on=date(2026, 1, 1), delay_reason="reason " * 1000).delay_reason) > 500


def test_tv_account_is_captcha_exempt_and_read_only(client, db):
    from sqlalchemy import select
    from app.core.security import hasher
    from app.models import Organization, User

    org = db.scalar(select(Organization))
    user = User(email="tv", full_name="TV Display", organization_id=org.id,
                password_hash=hasher.hash("1234"), display_unit=True)
    db.add(user)
    db.commit()
    for _ in range(3):
        assert client.post('/api/v1/auth/login', json={'identifier': 'TV', 'password': 'wrong'}).status_code == 401
    response = client.post('/api/v1/auth/login', json={'identifier': 'TV', 'password': '1234'})
    assert response.status_code == 200, response.text
    client.headers['Authorization'] = 'Bearer ' + response.json()['data']['access_token']
    assert client.get('/api/v1/auth/me').json()['data']['tv_only'] is True
    assert client.get('/api/v1/monitoring/admin/corridor-tv').status_code == 200
    assert client.get('/api/v1/monitoring/admin/corridor-tv/character').status_code == 200
    assert client.put('/api/v1/monitoring/admin/corridor-tv/character', json={'character':'engineer','greeting':'Hello'}).status_code == 403
    assert client.get('/api/v1/monitoring/admin/corridor-tv/audio').status_code == 204
    assert client.put('/api/v1/monitoring/admin/corridor-tv/audio', content=b'ID3').status_code == 403
    assert client.put('/api/v1/monitoring/admin/corridor-tv', json={'previous': [], 'pages': []}).status_code == 403
    assert client.get('/api/v1/monitoring/projects').status_code == 403


def test_digital_account_has_read_only_live_display_access(client, db, monkeypatch):
    from sqlalchemy import select
    from app.core.security import hasher
    from app.models import Organization, User

    org = db.scalar(select(Organization))
    user = User(email="digital", full_name="Digital Display", organization_id=org.id,
                password_hash=hasher.hash("1234"), display_unit=True)
    db.add(user)
    db.commit()
    response = client.post('/api/v1/auth/login', json={'identifier': 'Digital', 'password': '1234'})
    assert response.status_code == 200
    client.headers['Authorization'] = 'Bearer ' + response.json()['data']['access_token']
    assert client.get('/api/v1/auth/me').json()['data']['tv_only'] is True
    assert client.get('/api/v1/monitoring/admin/corridor-tv').status_code == 200
    from app.api.v1 import monitoring_planning
    monkeypatch.setattr(monitoring_planning, "_progress_summary", lambda fy, access, db: {"all_projects": access.all_projects, "organization_id": access.user.organization_id})
    display = client.get('/api/v1/monitoring/display-unit/progress')
    assert display.status_code == 200
    assert display.json() == {"all_projects": True, "organization_id": org.id}
    assert client.put('/api/v1/monitoring/admin/corridor-tv', json={'previous': [], 'pages': []}).status_code == 403
    assert client.get('/api/v1/monitoring/projects').status_code == 403


def test_corridor_cards_can_move_in_and_out_without_losing_content(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    legacy = {"title":"Existing", "text":"Still included"}
    card = {"title":"Birthday", "text":"Best wishes", "birthday":True, "inSlideshow":False}
    assert admin.put(path, json={"previous":[], "pages":[legacy, card]}).status_code == 200
    saved = admin.get(path).json()["data"]
    assert saved == [legacy, card]
    included = {**card, "inSlideshow":True}
    assert admin.put(path, json={"previous":saved, "pages":[legacy, included]}).status_code == 200
    saved = admin.get(path).json()["data"]
    assert saved == [legacy, included]
    assert admin.put(path, json={"previous":saved, "pages":[legacy, card]}).status_code == 200
    assert admin.get(path).json()["data"] == [legacy, card]


def test_portrait_adjustment_is_saved_and_validated(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    card = {"title":"Retirement", "text":"Best wishes", "retirement":True,
            "portrait":"data:image/jpeg;base64,YQ==", "portraitX":70, "portraitY":45, "portraitZoom":1.5, "designation":"General Manager"}
    assert admin.put(path, json={"previous":[], "pages":[card]}).status_code == 200
    assert admin.get(path).json()["data"] == [card]
    assert admin.put(path, json={"previous":[card], "pages":[{**card, "portraitZoom":10}]}).status_code == 422


def test_transparent_png_retirement_portrait_is_supported(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    card = {"title":"Retirement", "text":"Best wishes", "retirement":True,
            "template":2, "portrait":"data:image/png;base64,YQ=="}
    assert admin.put(path, json={"previous":[], "pages":[card]}).status_code == 200
    assert admin.get(path).json()["data"] == [card]


def test_inauguration_card_retains_editable_content(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    card = {"title": "TS-2 Project", "text": "Please join us", "inauguration": True,
            "eventDate": "18 December", "eventTime": "11:00 AM", "inauguratedBy": "Honourable DIC",
            "eventDepartment": "Projects", "projectPhotos": [None, None, None], "inSlideshow": True}
    assert admin.put(path, json={"previous": [], "pages": [card]}).status_code == 200
    assert admin.get(path).json()["data"] == [card]


def test_safety_card_requires_a_valid_lti_date_when_added(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    draft = {"title":"Safety", "text":"Safety is everyone’s responsibility", "safety":True, "inSlideshow":False}
    assert admin.put(path, json={"previous":[], "pages":[draft]}).status_code == 200
    assert admin.put(path, json={"previous":[draft], "pages":[{**draft, "inSlideshow":True}]}).status_code == 422
    assert admin.put(path, json={"previous":[draft], "pages":[{**draft, "lastLti":"2024-02-30"}]}).status_code == 422
    ready = {**draft, "inSlideshow":True, "lastLti":"2023-08-04"}
    assert admin.put(path, json={"previous":[draft], "pages":[ready]}).status_code == 200
    assert admin.get(path).json()["data"] == [ready]
