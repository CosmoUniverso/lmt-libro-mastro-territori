import csv
import io
from datetime import datetime

from app.services.search import SearchResults

SEARCH_SCOPES = {
    "territories",
    "addresses",
    "people",
    "assignments",
    "campaigns",
    "tags",
}


def search_payload(results: SearchResults, scopes: set[str] | None = None) -> dict:
    scopes = _validated_scopes(scopes)
    payload = {
        "query": results.query,
        "book": results.book,
        "total": 0,
        "territories": [],
        "addresses": [],
        "people": [],
        "assignments": [],
        "campaigns": [],
        "tags": [],
    }
    if "territories" in scopes:
        payload["territories"] = [
            {
                "id": row.id,
                "number": row.number,
                "book": row.book.value,
                "title": row.title,
                "zone": row.zone.name,
                "active": row.is_active,
            }
            for row in results.territories
        ]
    if "addresses" in scopes:
        payload["addresses"] = [
            {
                "id": row.id,
                "territory_id": row.territory_id,
                "territory_number": row.territory.number,
                "book": row.territory.book.value,
                "zone": row.territory.zone.name,
                "full_address": row.full_address,
                "families": row.families,
            }
            for row in results.addresses
        ]
    if "people" in scopes:
        payload["people"] = [
            {"id": row.id, "display_name": row.display_name, "active": row.is_active}
            for row in results.people
        ]
    if "assignments" in scopes:
        payload["assignments"] = [
            {
                "id": row.id,
                "territory_id": row.territory_id,
                "territory_number": row.territory.number,
                "book": row.territory.book.value,
                "zone": row.territory.zone.name,
                "person": row.person.display_name,
                "status": row.status.value,
                "checked_out_at": row.checked_out_at,
                "completed_at": row.completed_at,
                "campaign": row.campaign.name if row.campaign else None,
                "tags": [tag.name for tag in row.tags],
                "notes": row.notes,
            }
            for row in results.assignments
        ]
    if "campaigns" in scopes:
        payload["campaigns"] = [
            {"id": row.id, "name": row.name, "active": row.is_active}
            for row in results.campaigns
        ]
    if "tags" in scopes:
        payload["tags"] = [{"id": row.id, "name": row.name} for row in results.tags]
    payload["total"] = sum(len(payload[scope]) for scope in SEARCH_SCOPES)
    return payload


def search_rows(results: SearchResults, scopes: set[str] | None = None) -> list[dict]:
    payload = search_payload(results, scopes)
    rows: list[dict] = []
    for row in payload["territories"]:
        rows.append(
            {
                "type": "territory",
                "id": row["id"],
                "territory_number": row["number"],
                "book": row["book"],
                "zone": row["zone"],
                "name": row["title"] or "",
                "status": "active" if row["active"] else "archived",
                "details": "",
            }
        )
    for row in payload["addresses"]:
        rows.append(
            {
                "type": "address",
                "id": row["id"],
                "territory_number": row["territory_number"],
                "book": row["book"],
                "zone": row["zone"],
                "name": row["full_address"],
                "status": "",
                "details": f"famiglie={row['families'] if row['families'] is not None else ''}",
            }
        )
    for row in payload["people"]:
        rows.append(
            {
                "type": "person",
                "id": row["id"],
                "territory_number": "",
                "book": results.book,
                "zone": "",
                "name": row["display_name"],
                "status": "active" if row["active"] else "disabled",
                "details": "",
            }
        )
    for row in payload["assignments"]:
        rows.append(
            {
                "type": "assignment",
                "id": row["id"],
                "territory_number": row["territory_number"],
                "book": row["book"],
                "zone": row["zone"],
                "name": row["person"],
                "status": row["status"],
                "details": _assignment_details(row),
            }
        )
    for row in payload["campaigns"]:
        rows.append(
            {
                "type": "campaign",
                "id": row["id"],
                "territory_number": "",
                "book": results.book,
                "zone": "",
                "name": row["name"],
                "status": "active" if row["active"] else "archived",
                "details": "",
            }
        )
    for row in payload["tags"]:
        rows.append(
            {
                "type": "tag",
                "id": row["id"],
                "territory_number": "",
                "book": results.book,
                "zone": "",
                "name": row["name"],
                "status": "",
                "details": "",
            }
        )
    return rows


def search_as_csv(results: SearchResults, scopes: set[str] | None = None) -> str:
    output = io.StringIO()
    fieldnames = ["type", "id", "book", "territory_number", "zone", "name", "status", "details"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(search_rows(results, scopes))
    return output.getvalue()


def _validated_scopes(scopes: set[str] | None) -> set[str]:
    if scopes is None:
        return set(SEARCH_SCOPES)
    invalid = scopes - SEARCH_SCOPES
    if invalid:
        raise ValueError(f"Ambiti ricerca non validi: {', '.join(sorted(invalid))}")
    return scopes


def _assignment_details(row: dict) -> str:
    values = [f"uscita={_iso(row['checked_out_at'])}"]
    if row["completed_at"]:
        values.append(f"rientro={_iso(row['completed_at'])}")
    if row["campaign"]:
        values.append(f"campagna={row['campaign']}")
    if row["tags"]:
        values.append(f"tag={','.join(row['tags'])}")
    if row["notes"]:
        values.append(f"note={row['notes']}")
    return "; ".join(values)


def _iso(value: datetime | None) -> str:
    return value.isoformat() if value else ""
