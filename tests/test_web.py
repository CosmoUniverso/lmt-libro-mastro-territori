from fastapi.testclient import TestClient

from app.main import app


def test_login_and_dashboard(admin):
    with TestClient(app) as client:
        response = client.post(
            "/login",
            data={"username": "admin", "password": "password"},
            follow_redirects=False,
        )
        assert response.status_code == 303
        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200
        assert "Libro mastro" in dashboard.text


def test_pwa_manifest_is_local():
    with TestClient(app) as client:
        response = client.get("/static/manifest.webmanifest")
        assert response.status_code == 200
        assert "Mastro Territori" in response.text
