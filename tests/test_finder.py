import random
from pathlib import Path

import pytest

from giveaway_bot.config import Config, Limits, load_config
from giveaway_bot.finder import GiveawayFinder
from giveaway_bot.instagram import ActionBlocked, Post
from giveaway_bot.state import State

NOW = 1_796_000_000.0  # 2026-11-30
GIVEAWAY = "GIVEAWAY! Like this post, follow @sponsor and tag 2 friends. Ends 20.12.2026"
NORMAL = "Sunset at the lake"


class FakeClient:
    def __init__(self, posts, block_after=None):
        self.posts = posts  # shortcode -> (owner, caption) or None for a deleted post
        self.opened = []
        self.block_after = block_after

    def collect_shortcodes(self, feed, hashtags, max_posts, skip=lambda c: False):
        return [c for c in self.posts if not skip(c)][:max_posts]

    def open_post(self, code):
        if self.block_after is not None and len(self.opened) >= self.block_after:
            raise ActionBlocked("Try Again Later")
        self.opened.append(code)
        if self.posts[code] is None:
            return Post(code, None, "", exists=False)
        owner, caption = self.posts[code]
        return Post(code, owner, caption, posted_at="2026-11-29T10:00:00.000Z")


def make(tmp_path, posts, **cfg_kwargs):
    cfg = Config(**cfg_kwargs)
    cfg.validate()
    client = FakeClient(posts)
    state = State(tmp_path / "state.json", clock=lambda: NOW)
    return GiveawayFinder(client, cfg, state, sleep=lambda s: None, rng=random.Random(0)), client, state


def test_finds_giveaways_with_entry_steps(tmp_path):
    finder, client, state = make(tmp_path, {"A": ("brand", GIVEAWAY), "B": ("joe", NORMAL)})
    s = finder.scan()
    assert s.scanned == 2 and len(s.found) == 1
    f = s.found[0]
    assert f["url"] == "https://www.instagram.com/p/A/"
    assert f["owner"] == "brand"
    assert f["follow"] == ["brand", "sponsor"]
    assert f["like"] and f["friends_to_tag"] == 2
    assert f["ends"] == "2026-12-20"
    assert state.processed["A"]["result"] == "giveaway"
    assert state.processed["B"]["result"] == "not_giveaway"
    assert (tmp_path / "state.json").exists()


def test_posts_are_only_read_once(tmp_path):
    finder, client, _ = make(tmp_path, {"A": ("brand", GIVEAWAY)})
    finder.scan()
    again = GiveawayFinder(client, finder.cfg, State(tmp_path / "state.json", clock=lambda: NOW),
                           sleep=lambda s: None)
    assert again.scan().scanned == 0
    assert client.opened == ["A"]


def test_ended_giveaway_is_skipped(tmp_path):
    finder, _, _ = make(tmp_path, {"A": ("brand", "Giveaway! Follow and like. Ends 1.11.2026")})
    s = finder.scan()
    # 1.11 is before the post date, so it's not taken as the end date: kept.
    assert len(s.found) == 1
    (tmp_path / "x").mkdir()
    finder2, _, _ = make(tmp_path / "x", {"A": ("brand", "Giveaway! Follow and like. Ends 29.11.2026")})
    s2 = finder2.scan()
    assert s2.found == [] and s2.skipped == {"already ended": 1}


def test_scam_and_blocked_are_skipped(tmp_path):
    posts = {
        "A": ("x", "GIVEAWAY! Follow, like and send us your credit card to pay shipping"),
        "B": ("spammy", GIVEAWAY),
    }
    finder, _, _ = make(tmp_path, posts, blocked_accounts=["@Spammy"])
    s = finder.scan()
    assert s.found == []
    assert s.skipped == {"looks like a scam": 1, "blocked account": 1}


def test_blocked_sponsor_is_not_listed(tmp_path):
    finder, _, _ = make(tmp_path, {"A": ("brand", GIVEAWAY)}, blocked_accounts=["sponsor"])
    assert finder.scan().found[0]["follow"] == ["brand"]


def test_deleted_post(tmp_path):
    finder, _, state = make(tmp_path, {"A": None})
    assert finder.scan().found == []
    assert state.processed["A"]["result"] == "missing"


def test_open_limit_caps_the_scan(tmp_path):
    posts = {c: ("b" + c, NORMAL) for c in "ABCDEFG"}
    finder, client, _ = make(tmp_path, posts, limits=Limits(posts_opened_per_hour=3))
    assert finder.scan().scanned == 3
    s = finder.scan()
    assert s.scanned == 0 and "limit" in s.stopped_because


def test_instagram_warning_stops_and_saves(tmp_path):
    finder, client, state = make(tmp_path, {"A": ("brand", GIVEAWAY), "B": ("b", GIVEAWAY)})
    client.block_after = 1
    s = finder.scan()
    assert len(s.found) == 1 and "warning" in s.stopped_because
    assert State(tmp_path / "state.json").seen("A")


def test_example_config_loads():
    cfg = load_config(Path(__file__).parent.parent / "config.example.yaml")
    assert cfg.schedule.night_start == "01:00" and cfg.schedule.night_end == "08:00"


def test_config_rejects_unknown_keys(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("frends: [a]\n")
    with pytest.raises(ValueError, match="unknown config keys"):
        load_config(p)
    p.write_text("schedule:\n  nightstart: '01:00'\n")
    with pytest.raises(ValueError, match="unknown keys in schedule"):
        load_config(p)


def test_unquoted_yaml_times_work(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("schedule:\n  night_start: 01:00\n  night_end: 08:30\n")
    cfg = load_config(p)
    assert cfg.schedule.night_start == "01:00" and cfg.schedule.night_end == "08:30"


def test_config_rejects_half_telegram(tmp_path):
    p = tmp_path / "c.yaml"
    p.write_text("notifications:\n  telegram_bot_token: abc\n")
    with pytest.raises(ValueError, match="telegram"):
        load_config(p)


def test_unwanted_category_is_skipped(tmp_path):
    posts = {"A": ("x", "GIVEAWAY! Win a skincare set. Follow and like"), "B": ("y", GIVEAWAY)}
    finder, _, _ = make(tmp_path, posts, skip_categories=["Beauty"])
    s = finder.scan()
    assert [f["owner"] for f in s.found] == ["y"]
    assert s.skipped == {"unwanted category": 1}
