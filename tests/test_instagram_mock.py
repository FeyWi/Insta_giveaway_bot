"""Run the real Playwright client against small fake Instagram pages.

This checks the reading logic on markup shaped like Instagram's. It can't
prove the live site still looks like this: Instagram changes its HTML often.
Skipped when Playwright or Chromium isn't installed.
"""

import ast
import os
import random
import re
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")

from giveaway_bot.config import Config, Delays  # noqa: E402
from giveaway_bot.finder import GiveawayFinder  # noqa: E402
from giveaway_bot.instagram import ActionBlocked, InstagramClient  # noqa: E402
from giveaway_bot.state import State  # noqa: E402

CAPTION = "GIVEAWAY! Like this post, follow @sponsor and tag 2 friends. Ends 20.12."

HOME = """<html><body><main>
<article><a href="/p/AAA111/">post</a></article>
<article><a href="/reel/BBB222/">reel</a></article>
<article><a href="/p/AAA111/">dup</a></article>
</main><div id="more"></div>
<script>
// more posts appear after scrolling, like the real feed
window.addEventListener('wheel', () => {
  document.getElementById('more').innerHTML = '<article><a href="/p/CCC333/">late</a></article>';
});
</script></body></html>"""

POST = f"""<html><head>
<meta property="og:description" content='1,234 likes, 56 comments - brand on December 1, 2026: "{CAPTION}". '>
</head><body><main><article>
<header><a href="/brand/">brand</a></header>
<a href="/p/AAA111/"><time datetime="2026-12-01T10:00:00.000Z">Dec 1</time></a>
<h1>{CAPTION}</h1>
</article></main></body></html>"""

NORMAL = """<html><head>
<meta property="og:description" content='3 likes - joe on December 2, 2026: "Sunset at the lake".'>
</head><body><main><article><header><a href="/joe/">joe</a></header><h1>Sunset at the lake</h1>
</article></main></body></html>"""

MISSING = """<html><body><main><span>Sorry, this page isn't available.</span></main></body></html>"""
BLOCKED = """<html><body><div role="dialog"><h3>Try Again Later</h3></div></body></html>"""


def _route(route):
    path = re.sub(r"^https://www\.instagram\.com", "", route.request.url)
    pages = {"/": HOME, "/p/AAA111/": POST, "/p/CCC333/": NORMAL, "/p/BLOCK/": BLOCKED}
    route.fulfill(status=200, content_type="text/html", body=pages.get(path, MISSING))


@pytest.fixture
def client():
    with pw.sync_playwright() as p:
        kwargs = {"headless": True}
        if os.path.exists("/opt/pw-browsers/chromium"):
            kwargs["executable_path"] = "/opt/pw-browsers/chromium"
        try:
            browser = p.chromium.launch(**kwargs)
        except Exception as e:  # pragma: no cover
            pytest.skip(f"Chromium not available: {e}")
        page = browser.new_page()
        # Serve fake pages; never touch the real instagram.com.
        page.route("**/*", lambda route: _route(route) if "instagram.com" in route.request.url else route.abort())
        c = InstagramClient("unused", delays=Delays(0, 0, 0, 0))
        c.page = page
        c._pause = lambda lo, hi: None
        yield c
        browser.close()


def test_collects_unique_shortcodes_and_scrolls_for_more(client):
    assert client.collect_shortcodes("home", [], 3) == ["AAA111", "BBB222", "CCC333"]


def test_skip_doesnt_use_up_the_budget(client):
    assert client.collect_shortcodes("home", [], 1, skip=lambda c: c == "AAA111") == ["BBB222"]


def test_open_post_reads_owner_caption_and_date(client):
    post = client.open_post("AAA111")
    assert post.exists and post.owner == "brand"
    assert post.caption == CAPTION
    assert post.posted_at == "2026-12-01T10:00:00.000Z"


def test_deleted_post(client):
    assert client.open_post("GONE").exists is False


def test_warning_is_detected(client):
    with pytest.raises(ActionBlocked):
        client.open_post("BLOCK")


def test_end_to_end_scan(client, tmp_path):
    cfg = Config(delays=Delays(0, 0, 0, 0))
    cfg.validate()
    state = State(tmp_path / "state.json", clock=lambda: 1_796_200_000.0)  # 2 Dec 2026
    summary = GiveawayFinder(client, cfg, state, sleep=lambda s: None, rng=random.Random(0)).scan(10)
    assert summary.scanned == 3
    assert [f["shortcode"] for f in summary.found] == ["AAA111"]
    f = summary.found[0]
    assert f["follow"] == ["brand", "sponsor"] and f["friends_to_tag"] == 2 and f["ends"] == "2026-12-20"
    assert state.processed["BBB222"]["result"] == "missing"
    assert state.processed["CCC333"]["result"] == "not_giveaway"


def test_scanning_never_clicks_types_or_submits():
    """Scanning must stay read-only: no clicks, typing, key presses or form fills.
    Only dm.py (the second account sending you DMs) may type."""
    forbidden = {"click", "dblclick", "tap", "type", "fill", "press", "check", "set_input_files",
                 "select_option", "dispatch_event"}
    root = Path(__file__).parent.parent / "giveaway_bot"
    for path in root.glob("*.py"):
        if path.name == "dm.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                assert node.func.attr not in forbidden, f"{path.name}:{node.lineno} calls .{node.func.attr}()"
