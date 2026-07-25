import csv
import io
import json
from datetime import datetime

from app.services.circulation import circulation_report


def circulation_as_json(report: dict) -> str:
    return json.dumps(report, ensure_ascii=False, indent=2, default=_json_default)


def circulation_as_csv(report: dict) -> str:
    output = io.StringIO()
    writer = csv.DictWriter(
        output,
        fieldnames=["territory_number", "zone_name", "returns_6m", "returns_12m", "last_return_at"],
        extrasaction="ignore",
    )
    writer.writeheader()
    for row in report["territories"]:
        writer.writerow(
            {
                **row,
                "last_return_at": row["last_return_at"].isoformat() if row["last_return_at"] else "",
            }
        )
    return output.getvalue()


def _json_default(value):
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(type(value).__name__)
