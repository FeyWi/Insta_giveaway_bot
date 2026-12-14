"""Send found giveaways to you.

Channels, all optional and combinable:
* list file: every giveaway is appended to ``giveaways.md`` (always on).
* desktop: a short system notification on the computer running the bot
  (macOS: osascript, Linux: notify-send, Windows: a PowerShell balloon).
* ntfy: push to your phone via the free ntfy app (https://ntfy.sh). Pick a
  long, random topic name; anyone who knows it can read the messages.
* Instagram DM: from a second Instagram account to your main one, typed in the
  browser at a human pace (see ``dm.py``).
* Telegram: a message from your own Telegram bot (token from @BotFather).
"""

from __future__ import annotations

import json
import logging
import os
import platform
import shutil
import subprocess
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from .config import Notifications

log = logging.getLogger(__name__)

TELEGRAM_MAX = 4000  # Telegram allows 4096 characters per message
NTFY_MAX = 3800  # ntfy allows 4096 bytes per message body


def describe(find: dict) -> str:
    """One giveaway as a few readable lines."""
    steps = []
    if find.get("follow"):
        steps.append("follow " + ", ".join("@" + a for a in find["follow"]))
    if find.get("like"):
        steps.append("like")
    n = find.get("friends_to_tag") or 0
    if n:
        steps.append(f"tag {n} friend{'s' if n > 1 else ''}")
    elif find.get("comment"):
        steps.append("comment")
    lines = [f"@{find.get('owner') or '?'}: {find['url']}"]
    if steps:
        lines.append("  To enter: " + ", ".join(steps))
    if find.get("also_asks"):
        lines.append("  Also asks for: " + ", ".join(s.replace("_", " ") for s in find["also_asks"]))
    if find.get("ends"):
        lines.append("  Ends: " + date.fromisoformat(find["ends"]).strftime("%a %d %b %Y"))
    if find.get("comment_text"):
        lines.append("  Comment: " + find["comment_text"])
    return "\n".join(lines)


# Prize category -> caption word starts (EN/DE/FR). First match wins, so the
# more specific categories come first. Matched at the start of a word.
CATEGORIES = {
    "Sport": ["cycling", "radsport", "rennrad", "fahrrad", "bike", "e-bike", "mtb", "vélo", "velo", "cyclisme",
              "running", "runner", "laufen", "läufer", "laufschuh", "marathon", "course à pied", "trail", "jogging", "garmin", "trikot", "jersey", "maillot", "swift", "wahoo", "strava"],
    "Coffee & kitchen": ["kaffeemaschine", "kaffeevollautomat", "siebträger", "espresso", "coffee machine",
                         "machine à café", "delonghi", "de'longhi", "jura ", "nespresso", "thermomix", "kitchenaid",
                         "airfryer", "air fryer", "heißluftfritteuse", "küchenmaschine", "monsieur cuisine", "blender",
                         "mixer", "toaster", "wasserkocher", "kitchen gadget", "küchengerät"],
    "Gaming": ["playstation", "ps5", "xbox", "nintendo", "switch 2", "gaming", "gamer", "steam", "controller", "konsole", "console"],
    "Tech": ["iphone", "ipad", "macbook", "airpods", "samsung", "galaxy", "laptop", "smartphone", "handy", "tablet",
             "kopfhörer", "headphone", "earbuds", "speaker", "lautsprecher", "smartwatch", "apple watch", "kamera",
             "camera", "drone", "tech", "écouteurs", "ordinateur", "téléphone", "tv ", "fernseher", "dyson"],
    "Luxury": ["diamond", "diamant", "rolex", "omega ", "cartier", "tag heuer", "tissot", "luxury", "luxus", "gold ",
               "watch", "uhr", "montre", "schmuck", "jewel", "bijou", "ring "],
    "Beauty": ["beauty", "makeup", "make-up", "skincare", "hautpflege", "kosmetik", "cosmetic", "cosmétique",
               "parfum", "perfume", "lipstick", "serum", "sérum", "nail", "nagel", "hair", "haar", "cheveux", "soin"],
    "Fashion": ["fashion", "mode", "sneaker", "schuh", "shoe", "chaussure", "hoodie", "shirt", "jacke", "jacket",
                "veste", "outfit", "kleid", "dress", "robe", "watch", "uhr", "montre", "schmuck", "jewel", "bijou",
                "bag", "tasche", "sac "],
    "Food & drink": ["food", "snack", "chocolate", "schokolade", "chocolat", "coffee", "kaffee", "café", "wine",
                     "wein", "vin ", "beer", "bier", "recipe", "rezept", "cuisine", "küche", "kitchen", "essen"],
    "Travel": ["travel", "trip", "reise", "urlaub", "voyage", "hotel", "flight", "flug", "vol ", "vacation",
               "vacances", "wochenende", "weekend"],
    "Home": ["home", "deko", "decor", "déco", "möbel", "furniture", "meuble", "wohnen", "maison", "garden",
             "garten", "jardin", "candle", "kerze", "bougie"],
    "Kids": ["kids", "kinder", "baby", "enfant", "toy", "spielzeug", "jouet", "lego"],
    "Pets": ["dog", "hund", "chien", "cat ", "katze", "chat ", "pet "],
    "Vouchers & cash": ["gutschein", "voucher", "gift card", "giftcard", "carte cadeau", "bon d'achat", "cash",
                        "bargeld", "paypal", "€", "$"],
}


