"""Second-account DMs: message bundling, and the browser flow on fake pages."""

import os
import re

import pytest

from giveaway_bot.config import Notifications
from giveaway_bot.dm import DM_MAX, DMSender, dm_line, dm_messages
from giveaway_bot.notify import Notifier

FIND = {
    "url": "https://www.instagram.com/p/AAA111/",
    "owner": "brand",
    "follow": ["brand", "sponsor"],
    "like": True,
    "friends_to_tag": 2,
    "comment": True,
    "also_asks": ["story"],
    "ends": "2026-12-20",
}


def test_dm_line():
    assert dm_line(FIND) == (
        "@brand instagram.com/p/AAA111/ (ends 20 Dec)\n"
        "follow @brand @sponsor · like · tag 2 · + story"
    )


def test_bundling_into_few_messages():
    finds = [dict(FIND, url=f"https://www.instagram.com/p/{i:04d}/") for i in range(20)]
    msgs = dm_messages("Overnight: 20 giveaways", finds, max_messages=6)
    assert 2 <= len(msgs) <= 6
    assert all(len(m) <= DM_MAX for m in msgs)
    assert msgs[0].startswith("Overnight: 20 giveaways\n\n@brand")
    assert sum(m.count("instagram.com/p/") for m in msgs) == 20


def test_overflow_points_to_the_list_file():
    finds = [dict(FIND, url=f"https://www.instagram.com/p/{i:04d}/") for i in range(40)]
    msgs = dm_messages("t", finds, max_messages=2)
    assert len(msgs) == 2 and all(len(m) <= DM_MAX for m in msgs)
    shown = sum(m.count("instagram.com/p/") for m in msgs)
    assert msgs[-1].endswith(f"+{40 - shown} more in giveaways.md")


class FakeSender:
    def __init__(self, logged_in=True):
        self.logged_in = logged_in
        self.sent = None
        self.thread_url = "https://www.instagram.com/direct/t/999/"
        self.closed = False

    def start(self):
        pass

    def close(self):
        self.closed = True

    def is_logged_in(self):
        return self.logged_in

    def send_all(self, messages, thread_url=None):
        self.sent = (messages, thread_url)
        return len(messages)


def test_notifier_sends_dm_and_remembers_chat(tmp_path):
    sender = FakeSender()
    cfg = Notifications(desktop=False, instagram_dm_to="main_me", instagram_dm_profile=str(tmp_path / "p"),
                        list_file=str(tmp_path / "g.md"))
    n = Notifier(cfg, dm_sender_factory=lambda: sender)
    assert n.send_finds([FIND], "New giveaways (09:00)") == ["list_file", "instagram_dm"]
    assert sender.sent[0][0].startswith("New giveaways (09:00)\n\n@brand")
    assert sender.closed
    assert (tmp_path / "p" / "giveaway_bot_chat_url.txt").read_text() == sender.thread_url
    # next time the saved chat is reused
    sender2 = FakeSender()
    Notifier(cfg, dm_sender_factory=lambda: sender2).send_finds([FIND], "x")
    assert sender2.sent[1] == sender.thread_url


def test_logged_out_sender_falls_back_to_other_channels(tmp_path):
    sender = FakeSender(logged_in=False)
    cfg = Notifications(desktop=False, instagram_dm_to="main_me", instagram_dm_profile=str(tmp_path / "p"),
                        list_file=str(tmp_path / "g.md"))
    assert Notifier(cfg, dm_sender_factory=lambda: sender).send_finds([FIND], "x") == ["list_file"]
    assert sender.closed


# --- browser flow on fake pages -----------------------------------------------------------

pw = pytest.importorskip("playwright.sync_api")

PROFILE = """<html><body><main><header><a href="/main_me/">main_me</a>
<div role="button" id="m">Message</div></header></main>
<script>document.getElementById('m').onclick = () => { location.href = '/direct/t/12345/'; };</script>
</body></html>"""

CHAT = """<html><body><main>
<div id="log"></div>
<div role="textbox" contenteditable="true" aria-label="Message" id="box"></div>
</main><script>
const box = document.getElementById('box');
box.addEventListener('keydown', e => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    const d = document.createElement('div');
    d.className = 'msg';
    d.style.whiteSpace = 'pre-wrap';
    d.textContent = box.innerText;
    document.getElementById('log').appendChild(d);
    box.innerHTML = '';
  }
});
</script></body></html>"""


def _route(route):
    path = re.sub(r"^https://www\.instagram\.com", "", route.request.url)
    pages = {"/": "<html><body>feed</body></html>", "/main_me/": PROFILE, "/direct/t/12345/": CHAT}
    route.fulfill(status=200, content_type="text/html", body=pages.get(path, "<html>?</html>"))


@pytest.fixture
def sender():
    with pw.sync_playwright() as p:
        kwargs = {"headless": True}
        if os.path.exists("/opt/pw-browsers/chromium"):
            kwargs["executable_path"] = "/opt/pw-browsers/chromium"
        try:
            browser = p.chromium.launch(**kwargs)
        except Exception as e:  # pragma: no cover
            pytest.skip(f"Chromium not available: {e}")
        page = browser.new_page()
        page.route("**/*", lambda r: _route(r) if "instagram.com" in r.request.url else r.abort())
        s = DMSender("unused", "@main_me", typing_delay_ms=(0, 1))
        s.page = page
        s._pause = lambda lo, hi: None
        yield s
        browser.close()


def test_opens_chat_from_profile_and_types_messages(sender):
    n = sender.send_all(["Hello\nline two", "second message"])
    assert n == 2
    assert sender.thread_url == "https://www.instagram.com/direct/t/12345/"
    msgs = sender.page.locator(".msg").all_inner_texts()
    assert msgs == ["Hello\nline two", "second message"]


def test_reuses_saved_chat_url(sender):
    sender.send_all(["hi"], thread_url="https://www.instagram.com/direct/t/12345/")
    assert sender.page.locator(".msg").all_inner_texts() == ["hi"]
