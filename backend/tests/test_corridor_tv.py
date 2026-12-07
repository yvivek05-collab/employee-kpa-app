def test_corridor_tv_playlist(admin):
    path = "/api/v1/monitoring/admin/corridor-tv"
    visibility = "/api/v1/performance/workflow/security/accounts/" + admin.get("/api/v1/auth/me").json()["data"]["id"] + "/page-visibility"
    assert admin.get(path).status_code == 403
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
