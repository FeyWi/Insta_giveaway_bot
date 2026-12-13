import pytest

from giveaway_bot.detector import friends_to_tag, is_giveaway, mentioned_accounts, plan_entry

EN = """🎉 GIVEAWAY 🎉
We're giving away a pair of sneakers! To enter:
1. Like this post
2. Follow @shoebrand and @partnerstore
3. Tag 2 friends in the comments
Winner announced Friday. Good luck!"""

DE = """✨ GEWINNSPIEL ✨
Wir verlosen ein Wellness-Wochenende! So nimmst du teil:
➡️ Folge @hotel_alpenblick und @spa.world
➡️ Like diesen Beitrag
➡️ Markiere 3 Freunde in den Kommentaren
Teilnahme bis Sonntag."""

FR = """CONCOURS 🎁
Pour participer :
- Suis @boutique_paris
- Aime cette publication
- Identifie deux amis en commentaire
Bonne chance !"""


def test_english_giveaway():
    plan = plan_entry(EN, "shoebrand")
    assert plan.is_giveaway and not plan.looks_like_scam
    assert plan.like
    assert plan.accounts_to_follow == ["shoebrand", "partnerstore"]
    assert plan.friends_to_tag == 2
    assert plan.comment_required


def test_german_giveaway():
    plan = plan_entry(DE, "hotel_alpenblick")
    assert plan.is_giveaway
    assert plan.like
    assert plan.accounts_to_follow == ["hotel_alpenblick", "spa.world"]
    assert plan.friends_to_tag == 3


def test_french_giveaway():
    plan = plan_entry(FR, "boutique_paris")
    assert plan.is_giveaway
    assert plan.accounts_to_follow == ["boutique_paris"]
    assert plan.friends_to_tag == 2


def test_owner_is_followed_first_even_if_not_mentioned():
    plan = plan_entry("Giveaway! Follow us and @sponsor, like and tag a friend", "brand")
    assert plan.accounts_to_follow == ["brand", "sponsor"]
    assert plan.friends_to_tag == 1


def test_owner_not_added_when_disabled():
    plan = plan_entry("Giveaway! Follow @sponsor", "brand", follow_owner=False)
    assert plan.accounts_to_follow == ["sponsor"]


def test_no_follow_instruction_means_no_follows():
    plan = plan_entry("Giveaway time! Like this post and comment your favourite colour @brand", "brand")
    assert plan.accounts_to_follow == []
    assert plan.comment_required
    assert plan.friends_to_tag == 0


@pytest.mark.parametrize(
    "caption",
    [
        "Just a normal photo of my cat 🐱",
        "Giveaway coming soon, stay tuned!",
        "",
        "Follow me for more and tag a friend",
    ],
)
def test_not_giveaways(caption):
    assert not plan_entry(caption, "someone").is_giveaway


def test_scam_flag():
    plan = plan_entry("GIVEAWAY! Follow @x, like, then DM us your card number and pay shipping", "x")
    assert plan.is_giveaway and plan.looks_like_scam


def test_unsupported_requirements_reported():
    plan = plan_entry("Giveaway: follow @a, like, tag 1 friend and share this to your story", "a")
    assert "story" in plan.unsupported and "share" in plan.unsupported


@pytest.mark.parametrize(
    "text,expected",
    [
        ("tag 3 friends", 3),
        ("Tag at least 2 of your friends", 2),
        ("tag two friends below", 2),
        ("tag a friend", 1),
        ("tag your friends", 1),
        ("Markiere zwei Freunde", 2),
        ("markiere mindestens 3 Freunde", 3),
        ("2 Freunde markieren", 2),
        ("identifie 3 amis", 3),
        ("mentionne deux personnes", 2),
        ("like this post", 0),
    ],
)
def test_friend_counts(text, expected):
    assert friends_to_tag(text) == expected


def test_mentions_dedupe_and_ignore_emails():
    caption = "Follow @Brand and @brand and @other.acc. Contact me@mail.com"
    assert mentioned_accounts(caption) == ["brand", "other.acc"]


def test_extra_keywords():
    assert not is_giveaway("Win big! Follow and like")
    assert is_giveaway("Verlousung! Follow and like", ["verlousung"])


def test_suggested_comment():
    from giveaway_bot.detector import suggested_comment
    assert suggested_comment("Like and follow", 0, False, ["a"]) == ""
    assert suggested_comment(EN, 2, True, ["ich.lach.mich.tot"]) == "@ich.lach.mich.tot (+1 more friend)"
    q = suggested_comment("Giveaway! Welche Farbe gefällt dir am besten? Tag a friend", 1, True, ["x"])
    assert q == "@x · answer: Welche Farbe gefällt dir am besten?"


def test_suggested_comment_tags_every_friend():
    from giveaway_bot.detector import suggested_comment
    assert suggested_comment("Tag a friend", 1, True, ["a", "b"]) == "@a @b"
