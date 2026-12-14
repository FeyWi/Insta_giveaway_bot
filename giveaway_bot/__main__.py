"""Command line entry point: ``python -m giveaway_bot {login,scan,watch,check}``."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime

from .config import load_config
from .detector import plan_entry
from .finder import GiveawayFinder
from .instagram import ActionBlocked
from .notify import Notifier, describe
from .state import State

log = logging.getLogger("giveaway_bot")


class NotLoggedIn(Exception):
    pass


def run_scan(cfg, state: State, max_posts: int | None):
    from .instagram import InstagramClient

    with InstagramClient(cfg.user_data_dir, headless=cfg.headless, delays=cfg.delays) as client:
        if not client.is_logged_in():
            raise NotLoggedIn("Not logged in to Instagram. Run: python -m giveaway_bot login")
        return GiveawayFinder(client, cfg, state).scan(max_posts)


def make_jobs(cfg, state: State, notifier: Notifier, scan_fn):
    """The two jobs `watch` runs: a scan, and the morning digest."""

    def scan_job(max_posts: int, night: bool) -> None:
        try:
            summary = scan_fn(cfg, state, max_posts)
        except (NotLoggedIn, ActionBlocked) as e:
            log.error("%s", e)
            notifier.alert("Giveaway bot", str(e))
            return
        if summary.stopped_because and "warning" in summary.stopped_because:
            notifier.alert("Giveaway bot", summary.stopped_because)
        if night:
            state.pending.extend(summary.found)
            state.save()
            if summary.found:
                log.info("%d giveaways kept for the morning digest", len(summary.found))
        elif summary.found:
            notifier.send_finds(summary.found, f"New giveaways ({datetime.now():%H:%M})")

    def digest_job() -> None:
        if not state.pending:
            return
        n = len(state.pending)
        notifier.send_finds(state.pending, f"Overnight: {n} giveaway{'s' if n > 1 else ''}")
        state.pending = []
        state.save()

    return scan_job, digest_job


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="giveaway_bot", description="Find Instagram giveaways and send them to you (read-only)."
    )
    parser.add_argument("-c", "--config", default="config.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)

    login = sub.add_parser("login", help="open a browser window and log in to Instagram once")
    login.add_argument("--sender", action="store_true",
                       help="log in the second account that sends you the DMs")
    scan = sub.add_parser("scan", help="scan the feed once and send the giveaways found")
    scan.add_argument("--no-send", action="store_true", help="only print them, don't notify")
    scan.add_argument("--posts", type=int, default=None, help="how many posts to read (default from config)")
    sub.add_parser("watch", help="keep running: night scans with a morning digest, hourly scans by day")
    top = sub.add_parser("top", help="send the best giveaways found in the last hours, per category")
    top.add_argument("--hours", type=float, default=8)
    check = sub.add_parser("check", help="test the caption reader on a text, no browser")
    check.add_argument("caption", help="caption text, or - to read from stdin")
    check.add_argument("--owner", default=None)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )

    if args.cmd == "check":
        caption = sys.stdin.read() if args.caption == "-" else args.caption
        print(plan_entry(caption, args.owner))
        return 0

    cfg = load_config(args.config)

    if args.cmd == "login":
        from .instagram import InstagramClient

        profile = cfg.notifications.instagram_dm_profile if args.sender else cfg.user_data_dir
        if args.sender:
            print("Log in with your SECOND account (the one that sends you the DMs).")
        with InstagramClient(profile, headless=False) as client:
            client.login_interactively()
        print("Logged in. The session is saved in", profile)
        return 0

    state = State(cfg.state_file)
    notifier = Notifier(cfg.notifications, headless=cfg.headless)

    if args.cmd == "top":
        from .top import recent_finds, top_blocks

        finds = recent_finds(state.processed, state.clock() - args.hours * 3600)
        urls = {f["url"] for f in finds}
        # night finds still waiting for the morning digest count too
        finds += [f for f in state.pending if f["url"] not in urls]
        blocks = top_blocks(finds)
        print("\n\n".join(blocks) or "No giveaways in those categories.")
        if blocks:
            notifier._append_list_file("Top giveaways", blocks)
            notifier._telegram(f"Top giveaways of the last {args.hours:g} hours", blocks)
        return 0

    if args.cmd == "scan":
        try:
            summary = run_scan(cfg, state, args.posts)
        except NotLoggedIn as e:
            print(e, file=sys.stderr)
            return 1
        for f in summary.found:
            print(describe(f), end="\n\n")
        print(f"Read {summary.scanned} posts, found {len(summary.found)} giveaways.")
        if summary.skipped:
            print("Skipped:", ", ".join(f"{k} ({v})" for k, v in summary.skipped.items()))
        if summary.stopped_because:
            print("Stopped early:", summary.stopped_because)
        if summary.found and not args.no_send:
            notifier.send_finds(summary.found, f"New giveaways ({datetime.now():%H:%M})")
        return 0

    # watch
    from .scheduler import Scheduler

    scan_job, digest_job = make_jobs(cfg, state, notifier, run_scan)
    try:
        Scheduler(cfg.schedule, scan_job, digest_job).forever()
    except KeyboardInterrupt:
        print("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
