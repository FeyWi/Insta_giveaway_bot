"""Read-only browser access to instagram.com using Playwright.

The bot never clicks like, follow, comment or anything else that changes your
account. It only scrolls a feed and opens posts to read their captions.

You log in once by hand with ``python -m giveaway_bot login``; the session
cookie is kept in ``user_data_dir`` and your password is never stored by the
bot. Instagram changes its markup often; the selectors are at the top of this
file so they are easy to fix.
"""

from __future__ import annotations

import logging
import random
import re
import time
from dataclasses import dataclass

log = logging.getLogger(__name__)

BASE = "https://www.instagram.com"

POST_LINKS = 'a[href*="/p/"], a[href*="/reel/"]'
CAPTION = "article h1, main h1"
OWNER_LINK = "article header a[href^='/'], main header a[href^='/']"
BLOCK_TEXTS = [
    "Try Again Later",
    "Action Blocked",
    "We restrict certain activity",
    "Versuche es später noch einmal",
    "Réessayez plus tard",
    "approve the login to continue",  # login checkpoint: approve on your phone
    "Check your notifications on another device",
]
NOT_FOUND_TEXTS = ["Sorry, this page isn't available", "Diese Seite ist leider nicht verfügbar"]

_SHORTCODE = re.compile(r"/(?:p|reel)/([A-Za-z0-9_-]+)")
_OG_DESC = re.compile(r'^.*? - (?P<owner>[A-Za-z0-9._]+) on [^:]+: "(?P<caption>.*)"\.?$', re.DOTALL)


class ActionBlocked(Exception):
    """Instagram showed a 'try again later' / 'action blocked' warning."""


@dataclass
class Post:
    shortcode: str
    owner: str | None
    caption: str
    posted_at: str | None = None  # ISO timestamp from the page
    exists: bool = True


class InstagramClient:
    def __init__(self, user_data_dir: str, headless: bool = False, delays=None):
        self.user_data_dir = user_data_dir
        self.headless = headless
        self.delays = delays
        self._pw = None
        self._ctx = None
        self.page = None

    # lifecycle ---------------------------------------------------------------
    def start(self) -> None:
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._ctx = self._pw.chromium.launch_persistent_context(
            self.user_data_dir,
            headless=self.headless,
            locale="en-US",
            viewport={"width": 1280, "height": 900},
        )
        self.page = self._ctx.pages[0] if self._ctx.pages else self._ctx.new_page()

    def close(self) -> None:
        if self._ctx:
            self._ctx.close()
        if self._pw:
            self._pw.stop()

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *exc):
        self.close()

    # helpers -----------------------------------------------------------------
    def _pause(self, lo: float, hi: float) -> None:
        time.sleep(random.uniform(lo, hi))

    def _goto(self, url: str) -> None:
        self.page.goto(url, wait_until="domcontentloaded")
        self._pause(2.0, 4.0)
        for text in BLOCK_TEXTS:
            if self.page.get_by_text(text, exact=False).count():
                raise ActionBlocked(text)

    def is_logged_in(self) -> bool:
        self._goto(BASE + "/")
        return "/accounts/login" not in self.page.url and not self.page.locator(
            'input[name="password"]'
        ).count()

    def login_interactively(self) -> None:
        self._goto(BASE + "/accounts/login/")
        input("Log in to Instagram in the browser window, then press Enter here... ")
        if not self.is_logged_in():
            raise SystemExit("Still not logged in. Try again.")

    # reading -----------------------------------------------------------------
    def collect_shortcodes(
        self, feed: str, hashtags: list[str], max_posts: int, skip=lambda code: False
    ) -> list[str]:
        """Scroll the chosen feed like a person and return up to ``max_posts`` new
        post shortcodes (``skip(code)`` true = already looked at, not counted).

        Everything is collected before any post is opened, because opening a post
        navigates away from the feed.
        """
        if feed == "hashtags":
            urls = [f"{BASE}/explore/tags/{t.lstrip('#')}/" for t in hashtags]
        elif feed == "explore":
            urls = [f"{BASE}/explore/"]
        else:
            urls = [BASE + "/"]

        codes: list[str] = []
        per_source = max(1, max_posts // len(urls))
        d = self.delays
        for url in urls:
            self._goto(url)
            found_here, idle_scrolls = 0, 0
            while found_here < per_source and idle_scrolls < 6:
                hrefs = self.page.eval_on_selector_all(
                    POST_LINKS, "els => els.map(e => e.getAttribute('href'))"
                )
                added = 0
                for href in hrefs:
                    m = _SHORTCODE.search(href or "")
                    code = m.group(1) if m else None
                    if code and code not in codes and not skip(code) and found_here < per_source:
                        codes.append(code)
                        found_here += 1
                        added += 1
                idle_scrolls = 0 if added else idle_scrolls + 1
                if found_here >= per_source:
                    break
                self.page.mouse.wheel(0, random.randint(500, 1100))
                if d:
                    self._pause(d.scroll_min, d.scroll_max)
                else:
                    self._pause(1.5, 4.0)
        log.info("Collected %d new posts from %s", len(codes), feed)
        return codes

    def open_post(self, shortcode: str) -> Post:
        self._goto(f"{BASE}/p/{shortcode}/")
        if any(self.page.get_by_text(t, exact=False).count() for t in NOT_FOUND_TEXTS):
            return Post(shortcode, None, "", exists=False)

        owner, caption = None, ""
        og = self.page.locator('meta[property="og:description"]')
        if og.count():
            m = _OG_DESC.match((og.first.get_attribute("content") or "").strip())
            if m:
                owner, caption = m.group("owner"), m.group("caption")

        h1 = self.page.locator(CAPTION)
        if h1.count():
            text = h1.first.inner_text().strip()
            if len(text) > len(caption):
                caption = text
        if owner is None:
            link = self.page.locator(OWNER_LINK)
            if link.count():
                owner = (link.first.get_attribute("href") or "").strip("/").split("/")[0] or None

        posted_at = None
        t = self.page.locator(
            f'a[href*="/p/{shortcode}"] time[datetime], article time[datetime], main time[datetime]'
        )
        if t.count():
            posted_at = t.first.get_attribute("datetime")
        return Post(shortcode, owner, caption, posted_at)
