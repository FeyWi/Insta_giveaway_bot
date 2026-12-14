"""Scan the feed and collect giveaways for you to enter yourself."""

from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .config import Config
from .deadline import caption_deadline
from .detector import plan_entry, suggested_comment
from .instagram import ActionBlocked
from .notify import category
from .state import State

log = logging.getLogger(__name__)

POST_URL = "https://www.instagram.com/p/{}/"


@dataclass
class ScanSummary:
    scanned: int = 0
    found: list[dict] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    stopped_because: str | None = None

    def skip(self, reason: str) -> None:
        self.skipped[reason] = self.skipped.get(reason, 0) + 1


class GiveawayFinder:
    def __init__(self, client, config: Config, state: State, sleep=time.sleep, rng=None):
        self.client = client
        self.cfg = config
        self.state = state
        self.sleep = sleep
        self.rng = rng or random.Random()

    def scan(self, max_posts: int | None = None) -> ScanSummary:
        cfg = self.cfg
        summary = ScanSummary()
        budget = min(max_posts or cfg.max_posts_to_scan, self.state.opens_left(cfg.limits))
        if budget <= 0:
            summary.stopped_because = "hourly/daily limit for opened posts reached"
            log.info(summary.stopped_because)
            return summary
        try:
            codes = self.client.collect_shortcodes(cfg.feed, cfg.hashtags, budget, skip=self.state.seen)
            for i, code in enumerate(codes):
                if i:
                    d = cfg.delays
                    self.sleep(self.rng.uniform(d.between_posts_min, d.between_posts_max))
                summary.scanned += 1
                find = self.check_post(code, summary)
                if find:
                    summary.found.append(find)
        except ActionBlocked as e:
            summary.stopped_because = f"Instagram showed a warning ({e}). Pausing is wise: wait at least a day."
            log.error(summary.stopped_because)
        finally:
            self.state.save()
        log.info(
            "Scan done: %d posts read, %d giveaways found%s",
            summary.scanned, len(summary.found),
            f", skipped {summary.skipped}" if summary.skipped else "",
        )
        return summary

    def check_post(self, code: str, summary: ScanSummary) -> dict | None:
        cfg = self.cfg
        post = self.client.open_post(code)
        self.state.record_open()
        if not post.exists:
            self.state.mark(code, "missing")
            return None
        plan = plan_entry(post.caption, post.owner, cfg.extra_giveaway_keywords)
        if not plan.is_giveaway:
            self.state.mark(code, "not_giveaway")
            return None

        reason = None
        deadline = caption_deadline(post.caption, post.posted_at, self.state.clock())
        if post.owner and post.owner.lower() in cfg.blocked_accounts:
            reason = "blocked account"
        elif plan.looks_like_scam and cfg.skip_scam_like:
            reason = "looks like a scam"
        elif cfg.skip_ended and deadline and deadline.timestamp() < self.state.clock():
            reason = "already ended"
        if reason:
            log.info("Skipping giveaway %s by @%s: %s", code, post.owner, reason)
            summary.skip(reason)
            self.state.mark(code, "skipped", reason=reason)
            return None

        find = {
            "shortcode": code,
            "url": POST_URL.format(code),
            "owner": post.owner,
            "follow": [a for a in plan.accounts_to_follow if a not in cfg.blocked_accounts],
            "like": plan.like,
            "friends_to_tag": plan.friends_to_tag,
            "comment": plan.comment_required,
            "also_asks": plan.unsupported,
            "comment_text": suggested_comment(
                post.caption, plan.friends_to_tag, plan.comment_required, cfg.friends_to_tag
            ),
            "ends": deadline.date().isoformat() if deadline else None,
            "caption": post.caption[:300],
            "found_at": datetime.fromtimestamp(self.state.clock(), timezone.utc).isoformat(),
        }
        if category(find) in cfg.skip_categories:
            summary.skip("unwanted category")
            self.state.mark(code, "skipped", reason="unwanted category")
            return None
        log.info("Giveaway by @%s: %s", post.owner, find["url"])
        self.state.mark(code, "giveaway", **{k: v for k, v in find.items() if k != "shortcode"})  # whole find, so `top` can rank it later
        return find