def category(find: dict) -> str:
    """The prize category of a giveaway, guessed from its caption, or "Other"."""
    text = " " + " ".join((find.get("caption") or "").lower().split()) + " "
    for name, words in CATEGORIES.items():
        for w in words:
            i = text.find(w)
            # word start: preceded by a non-letter (or the word is a symbol like €)
            while i != -1:
                if not text[i - 1].isalpha() or not w[0].isalpha():
                    return name
                i = text.find(w, i + 1)
    return "Other"


def grouped_blocks(finds: list[dict]) -> list[str]:
    """describe() blocks sorted by category, each group's first block headed by its name."""
    groups: dict[str, list[str]] = {}
    for f in finds:
        groups.setdefault(category(f), []).append(describe(f))
    order = [*CATEGORIES, "Other"]
    out = []
    for name in sorted(groups, key=order.index):
        first, *rest = groups[name]
        out += [f"🏷 {name.upper()} ({len(groups[name])})\n{first}", *rest]
    return out


def chunks(blocks: list[str], limit: int) -> list[str]:
    """Join blocks with blank lines into messages no longer than ``limit``."""
    out, cur = [], ""
    for b in blocks:
        b = b[:limit]
        if cur and len(cur) + 2 + len(b) > limit:
            out.append(cur)
            cur = b
        else:
            cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        out.append(cur)
    return out


