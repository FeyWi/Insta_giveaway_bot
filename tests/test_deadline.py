from datetime import datetime, timezone

import pytest

from giveaway_bot.deadline import caption_deadline, deadline_from_caption, parse_iso

POSTED = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    "caption,expected",
    [
        ("Teilnahme bis 20.12. um 18:00 Uhr", "2026-12-20"),
        ("Teilnahme bis zum 20.12.2026", "2026-12-20"),
        ("bis 20.12.26", "2026-12-20"),
        ("Ends December 20th", "2026-12-20"),
        ("ends Dec 20, 2026", "2026-12-20"),
        ("closes on the 20th of December", "2026-12-20"),
        ("jusqu'au 20 décembre", "2026-12-20"),
        ("bis 20. Dezember", "2026-12-20"),
        ("ends 5th January", "2027-01-05"),  # year rolls over
        ("bis 05.01.", "2027-01-05"),
        ("ends 12/25", "2026-12-25"),  # US month/day when day/month is impossible
        ("ends 20/12/2026", "2026-12-20"),
        ("Teilnahme bis 20.12., Gewinner am 22. Dezember", "2026-12-22"),  # latest date
        ("Doors open 18:00, no date here", None),
        ("Founded 12.03.2019", None),  # far in the past: ignored
        ("ends 31.02.", None),  # impossible date
    ],
)
def test_deadlines(caption, expected):
    d = deadline_from_caption(caption, POSTED)
    assert (d.date().isoformat() if d else None) == expected


def test_caption_deadline_uses_post_date_or_now():
    assert caption_deadline("bis 05.01.", "2026-12-01T10:00:00.000Z", 0).date().isoformat() == "2027-01-05"
    now = datetime(2026, 12, 10, tzinfo=timezone.utc).timestamp()
    assert caption_deadline("bis 05.01.", None, now).date().isoformat() == "2027-01-05"


def test_parse_iso():
    assert parse_iso("2026-12-01T10:00:00.000Z") == POSTED
    assert parse_iso("garbage") is None
    assert parse_iso(None) is None


def test_date_too_far_ahead_is_ignored():
    now = datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp()
    assert caption_deadline("bis 05.01.", None, now) is None
