from app.services.generator_maps import build_mesh_map_html


def test_mesh_map_is_standalone_and_contains_points_and_edges():
    territories = [
        {
            "number": 1,
            "families": 20,
            "addresses": [
                {
                    "source_key": "a",
                    "sequence": 1,
                    "full_address": "Via Alfa 1",
                    "zone": "Nord",
                    "families": 10,
                    "latitude": 45.4500,
                    "longitude": 9.1800,
                },
                {
                    "source_key": "b",
                    "sequence": 2,
                    "full_address": "Via Beta 2",
                    "zone": "Nord",
                    "families": 10,
                    "latitude": 45.4510,
                    "longitude": 9.1810,
                },
            ],
        }
    ]
    html = build_mesh_map_html(territories, title="Mappa", subtitle="Test")
    lowered = html.lower()
    assert "<circle" in html
    assert "<line" in html
    assert "territory-filter" in html
    assert "Via Alfa 1" in html
    assert "http://" not in lowered
    assert "https://" not in lowered
    assert "unpkg" not in lowered
    assert "openstreetmap" not in lowered
    assert "leaflet" not in lowered