class Notifier:
    def __init__(self, cfg: Notifications, opener=urllib.request.urlopen, run=subprocess.run,
                 dm_sender_factory=None, headless: bool = False):
        self.cfg = cfg
        self.opener = opener
        self.run = run
        self.headless = headless
        self.dm_sender_factory = dm_sender_factory or self._default_dm_sender

    def _default_dm_sender(self):
        from .dm import DMSender

        return DMSender(self.cfg.instagram_dm_profile, self.cfg.instagram_dm_to, headless=self.headless)

    def send_finds(self, finds: list[dict], title: str) -> list[str]:
        """Send a list of giveaways everywhere that's configured. Returns the channels that worked."""
        if not finds:
            return []
        blocks = [describe(f) for f in finds]
        self._append_list_file(title, blocks)
        sent = ["list_file"]
        short = f"{len(finds)} new giveaway{'s' if len(finds) > 1 else ''}"
        channels = [
            ("instagram_dm", lambda: self._instagram_dm(title, finds)),
            ("desktop", lambda: self._desktop(title, f"{short}. See {self.cfg.list_file}")),
            ("ntfy", lambda: self._ntfy(title, blocks, finds[0]["url"])),
            ("telegram", lambda: self._telegram(title, grouped_blocks(finds))),
        ]
        for name, fn in channels:
            try:
                if fn():
                    sent.append(name)
            except Exception as e:  # one broken channel must not stop the others
                log.error("sending via %s failed: %s", name, e)
        log.info("%s sent via %s", short, ", ".join(sent))
        return sent

    def alert(self, title: str, body: str) -> None:
        """A short message on desktop and Telegram, e.g. when the login expired."""
        for name, fn in (("desktop", lambda: self._desktop(title, body)),
                         ("telegram", lambda: self._telegram(title, [body]))):
            try:
                fn()
            except Exception as e:
                log.error("%s alert failed: %s", name, e)

    def _append_list_file(self, title: str, blocks: list[str]) -> None:
        path = Path(self.cfg.list_file)
        with path.open("a", encoding="utf-8") as f:
            f.write(f"\n## {title}\n\n")
            for b in blocks:
                first, *rest = b.split("\n")
                f.write(f"- {first}\n")
                for line in rest:
                    f.write(f"  - {line.strip()}\n")

    def _desktop(self, title: str, body: str) -> bool:
        if not self.cfg.desktop:
            return False
        system = platform.system()
        if system == "Darwin":
            script = f"display notification {json.dumps(body)} with title {json.dumps(title)}"
            self.run(["osascript", "-e", script], check=True, timeout=10)
            return True
        if system == "Linux" and shutil.which("notify-send"):
            self.run(["notify-send", title, body], check=True, timeout=10)
            return True
        if system == "Windows":
            ps = (
                "[reflection.assembly]::loadwithpartialname('System.Windows.Forms') | Out-Null;"
                "$n = New-Object System.Windows.Forms.NotifyIcon;"
                "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true;"
                "$n.ShowBalloonTip(10000, $env:GB_TITLE, $env:GB_BODY, 'Info'); Start-Sleep 11"
            )
            env = dict(os.environ, GB_TITLE=title, GB_BODY=body)
            subprocess.Popen(["powershell", "-NoProfile", "-Command", ps], env=env)
            return True
        return False

    def _instagram_dm(self, title: str, finds: list[dict]) -> bool:
        if not self.cfg.instagram_dm_to:
            return False
        from .dm import dm_messages

        messages = dm_messages(title, finds, self.cfg.instagram_dm_max_messages)
        thread_file = Path(self.cfg.instagram_dm_profile) / "giveaway_bot_chat_url.txt"
        thread_url = thread_file.read_text().strip() if thread_file.exists() else None
        sender = self.dm_sender_factory()
        sender.start()
        try:
            if not sender.is_logged_in():
                raise RuntimeError("second account isn't logged in: run `python -m giveaway_bot login --sender`")
            sent = sender.send_all(messages, thread_url)
            if sender.thread_url:
                thread_file.parent.mkdir(parents=True, exist_ok=True)
                thread_file.write_text(sender.thread_url)
        finally:
            sender.close()
        return sent == len(messages)

    def _ntfy(self, title: str, blocks: list[str], first_url: str) -> bool:
        if not self.cfg.ntfy_topic:
            return False
        url = f"{self.cfg.ntfy_server.rstrip('/')}/{urllib.parse.quote(self.cfg.ntfy_topic)}"
        for i, body in enumerate(chunks(blocks, NTFY_MAX)):
            headers = {"Title": title.encode("ascii", "ignore").decode().strip() or "Giveaways", "Tags": "gift"}
            if i == 0 and len(blocks) == 1:
                headers["Click"] = first_url
            req = urllib.request.Request(url, data=body.encode("utf-8"), headers=headers, method="POST")
            with self.opener(req, timeout=15) as resp:
                if not 200 <= resp.status < 300:
                    return False
        return True

    def _telegram(self, title: str, blocks: list[str]) -> bool:
        if not (self.cfg.telegram_bot_token and self.cfg.telegram_chat_id):
            return False
        api = f"https://api.telegram.org/bot{self.cfg.telegram_bot_token}/sendMessage"
        for i, body in enumerate(chunks(blocks, TELEGRAM_MAX - len(title) - 2)):
            text = f"{title}\n\n{body}" if i == 0 else body
            data = urllib.parse.urlencode(
                {"chat_id": self.cfg.telegram_chat_id, "text": text, "disable_web_page_preview": "true"}
            ).encode()
            req = urllib.request.Request(api, data=data, method="POST")
            with self.opener(req, timeout=15) as resp:
                if not 200 <= resp.status < 300:
                    return False
        return True
