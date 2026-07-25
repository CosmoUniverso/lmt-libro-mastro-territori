from datetime import datetime, timezone
from pathlib import Path

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.config import Settings
from app.models import Assignment, GenerationStatus, Territory, TerritoryAddress, TerritoryCopy, TerritoryDocumentVersion
from app.services.assignments import checkout
from app.services.catalog import create_person
from app.services.generator_integration import GeneratorResetBlocked, import_existing_output


def _make_workbook(path: Path) -> Path:
    workbook = Workbook()
    summary = workbook.active
    summary.title = "Riepilogo"
    summary.append([
        "Territorio", "Famiglie", "Civici", "Zone", "Blocco di pianificazione",
        "Percorso esterno km", "Diametro pedonale km", "Diametro geometrico km",
        "Civici con portiere", "Giorno consigliato", "Qualità", "Stato",
    ])
    summary.append([1, 25, 2, 1, "A", 1.2, 0.8, 0.5, 0, "", "alta", "valido"])
    summary.append([2, 12, 1, 1, "B", 0.4, 0.3, 0.2, 1, "", "alta", "valido"])
    headers = [
        "Ordine", "Zona", "Via", "Civico", "Indirizzo completo", "N. famiglie",
        "Portiere", "Note", "lat", "lon", "Geocodifica",
    ]
    ws1 = workbook.create_sheet("Territorio 001")
    ws1.append(headers)
    ws1.append([1, "Nord", "Via Alfa", "1", "Via Alfa 1", 10, "No", "", 45.45, 9.18, "cache"])
    ws1.append([2, "Nord", "Via Beta", "2", "Via Beta 2", 15, "No", "", 45.451, 9.181, "cache"])
    ws2 = workbook.create_sheet("Territorio 002")
    ws2.append(headers)
    ws2.append([1, "Sud", "Via Gamma", "3", "Via Gamma 3", 12, "Sì", "", 45.44, 9.19, "cache"])
    workbook.save(path)
    workbook.close()
    return path


def test_existing_generator_output_bootstraps_catalog_and_documents(db, admin, tmp_path):
    workbook = _make_workbook(tmp_path / "Territori.xlsx")
    settings = Settings(data_root=tmp_path / "runtime")

    run = import_existing_output(
        db,
        workbook_path=workbook,
        actor_user_id=admin.id,
        settings=settings,
    )

    assert run.status == GenerationStatus.completed
    assert run.report == {
        "territories": 2,
        "addresses": 3,
        "families": 37,
        "mode": "bootstrap_reset",
        "offline_map": True,
    }
    assert db.scalar(select(func.count()).select_from(Territory)) == 2
    assert db.scalar(select(func.count()).select_from(TerritoryAddress)) == 3
    assert db.scalar(select(func.count()).select_from(TerritoryCopy)) == 4
    assert db.scalar(select(func.count()).select_from(TerritoryDocumentVersion)) == 2
    assert Path(run.global_map_path).is_file()
    assert "https://" not in Path(run.global_map_path).read_text(encoding="utf-8").lower()

    territory = db.scalar(select(Territory).where(Territory.number == 1))
    assert territory.family_count == 25
    assert territory.address_count == 2
    assert {copy.kind.value for copy in territory.copies} == {"physical", "digital"}
    document = territory.documents[0]
    assert Path(document.map_path).is_file()
    assert Path(document.table_path).is_file()


def test_bootstrap_reset_is_blocked_after_first_assignment(db, admin, tmp_path):
    workbook = _make_workbook(tmp_path / "Territori.xlsx")
    settings = Settings(data_root=tmp_path / "runtime")
    import_existing_output(db, workbook_path=workbook, actor_user_id=admin.id, settings=settings)
    territory = db.scalar(select(Territory).where(Territory.number == 1))
    person = create_person(db, "Mario Rossi", None, admin.id)
    checkout(
        db,
        territory_id=territory.id,
        person_id=person.id,
        copy_kinds=["physical"],
        checked_out_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        actor_user_id=admin.id,
    )
    assert db.scalar(select(func.count()).select_from(Assignment)) == 1

    with pytest.raises(GeneratorResetBlocked):
        import_existing_output(
            db,
            workbook_path=workbook,
            actor_user_id=admin.id,
            settings=Settings(data_root=tmp_path / "runtime-2"),
        )
