def test_plant_window_settings_are_disabled_by_default_and_saved(admin):
    path = "/api/v1/monitoring/settings"
    settings = admin.get(path).json()["data"]
    fields = ("plant_contracts_enabled", "plant_dpr_enabled", "plant_scurve_enabled")
    assert all(settings[name] is False for name in fields)
    settings.update({name: True for name in fields})
    response = admin.put(path, json=settings)
    assert response.status_code == 200, response.text
    saved = admin.get(path).json()["data"]
    assert all(saved[name] is True for name in fields)
