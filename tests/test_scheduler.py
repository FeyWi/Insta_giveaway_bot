import random
from datetime import datetime, timedelta

from giveaway_bot.config import Schedule
from giveaway_bot.scheduler import Scheduler, in_night, next_time


def test_in_night():
    sc = Schedule(night_start="01:00", night_end="08:00")
    assert in_night(datetime(2026, 12, 14, 1, 0), sc)
    assert in_night(datetime(2026, 12, 14, 7, 59), sc)
    assert not in_night(datetime(2026, 12, 14, 8, 0), sc)
    assert not in_night(datetime(2026, 12, 14, 0, 59), sc)
    wrap = Schedule(night_start="22:00", night_end="06:00")
    assert in_night(datetime(2026, 12, 14, 23, 0), wrap)
    assert in_night(datetime(2026, 12, 14, 3, 0), wrap)
    assert not in_night(datetime(2026, 12, 14, 12, 0), wrap)


def test_next_time():
    assert next_time(datetime(2026, 12, 14, 9, 0), "01:00") == datetime(2026, 12, 15, 1, 0)
    assert next_time(datetime(2026, 12, 14, 0, 30), "01:00") == datetime(2026, 12, 14, 1, 0)


def simulate(start, hours, sc=None):
    """Run the scheduler on a fake clock and record what happens when."""
    sc = sc or Schedule()
    clock = [start]
    events = []
    pending = []

    def scan(max_posts, night):
        events.append(("scan", clock[0], night, max_posts))
        if night:
            pending.append(clock[0])
        clock[0] += timedelta(minutes=5)  # a scan takes a few minutes

    def digest():
        if pending:
            events.append(("digest", clock[0], len(pending)))
            pending.clear()

    s = Scheduler(sc, scan, digest, now=lambda: clock[0], rng=random.Random(1))
    end = start + timedelta(hours=hours)
    while clock[0] < end:
        s.tick()
        clock[0] += timedelta(seconds=s.seconds_until_next())
    return events


def test_one_full_day():
    events = simulate(datetime(2026, 12, 14, 9, 0), 24)
    scans = [e for e in events if e[0] == "scan"]
    night = [e for e in scans if e[2]]
    day = [e for e in scans if not e[2]]
    # Night 01:00-08:00, a scan every ~30 min (25.5-34.5 min apart)
    assert 12 <= len(night) <= 16
    assert night[0][1] == datetime(2026, 12, 15, 1, 0)  # starts exactly at 01:00
    assert all(datetime(2026, 12, 15, 1, 0) <= e[1] < datetime(2026, 12, 15, 8, 0) for e in night)
    assert all(e[3] == 25 for e in night)
    # Day: about hourly, with smaller scans
    assert 14 <= len(day) <= 19
    assert all(e[3] == 8 for e in day)
    gaps = [(b[1] - a[1]) for a, b in zip(day, day[1:]) if b[1].hour >= 9 and a[1].hour >= 9]
    assert all(timedelta(minutes=50) < g < timedelta(minutes=75) for g in gaps)
    # One digest, right when the night ends, with everything found overnight
    digests = [e for e in events if e[0] == "digest"]
    assert len(digests) == 1
    assert digests[0][1] == datetime(2026, 12, 15, 8, 0)
    assert digests[0][2] == len(night)


def test_failing_scan_does_not_stop_the_loop():
    clock = [datetime(2026, 12, 14, 12, 0)]
    calls = []

    def scan(max_posts, night):
        calls.append(clock[0])
        raise RuntimeError("browser crashed")

    s = Scheduler(Schedule(), scan, lambda: None, now=lambda: clock[0], rng=random.Random(0))
    for _ in range(3):
        s.tick()
        clock[0] += timedelta(seconds=s.seconds_until_next())
    assert len(calls) == 3
