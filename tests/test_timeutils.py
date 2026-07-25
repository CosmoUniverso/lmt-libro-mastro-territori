from datetime import timezone

from app.timeutils import parse_local_datetime, to_local


def test_browser_local_time_is_interpreted_as_europe_rome():
    winter = parse_local_datetime("2026-01-15T10:00")
    summer = parse_local_datetime("2026-07-15T10:00")
    assert winter.hour == 9 and winter.tzinfo == timezone.utc
    assert summer.hour == 8 and summer.tzinfo == timezone.utc
    assert to_local(winter).hour == 10
