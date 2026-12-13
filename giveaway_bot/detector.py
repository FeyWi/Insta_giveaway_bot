"""Decide whether a caption is a giveaway and work out what it asks entrants to do.

Everything in here is pure text processing so it can be unit-tested without a
browser. Keywords cover English, German and French since those are the most
common languages for giveaways in the feed this bot was written for; extend
them in ``config.yaml`` (``extra_giveaway_keywords``) if you need more.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

GIVEAWAY_KEYWORDS = [
    "giveaway",
    "give away",
    "gewinnspiel",
    "verlosung",
    "verlosen",
    "concours",
    "jeu-concours",
    "jeu concours",
    "à gagner",
    "a gagner",
    "win a",
    "chance to win",
    "gewinnen",
    "sorteo",
    "contest",
]

# Words that show up in real giveaways' entry rules. A caption needs at least one
# of these on top of a giveaway keyword, which filters out posts that merely
# mention the word "giveaway" (e.g. "giveaway coming soon!").
ENTRY_HINTS = [
    "follow",
    "folge",
    "folgt",
    "abonniere",
    "suivre",
    "suis ",
    "abonne",
    "like",
    "liken",
    "aime",
    "tag",
    "markier",
    "verlinke",
    "identifie",
    "mentionne",
    "comment",
    "kommentier",
    "commente",
    "to enter",
    "teilnahme",
    "participer",
]

# Phrases that strongly suggest a scam or something the bot must not do.
SCAM_HINTS = [
    "dm us your",
    "send us your",
    "credit card",
    "kreditkarte",
    "carte bancaire",
    "pay shipping",
    "versandkosten",
    "frais de port",
    "click the link to claim",
    "verify your account",
    "whatsapp",
    "telegram",
    "crypto",
    "bitcoin",
]

# Requirements the bot cannot (or is not allowed to) fulfil. They are reported in
# the log so you can do them by hand if you want to.
UNSUPPORTED_HINTS = {
    "story": ["story", "stories"],
    "share": ["share this", "teile", "teilen", "partage", "repost"],
    "save": ["save this", "speicher", "enregistre"],
    "dm": ["dm ", "direct message", "send a message"],
    "link_in_bio": ["link in bio", "link in der bio", "lien en bio"],
}

_NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "ein": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5,
    "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
}

_NUM = r"(\d+|" + "|".join(sorted(_NUMBER_WORDS, key=len, reverse=True)) + r")"

# "tag 2 friends", "tag two of your friends", "markiere 3 Freunde",
# "identifie 2 amis", "mention 3 people"
_TAG_PATTERNS = [
    re.compile(
        r"\b(?:tag|mention|markier\w*|verlink\w*|identifie\w*|mentionne\w*)\s+"
        r"(?:at\s+least\s+|mindestens\s+|au\s+moins\s+)?" + _NUM +
        r"\s+(?:\w+\s+){0,3}?"
        r"(?:friends?|people|persons?|buddies|freund\w*|personen|leute|amis?|amies?|personnes?)\b",
        re.IGNORECASE,
    ),
    # "2 Freunde markieren", "3 amis à identifier"
    re.compile(
        _NUM + r"\s+(?:\w+\s+){0,2}?(?:friends?|freund\w*|personen|amis?|amies?|personnes?)\s+"
        r"(?:\w+\s+){0,2}?(?:tag|markier|verlink|identifi|mention)",
        re.IGNORECASE,
    ),
]
# "tag a friend" / "tag your friends" with no explicit number
_TAG_ANY = re.compile(
    r"\b(?:tag|mention|markier\w*|verlink\w*|identifie\w*|mentionne\w*)\s+"
    r"(?:\w+\s+){0,3}?(?:friends?|people|freund\w*|personen|amis?|amies?|personnes?)\b",
    re.IGNORECASE,
)

_MENTION = re.compile(r"(?<![\w.])@([A-Za-z0-9._]{1,30})(?<!\.)")
_FOLLOW_WORDS = re.compile(
    r"\b(follow\w*|folg\w*|abonnier\w*|abonne\w*|suiv\w*|suis)\b", re.IGNORECASE
)
_LIKE_WORDS = re.compile(r"\b(like\w*|lik\w*|aime\w*|gefällt)\b|❤|♥", re.IGNORECASE)
_COMMENT_WORDS = re.compile(r"\b(comment\w*|kommentier\w*|commente\w*)\b", re.IGNORECASE)


@dataclass
class EntryPlan:
    """What a giveaway asks for, as far as the bot understands it."""

    is_giveaway: bool
    looks_like_scam: bool = False
    like: bool = False
    accounts_to_follow: list[str] = field(default_factory=list)
    friends_to_tag: int = 0
    comment_required: bool = False
    unsupported: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)


def _contains_any(text: str, needles: list[str]) -> bool:
    return any(n in text for n in needles)


def is_giveaway(caption: str, extra_keywords: list[str] | None = None) -> bool:
    text = caption.lower()
    keywords = GIVEAWAY_KEYWORDS + [k.lower() for k in (extra_keywords or [])]
    return _contains_any(text, keywords) and _contains_any(text, ENTRY_HINTS)


def _to_int(token: str) -> int:
    token = token.lower()
    if token.isdigit():
        return int(token)
    return _NUMBER_WORDS.get(token, 1)


def friends_to_tag(caption: str) -> int:
    for pattern in _TAG_PATTERNS:
        m = pattern.search(caption)
        if m:
            return _to_int(m.group(1))
    if _TAG_ANY.search(caption):
        return 1
    return 0


def mentioned_accounts(caption: str) -> list[str]:
    seen: list[str] = []
    for name in _MENTION.findall(caption):
        name = name.lower()
        if name not in seen:
            seen.append(name)
    return seen


def plan_entry(
    caption: str,
    owner: str | None,
    extra_keywords: list[str] | None = None,
    follow_owner: bool = True,
) -> EntryPlan:
    """Read a caption and return the actions needed to enter the giveaway."""
    if not caption or not is_giveaway(caption, extra_keywords):
        return EntryPlan(is_giveaway=False, reasons=["no giveaway keywords + entry rules"])

    text = caption.lower()
    plan = EntryPlan(is_giveaway=True)

    if _contains_any(text, SCAM_HINTS):
        plan.looks_like_scam = True
        plan.reasons.append("caption contains scam-like phrases")

    plan.like = bool(_LIKE_WORDS.search(caption))

    if _FOLLOW_WORDS.search(caption):
        accounts = mentioned_accounts(caption)
        if follow_owner and owner:
            owner_l = owner.lower()
            accounts = [owner_l] + [a for a in accounts if a != owner_l]
        plan.accounts_to_follow = accounts

    plan.friends_to_tag = friends_to_tag(caption)
    plan.comment_required = plan.friends_to_tag > 0 or bool(_COMMENT_WORDS.search(caption))

    for label, hints in UNSUPPORTED_HINTS.items():
        if _contains_any(text, hints):
            plan.unsupported.append(label)

    return plan


_QUESTION = re.compile(r"[^.!?\n]{8,140}\?")


def suggested_comment(caption: str, tags: int, comment_required: bool, friends: list[str]) -> str:
    """A comment to copy: the asked number of friends, plus the caption's question if it has one."""
    if not (tags or comment_required):
        return ""
    want = tags or 1
    parts = ["@" + f for f in friends]  # everyone, even if fewer are asked for
    if want > len(friends):
        parts.append(f"(+{want - len(friends)} more friend{'s' if want - len(friends) > 1 else ''})")
    q = _QUESTION.search(caption or "")
    if q:
        parts.append("· answer: " + q.group().strip())
    return " ".join(parts)
