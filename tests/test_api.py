from fastapi.testclient import TestClient

from app.main import app


def test_health_is_public():
    client = TestClient(app)
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_circulation_requires_token():
    client = TestClient(app)
    response = client.get("/api/v1/circulation")
    assert response.status_code == 401


def test_circulation_api_with_token(api_token):
    client = TestClient(app)
    response = client.get(
        "/api/v1/circulation",
        headers={"Authorization": f"Bearer {api_token}"},
    )
    assert response.status_code == 200
    assert response.json()["counting_rule"] == "one_completed_assignment_equals_one_return_regardless_of_copy_count"
