"""Load and validate ``config.yaml``."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Limits:
    """The bot only reads Instagram, but opening hundreds of posts an hour still
    looks automated. These caps keep it to a pace a person could manage."""

    posts_opened_per_hour: int = 60
    posts_opened_per_day: int = 500


@dataclass
class Delays:
    """Seconds. Each wait is random between min and max."""

    between_posts_min: float = 6.0
    between_posts_max: float = 15.0
    scroll_min: float = 1.5
    scroll_max: float = 4.0


@dataclass
class Notifications:
    """Where found giveaways are sent. Every enabled channel is used."""

    desktop: bool = True
    ntfy_topic: str = ""
    ntfy_server: str = "https://ntfy.sh"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    list_file: str = "giveaways.md"
    # Instagram DM from a second account (log it in with `login --sender`)
    instagram_dm_to: str = ""
    instagram_dm_profile: str = ".browser-profile-sender"
    instagram_dm_max_messages: int = 6


@dataclass
class Schedule:
    """For ``python -m giveaway_bot watch``. Times are the computer's local time."""

    night_start: str = "01:00"
    night_end: str = "08:00"
    night_scan_every_minutes: int = 30
    night_posts_per_scan: int = 25
    day_scan_every_minutes: int = 60
    day_posts_per_scan: int = 8


@dataclass
class Config:
    feed: str = "home"  # "home", "explore" or "hashtags"
    hashtags: list[str] = field(default_factory=lambda: ["giveaway", "gewinnspiel"])
    max_posts_to_scan: int = 60
    skip_scam_like: bool = True
    skip_ended: bool = True
    extra_giveaway_keywords: list[str] = field(default_factory=list)
    blocked_accounts: list[str] = field(default_factory=list)
    friends_to_tag: list[str] = field(default_factory=list)  # used in the suggested comment
    skip_categories: list[str] = field(default_factory=list)  # prize categories never sent, e.g. Beauty
    headless: bool = False
    user_data_dir: str = ".browser-profile"
    state_file: str = "state.json"
    limits: Limits = field(default_factory=Limits)
    delays: Delays = field(default_factory=Delays)
    notifications: Notifications = field(default_factory=Notifications)
    schedule: Schedule = field(default_factory=Schedule)

    def validate(self) -> None:
        if self.feed not in {"home", "explore", "hashtags"}:
            raise ValueError("feed must be 'home', 'explore' or 'hashtags'")
        if self.feed == "hashtags" and not self.hashtags:
            raise ValueError("feed is 'hashtags' but no hashtags are configured")
        if self.max_posts_to_scan < 1:
            raise ValueError("max_posts_to_scan must be at least 1")
        d = self.delays
        for lo, hi, name in [
            (d.between_posts_min, d.between_posts_max, "between_posts"),
            (d.scroll_min, d.scroll_max, "scroll"),
        ]:
            if lo < 0 or hi < lo:
                raise ValueError(f"delays.{name}: need 0 <= min <= max")
        self.blocked_accounts = [b.lstrip("@").lower() for b in self.blocked_accounts]
        self.friends_to_tag = [f.lstrip("@").strip() for f in self.friends_to_tag]
        sc = self.schedule
        for name in ("night_start", "night_end"):
            setattr(sc, name, "%02d:%02d" % parse_hhmm(getattr(sc, name), f"schedule.{name}"))
        for name in ("night_scan_every_minutes", "day_scan_every_minutes"):
            if getattr(sc, name) < 15:
                raise ValueError(f"schedule.{name} must be at least 15")
        n = self.notifications
        n.instagram_dm_to = n.instagram_dm_to.lstrip("@").strip()
        if n.instagram_dm_to and n.instagram_dm_profile == self.user_data_dir:
            raise ValueError(
                "notifications.instagram_dm_profile must be a different browser profile than user_data_dir"
            )
        if n.instagram_dm_max_messages < 1:
            raise ValueError("notifications.instagram_dm_max_messages must be at least 1")
        if bool(n.telegram_bot_token) != bool(n.telegram_chat_id):
            raise ValueError("notifications: set both telegram_bot_token and telegram_chat_id, or neither")


def parse_hhmm(value, name: str = "time") -> tuple[int, int]:
    # Unquoted 01:00 in YAML is read as the base-60 number 60; turn it back into a time.
    if isinstance(value, int) and not isinstance(value, bool):
        h, m = divmod(value, 60)
        if 0 <= h < 24:
            return h, m
    try:
        h, m = (int(x) for x in str(value).split(":"))
    except ValueError:
        raise ValueError(f"{name}: use HH:MM, got {value!r}") from None
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(f"{name}: use HH:MM, got {value!r}")
    return h, m


_SECTIONS = {
    "limits": Limits,
    "delays": Delays,
    "notifications": Notifications,
    "schedule": Schedule,
}


def load_config(path: str | Path) -> Config:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    sections = {}
    for key, cls in _SECTIONS.items():
        values = raw.pop(key, None) or {}
        unknown = set(values) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"unknown keys in {key}: {', '.join(sorted(unknown))}")
        sections[key] = cls(**values)
    unknown = set(raw) - set(Config.__dataclass_fields__)
    if unknown:
        raise ValueError(f"unknown config keys: {', '.join(sorted(unknown))}")
    cfg = Config(**raw, **sections)
    cfg.validate()
    return cfg
