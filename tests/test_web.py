import re

from fastapi.testclient import TestClient

from app.main import app


def _csrf(client: TestClient) -> str:
    page = client.get("/login")
    match = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert match
    return match.group(1)


def test_login_and_dashboard(admin):
    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": "admin", "password": "password", "csrf_token": _csrf(client)},
            follow_redirects=False,
        )
        assert response.status_code == 303
        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200
        assert "Libro mastro" in dashboard.text


def test_login_rejects_missing_csrf(admin):
    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": "admin", "password": "password"},
            follow_redirects=False,
        )
    assert response.status_code == 422


def test_security_headers_are_present():
    with TestClient(app) as client:
        response = client.get("/login")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "SAMEORIGIN"
    assert "default-src 'self'" in response.headers["content-security-policy"]


def test_pwa_manifest_is_local():
    with TestClient(app) as client:
        response = client.get("/static/manifest.webmanifest")
        assert response.status_code == 200
        assert "Mastro Territori" in response.text


def test_login_is_rate_limited():
    with TestClient(app) as client:
        for _ in range(5):
            response = client.post(
                "/login",
                data={
                    "username": "missing-rate-limit-user",
                    "password": "wrong-password",
                    "csrf_token": _csrf(client),
                },
            )
            assert response.status_code == 401
        blocked = client.post(
            "/login",
            data={
                "username": "missing-rate-limit-user",
                "password": "wrong-password",
                "csrf_token": _csrf(client),
            },
        )
        assert blocked.status_code == 429
