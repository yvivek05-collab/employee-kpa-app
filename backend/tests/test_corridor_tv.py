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
    assert client.put('/api/v1/monitoring/admin/corridor-tv', json={'previous': [], 'pages': []}).status_code == 403
    assert client.get('/api/v1/monitoring/projects').status_code == 403
