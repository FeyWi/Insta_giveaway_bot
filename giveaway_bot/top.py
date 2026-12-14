"""Pick the best giveaways found in the last hours, a fixed number per prize category."""

from __future__ import annotations

import math
import re

from .notify import category, describe

# category -> how many to pick
QUOTAS = {"Sport": 20, "Coffee & kitchen": 10, "Luxury": 10, "Tech": 5, "Gaming": 3}
# extra points for prizes you want most
FAVOURITES = {"Sport": ["trikot", "jersey", "maillot", "swift", "garmin"]}

_EUROS = re.compile(r"(\d{1,3}(?:[.,]\d{3})+|\d+)\s?(?:€|euro|eur\b)|€\s?(\d{1,3}(?:[.,]\d{3})+|\d+)", re.I)


def prize_value(caption: str) -> int:
    """The biggest euro amount in the caption, 0 if none."""
    values = [int(re.sub(r"[.,]", "", a or b)) for a, b in _EUROS.findall(caption or "")]
    return max(values, default=0)


def score(find: dict) -> float:
    """Higher is better: favourite prizes, a stated high value, few entry steps, and a known end date."""
    text = (find.get("caption") or "").lower()
    s = 3.0 * sum(w in text for w in FAVOURITES.get(category(find), []))
    s += math.log10(1 + prize_value(text))  # 1000 € -> +3
    s -= 0.3 * len(find.get("follow") or []) + 0.5 * len(find.get("also_asks") or [])
    s += 0.5 if find.get("ends") else 0
    return s


def pick(finds: list[dict]) -> dict[str, list[dict]]:
    out = {}
    for name, n in QUOTAS.items():
        ranked = sorted((f for f in finds if category(f) == name), key=score, reverse=True)
        if ranked:
            out[name] = ranked[:n]
    return out


def top_blocks(finds: list[dict]) -> list[str]:
    blocks = []
    for name, picks in pick(finds).items():
        for i, f in enumerate(picks):
            head = f"🏆 {name.upper()} (top {len(picks)})\n" if i == 0 else ""
            blocks.append(f"{head}#{i + 1} " + describe(f))
    return blocks


def recent_finds(processed: dict, since: float) -> list[dict]:
    return [v for v in processed.values() if v.get("result") == "giveaway" and v.get("ts", 0) >= since and v.get("url")]
