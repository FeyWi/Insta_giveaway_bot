"""Send the found giveaways as Instagram direct messages from a second account.

This is the only part of the bot that types or clicks. It runs in its own
browser profile (logged in as your second account), opens the chat with your
main account and types each message at a human pace. Giveaways are bundled
into a few messages per send instead of one per giveaway.

Tip: follow the second account from your main account and accept its first
message, otherwise the DMs land in "Message requests".
"""

from __future__ import annotations

import logging
import random
from datetime import date

from .instagram import BASE, BLOCK_TEXTS, ActionBlocked, InstagramClient

log = logging.getLogger(__name__)

DM_MAX = 900  # Instagram allows 1000 characters per message; keep some room

MESSAGE_BUTTON = ["Message", "Nachricht senden", "Envoyer un message"]
MESSAGE_BOX = ["Message", "Nachricht", "Votre message"]


def dm_line(find: dict) -> str:
    """A compact, one-giveaway block for a DM."""
    steps = []
    if find.get("follow"):
        steps.append("follow " + " ".join("@" + a for a in find["follow"]))
    if find.get("like"):
        steps.append("like")
    n = find.get("friends_to_tag") or 0
    if n:
        steps.append(f"tag {n}")
    elif find.get("comment"):
        steps.append("comment")
    if find.get("also_asks"):
        steps.append("+ " + ", ".join(s.replace("_", " ") for s in find["also_asks"]))
    url = find["url"].replace("https://www.", "")
    head = f"@{find.get('owner') or '?'} {url}"
    if find.get("ends"):
        head += " (ends " + date.fromisoformat(find["ends"]).strftime("%d %b") + ")"
    out = head + ("\n" + " · ".join(steps) if steps else "")
    return out + ("\ncomment: " + find["comment_text"] if find.get("comment_text") else "")


def dm_messages(title: str, finds: list[dict], max_messages: int) -> list[str]:
    """Bundle giveaways into at most ``max_messages`` messages of up to DM_MAX characters.
    What doesn't fit is summarised in a last line pointing to the list file."""
    messages, cur = [], title
    for i, f in enumerate(finds):
        block = dm_line(f)[:DM_MAX]
        if len(cur) + 2 + len(block) <= DM_MAX:
            cur += "\n\n" + block
            continue
        messages.append(cur)
        if len(messages) == max_messages:
            rest = len(finds) - i
            messages[-1] = _with_tail(messages[-1], f"+{rest} more in giveaways.md")
            return messages
        cur = block
    messages.append(cur)
    return messages


def _with_tail(msg: str, tail: str) -> str:
    while len(msg) + 2 + len(tail) > DM_MAX and "\n\n" in msg:
        msg = msg.rsplit("\n\n", 1)[0]
    return msg + "\n\n" + tail


class DMSender(InstagramClient):
    """Browser session of the second account. Reuses login and page helpers."""

    def __init__(self, user_data_dir: str, recipient: str, headless: bool = False,
                 typing_delay_ms: tuple[int, int] = (40, 120)):
        super().__init__(user_data_dir, headless=headless)
        self.recipient = recipient.lstrip("@")
        self.typing_delay_ms = typing_delay_ms
        self.thread_url: str | None = None

    def open_chat(self, thread_url: str | None = None) -> str:
        """Open the chat with the recipient. Returns the chat's URL so it can be reused."""
        if thread_url:
            self._goto(thread_url)
            if self._box().count():
                self.thread_url = thread_url
                return thread_url
        self._goto(f"{BASE}/{self.recipient}/")
        header = self.page.locator("header")
        for label in MESSAGE_BUTTON:
            btn = header.get_by_role("button", name=label, exact=True)
            if not btn.count():
                btn = header.get_by_role("link", name=label, exact=True)
            if btn.count():
                btn.first.click()
                self.page.wait_for_url("**/direct/t/**", timeout=20000)
                self._pause(2.0, 4.0)
                if not self._box().count():
                    raise RuntimeError("chat opened, but the message box wasn't found")
                self.thread_url = self.page.url
                return self.thread_url
        raise RuntimeError(f"no Message button on @{self.recipient}'s profile")

    def _box(self):
        sel = ", ".join(
            f'div[role="textbox"][aria-label^="{l}"], textarea[placeholder^="{l}"]' for l in MESSAGE_BOX
        )
        return self.page.locator(sel)

    def send(self, text: str) -> bool:
        """Type one message slowly and send it. Line breaks use Shift+Enter, like a person would."""
        box = self._box().first
        box.click()
        self._pause(0.5, 1.5)
        lo, hi = self.typing_delay_ms
        for i, line in enumerate(text.split("\n")):
            if i:
                self.page.keyboard.press("Shift+Enter")
            if line:
                self.page.keyboard.type(line, delay=random.randint(lo, hi))
        self._pause(0.8, 2.0)
        self.page.keyboard.press("Enter")
        self._pause(2.0, 4.0)
        self._check_warnings()
        # Sent when the box is empty again
        is_textarea = box.evaluate("e => e.tagName") == "TEXTAREA"
        left = box.input_value() if is_textarea else box.inner_text()
        return left.strip() == ""

    def _check_warnings(self) -> None:
        for t in BLOCK_TEXTS:
            if self.page.get_by_text(t, exact=False).count():
                raise ActionBlocked(t)

    def send_all(self, messages: list[str], thread_url: str | None = None) -> int:
        """Send messages with pauses in between. Returns how many were sent."""
        self.open_chat(thread_url)
        sent = 0
        for i, msg in enumerate(messages):
            if i:
                self._pause(20, 60)
            if not self.send(msg):
                log.warning("message %d didn't seem to send; stopping", i + 1)
                break
            sent += 1
        return sent
