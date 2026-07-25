import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Role, TerritoryZone, User
from app.security import generate_api_token, hash_password
from app.services.assignments import checkout, return_assignment
from app.services.catalog import create_person, create_territory
from app.services.territory_zones import assign_territory_zone, create_zone, update_zone


def _login(client: TestClient, username: str, password: str = "password") -> None:
    page = client.get("/login")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert csrf
    response = client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": csrf.group(1)},
        follow_redirects=False,
    )
    assert response.status_code == 303


def _four_completed_movements(db, admin):
    territory = create_territory(db, 57, "Territorio 057", admin.id)
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    names = ["Mario Rossi", "Luca Bianchi", "Andrea Verdi", "Marco Neri"]
    for index, name in enumerate(names):
        person = create_person(db, name, None, admin.id)
        checked_out_at = start + timedelta(days=index * 30)
        assignment = checkout(
            db,
            territory_id=territory.id,
            person_id=person.id,
            copy_kinds=["physical", "digital"] if index == 3 else ["physical"],
            checked_out_at=checked_out_at,
            actor_user_id=admin.id,
        )
        return_assignment(
            db,
            assignment_id=assignment.id,
            returned_at=checked_out_at + timedelta(days=10),
            actor_user_id=admin.id,
        )
    return territory, names


def test_every_territory_has_editable_zone(db, admin):
    territory = create_territory(db, 1, None, admin.id)
    assert territory.zone.name == "Zona da definire"

    zone = create_zone(db, name="Zona Barona", actor_user_id=admin.id)
    assigned = assign_territory_zone(
        db,
        territory_id=territory.id,
        zone_id=zone.id,
        actor_user_id=admin.id,
    )
    assert assigned.zone.name == "Zona Barona"

    renamed = update_zone(
        db,
        zone_id=zone.id,
        name="Zona Barona Sud",
        active=None,
        actor_user_id=admin.id,
    )
    assert renamed.name == "Zona Barona Sud"
    assert territory.zone.name == "Zona Barona Sud"

    with pytest.raises(ValueError, match="riassegnarli"):
        update_zone(
            db,
            zone_id=zone.id,
            name=None,
            active=False,
            actor_user_id=admin.id,
        )


def test_generator_import_assigns_dominant_source_zone(db, admin, tmp_path):
    from tests.test_generator_integration import _make_workbook
    from app.config import Settings
    from app.services.generator_integration import import_existing_output
    from app.models import Territory

    workbook = _make_workbook(tmp_path / "Territori.xlsx")
    import_existing_output(
        db,
        workbook_path=workbook,
        actor_user_id=admin.id,
        settings=Settings(data_root=tmp_path / "runtime"),
    )

    north = db.scalar(select(Territory).where(Territory.number == 1))
    south = db.scalar(select(Territory).where(Territory.number == 2))
    assert north.zone.name == "Zona Nord"
    assert south.zone.name == "Zona Sud"


def test_territory_history_defaults_to_last_three_and_expands_all(db, admin):
    territory, names = _four_completed_movements(db, admin)

    with TestClient(app) as client:
        _login(client, "admin")
        response = client.get(f"/territories/{territory.id}")

    assert response.status_code == 200
    assert "Storico uscite e rientri" in response.text
    assert "Di base sono visibili gli ultimi tre" in response.text
    assert "Mostra tutti gli altri 1 movimenti" in response.text
    for name in names:
        assert name in response.text
    assert "Fisico" in response.text
    assert "Digitale" in response.text


def test_history_is_visible_to_viewer_but_map_remains_private(db, admin):
    territory, _ = _four_completed_movements(db, admin)
    viewer_role = db.scalar(select(Role).where(Role.name == "viewer"))
    viewer = User(username="viewer-history", password_hash=hash_password("password"), roles=[viewer_role])
    db.add(viewer)
    db.commit()

    with TestClient(app) as client:
        _login(client, "viewer-history")
        detail = client.get(f"/territories/{territory.id}")
        map_response = client.get(f"/territories/{territory.id}/map")

    assert detail.status_code == 200
    assert "Storico uscite e rientri" in detail.text
    assert "Documenti territoriali riservati" in detail.text
    assert "territory-map-frame" not in detail.text
    assert map_response.status_code == 403


def test_zone_api_and_complete_history_api(db, admin, api_token):
    territory, names = _four_completed_movements(db, admin)
    headers = {"Authorization": f"Bearer {api_token}"}

    with TestClient(app) as client:
        created = client.post(
            "/api/v1/territory-zones",
            json={"name": "Zona Gratosoglio Est"},
            headers=headers,
        )
        assert created.status_code == 201
        zone_id = created.json()["id"]

        assigned = client.patch(
            f"/api/v1/territories/{territory.id}/zone",
            json={"zone_id": zone_id},
            headers=headers,
        )
        history = client.get(
            f"/api/v1/territories/{territory.id}/history",
            headers=headers,
        )

    assert assigned.status_code == 200
    assert assigned.json()["zone"]["name"] == "Zona Gratosoglio Est"
    assert history.status_code == 200
    assert history.json()["count"] == 4
    assert [row["person"]["display_name"] for row in history.json()["history"]] == list(reversed(names))
    assert {copy["kind"] for copy in history.json()["history"][0]["copies"]} == {"physical", "digital"}


def test_admin_zone_page_manages_zone_and_assignment(db, admin):
    territory = create_territory(db, 88, None, admin.id)

    with TestClient(app) as client:
        _login(client, "admin")
        page = client.get("/admin/territory-zones")
        assert page.status_code == 200
        csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
        assert csrf

        created = client.post(
            "/admin/territory-zones",
            data={"name": "Zona Centro Est", "csrf_token": csrf.group(1)},
            follow_redirects=False,
        )
        assert created.status_code == 303

        zone = db.scalar(select(TerritoryZone).where(TerritoryZone.name == "Zona Centro Est"))
        assert zone is not None

        renamed = client.post(
            f"/admin/territory-zones/{zone.id}",
            data={"name": "Zona Centro Orientale", "csrf_token": csrf.group(1)},
            follow_redirects=False,
        )
        assert renamed.status_code == 303
        db.refresh(zone)
        assert zone.name == "Zona Centro Orientale"

        assigned = client.post(
            f"/admin/territories/{territory.id}/zone",
            data={"zone_id": zone.id, "csrf_token": csrf.group(1)},
            follow_redirects=False,
        )
        assert assigned.status_code == 303

        detail = client.get(f"/territories/{territory.id}")
        assert "Zona Centro Orientale" in detail.text

    db.refresh(territory)
    assert territory.zone_id == zone.id


def test_zone_is_visible_in_dashboard_availability_and_circulation(db, admin):
    territory = create_territory(db, 91, None, admin.id)
    zone = create_zone(db, name="Zona Navigli", actor_user_id=admin.id)
    assign_territory_zone(
        db,
        territory_id=territory.id,
        zone_id=zone.id,
        actor_user_id=admin.id,
    )

    with TestClient(app) as client:
        _login(client, "admin")
        dashboard = client.get("/dashboard")
        availability = client.get("/availability")
        circulation = client.get("/circulation")

    assert dashboard.status_code == 200
    assert availability.status_code == 200
    assert circulation.status_code == 200
    assert "Zona Navigli" in dashboard.text
    assert "Zona Navigli" in availability.text
    assert "Zona Navigli" in circulation.text
