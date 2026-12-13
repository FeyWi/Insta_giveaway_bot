"""Run scans on a schedule: busy at night, light during the day.

* Night window (default 01:00-08:00): a scan every ~30 minutes. Giveaways found
  at night are kept quiet and sent together as one digest when the night
  window ends, so nothing pings you while you sleep.
* Daytime: a scan every ~60 minutes; new giveaways are sent right away.

Each scan opens the browser, reads the feed and closes it again.
"""

from __future__ import annotations

import logging
import random
import time
from datetime import datetime, timedelta

from .config import Schedule, parse_hhmm

log = logging.getLogger(__name__)


def in_night(now: datetime, sc: Schedule) -> bool:
    start, end, t = parse_hhmm(sc.night_start), parse_hhmm(sc.night_end), (now.hour, now.minute)
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # window crosses midnight, e.g. 22:00-06:00


def next_time(now: datetime, hhmm: str) -> datetime:
    h, m = parse_hhmm(hhmm)
    t = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return t if t > now else t + timedelta(days=1)


class Scheduler:
    def __init__(self, sc: Schedule, scan, send_digest, now=datetime.now, sleep=time.sleep, rng=None):
        """``scan(max_posts, night)`` runs one scan; ``send_digest()`` sends what the
        night scans collected (and does nothing when there is nothing)."""
        self.sc = sc
        self.scan = scan
        self.send_digest = send_digest
        self.now = now
        self.sleep = sleep
        self.rng = rng or random.Random()
        self.next_scan: datetime | None = None

    def _safe(self, fn, *args) -> None:
        try:
            fn(*args)
        except KeyboardInterrupt:
            raise
        except Exception:
            log.exception("job failed; trying again at the next scheduled time")

    def tick(self) -> None:
        now = self.now()
        night = in_night(now, self.sc)
        if not night:
            self._safe(self.send_digest)
        if self.next_scan is None or now >= self.next_scan:
            if night:
                log.info("Night scan")
                self._safe(self.scan, self.sc.night_posts_per_scan, True)
            else:
                log.info("Day scan")
                self._safe(self.scan, self.sc.day_posts_per_scan, False)
            after = self.now()
            every = self.sc.night_scan_every_minutes if night else self.sc.day_scan_every_minutes
            # +-15% so scans don't happen at suspiciously exact times
            self.next_scan = after + timedelta(minutes=every * self.rng.uniform(0.85, 1.15))
            # Window edges: start the night on time, and send the digest right when it ends.
            edge = next_time(after, self.sc.night_end if night else self.sc.night_start)
            if edge < self.next_scan:
                self.next_scan = edge

    def seconds_until_next(self) -> float:
        return max(30.0, (self.next_scan - self.now()).total_seconds())

    def forever(self) -> None:
        log.info(
            "Night %s-%s: scan every ~%d min, digest at %s. Day: scan every ~%d min. Ctrl+C to stop.",
            self.sc.night_start, self.sc.night_end, self.sc.night_scan_every_minutes,
            self.sc.night_end, self.sc.day_scan_every_minutes,
        )
        while True:
            self.tick()
            wait = self.seconds_until_next()
            log.info("Next scan at %s", (self.now() + timedelta(seconds=wait)).strftime("%H:%M"))
            self.sleep(wait)
