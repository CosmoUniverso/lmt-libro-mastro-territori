import re
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Role, User
from app.security import generate_api_token, hash_password


def _viewer(db):
    role = db.scalar(select(Role).where(Role.name == "viewer"))
    user = User(username="viewer", password_hash=hash_password("password"), roles=[role])
    db.add(user)
    db.commit()
    return user


def test_generator_api_is_limited_to_admin_and_territory_department(db, api_token):
    viewer = _viewer(db)
    viewer_token = generate_api_token(db, viewer, "tests")
    with TestClient(app) as client:
        allowed = client.get(
            "/api/v1/generator/status",
            headers={"Authorization": f"Bearer {api_token}"},
        )
        denied = client.get(
            "/api/v1/generator/status",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
    assert allowed.status_code == 200
    assert denied.status_code == 403


def test_generator_web_section_is_hidden_and_forbidden_for_viewer(db):
    _viewer(db)
    with TestClient(app) as client:
        page = client.get("/login")
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        login = client.post(
            "/login",
            data={"username": "viewer", "password": "password", "csrf_token": token},
            follow_redirects=False,
        )
        assert login.status_code == 303
        dashboard = client.get("/dashboard")
        generator = client.get("/generator")
    assert dashboard.status_code == 200
    assert 'href="/generator"' not in dashboard.text
    assert generator.status_code == 403


def test_territory_address_detail_is_private(db):
    viewer = _viewer(db)
    viewer_token = generate_api_token(db, viewer, "territory-detail")
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/territories/not-existing",
            headers={"Authorization": f"Bearer {viewer_token}"},
        )
    assert response.status_code == 403
