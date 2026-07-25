from datetime import datetime, timezone

from app.services.catalog import create_territory
from app.services.circulation import circulation_report
from app.services.exports import circulation_as_csv, circulation_as_json


def test_circulation_exports_are_generated(db, admin):
    create_territory(db, 50, None, admin.id)
    report = circulation_report(db, datetime(2026, 7, 25, tzinfo=timezone.utc))
    csv_data = circulation_as_csv(report)
    json_data = circulation_as_json(report)
    assert "territory_number" in csv_data
    assert "zone_name" in csv_data
    assert "Zona da definire" in csv_data
    assert '"territory_number": 50' in json_data
