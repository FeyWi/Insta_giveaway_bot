"""Find the end date of a giveaway in its caption.

Takes the latest date written in the caption that falls within 90 days after
the post was published ("bis 20.12.", "ends December 20th", "jusqu'au 20
décembre", "20/12/2026"). Pure text logic, no browser.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

MONTHS = {
    # English
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4,
    "may": 5, "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9, "october": 10, "oct": 10, "november": 11, "nov": 11,
    "december": 12, "dec": 12,
    # German
    "januar": 1, "jänner": 1, "februar": 2, "märz": 3, "maerz": 3, "mai": 5, "juni": 6,
    "juli": 7, "oktober": 10, "okt": 10, "dezember": 12, "dez": 12,
    # French
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "juin": 6,
    "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
    "décembre": 12, "decembre": 12,
}
_MONTH_RE = "|".join(sorted(map(re.escape, MONTHS), key=len, reverse=True))

_DAY_MONTH = re.compile(
    r"\b(\d{1,2})(?:st|nd|rd|th|er|\.)?\s+(?:of\s+)?(" + _MONTH_RE + r")\b\.?(?:\s+(\d{4}))?",
    re.IGNORECASE,
)
_MONTH_DAY = re.compile(
    r"\b(" + _MONTH_RE + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(\d{4}))?", re.IGNORECASE
)
# 20.12. / 20.12.2026 / 20.12.26 / 20/12 / 20/12/2026 (not times like 18:00)
_NUMERIC = re.compile(r"(?<![\d:./])(\d{1,2})([./])(\d{1,2})(?:\2(\d{4}|\d{2}))?(?![\d:])")

# Matched at the start of a word ("congrat" covers congrats/congratulations);
# words ending in "$" must match the whole word ("won", not "wonderful").
MAX_AHEAD = timedelta(days=90)


def _mk(year: int, month: int, day: int) -> datetime | None:
    try:
        return datetime(year, month, day, 23, 59, tzinfo=timezone.utc)
    except ValueError:
        return None


def _resolve_year(day: int, month: int, year: int | None, posted: datetime) -> datetime | None:
    if year is not None:
        if year < 100:
            year += 2000
        return _mk(year, month, day)
    d = _mk(posted.year, month, day)
    if d is not None and d < posted - timedelta(days=1):
        d = _mk(posted.year + 1, month, day)
    return d


def dates_in(caption: str, posted: datetime) -> list[datetime]:
    found: list[datetime] = []
    for m in _DAY_MONTH.finditer(caption):
        found.append(_resolve_year(int(m.group(1)), MONTHS[m.group(2).lower()],
                                   int(m.group(3)) if m.group(3) else None, posted))
    for m in _MONTH_DAY.finditer(caption):
        found.append(_resolve_year(int(m.group(2)), MONTHS[m.group(1).lower()],
                                   int(m.group(3)) if m.group(3) else None, posted))
    for m in _NUMERIC.finditer(caption):
        a, sep, b, y = int(m.group(1)), m.group(2), int(m.group(3)), m.group(4)
        year = int(y) if y else None
        d = _resolve_year(a, b, year, posted)  # day.month (Europe)
        if d is None and sep == "/":
            d = _resolve_year(b, a, year, posted)  # month/day (US)
        found.append(d)
    return [d for d in found if d is not None]


def deadline_from_caption(caption: str, posted: datetime) -> datetime | None:
    """Latest plausible date in the caption, or None."""
    window = [d for d in dates_in(caption, posted) if posted - timedelta(days=1) <= d <= posted + MAX_AHEAD]
    return max(window) if window else None


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def caption_deadline(caption: str, posted_at: str | None, now_ts: float) -> datetime | None:
    """End date from the caption, using the post date (or now) to fill in a missing year."""
    posted = parse_iso(posted_at) or datetime.fromtimestamp(now_ts, timezone.utc)
    return deadline_from_caption(caption, posted)
