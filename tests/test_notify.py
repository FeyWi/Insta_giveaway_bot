import urllib.parse

from giveaway_bot.config import Notifications
from giveaway_bot.notify import Notifier, chunks, describe

FIND = {
    "url": "https://www.instagram.com/p/A/",
    "owner": "brand",
    "follow": ["brand", "sponsor"],
    "like": True,
    "friends_to_tag": 2,
    "comment": True,
    "also_asks": ["story", "link_in_bio"],
    "ends": "2026-12-20",
}


class FakeResp:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass


def test_describe():
    text = describe(FIND)
    assert text.splitlines() == [
        "@brand: https://www.instagram.com/p/A/",
        "  To enter: follow @brand, @sponsor, like, tag 2 friends",
        "  Also asks for: story, link in bio",
        "  Ends: Sun 20 Dec 2026",
    ]
    minimal = describe({"url": "u", "owner": "x", "comment": True})
    assert minimal == "@x: u\n  To enter: comment"


def test_chunks_respect_limit():
    blocks = ["a" * 40] * 10
    out = chunks(blocks, 100)
    assert all(len(c) <= 100 for c in out)
    assert sum(c.count("a" * 40) for c in out) == 10


def test_send_to_all_channels(tmp_path):
    requests = []

    def opener(req, timeout):
        requests.append(req)
        return FakeResp()

    cfg = Notifications(
        desktop=False,
        ntfy_topic="my-secret-topic",
        telegram_bot_token="123:abc",
        telegram_chat_id="42",
        list_file=str(tmp_path / "giveaways.md"),
    )
    sent = Notifier(cfg, opener=opener).send_finds([FIND, dict(FIND, url="https://www.instagram.com/p/B/")], "New giveaways (09:00)")
    assert sent == ["list_file", "ntfy", "telegram"]
    ntfy, tg = requests
    assert ntfy.full_url == "https://ntfy.sh/my-secret-topic"
    assert b"/p/A/" in ntfy.data and b"/p/B/" in ntfy.data
    assert tg.full_url == "https://api.telegram.org/bot123:abc/sendMessage"
    form = urllib.parse.parse_qs(tg.data.decode())
    assert form["chat_id"] == ["42"]
    assert form["text"][0].startswith("New giveaways (09:00)\n\n🏷 OTHER (2)\n@brand")
    listing = (tmp_path / "giveaways.md").read_text()
    assert "## New giveaways (09:00)" in listing
    assert "- @brand: https://www.instagram.com/p/A/" in listing
    assert "  - To enter: follow @brand, @sponsor, like, tag 2 friends" in listing


def test_broken_channel_does_not_stop_others(tmp_path):
    def opener(req, timeout):
        if "ntfy" in req.full_url:
            raise OSError("network down")
        return FakeResp()

    cfg = Notifications(desktop=False, ntfy_topic="t", telegram_bot_token="1:a", telegram_chat_id="2",
                        list_file=str(tmp_path / "g.md"))
    assert Notifier(cfg, opener=opener).send_finds([FIND], "x") == ["list_file", "telegram"]


def test_nothing_found_sends_nothing(tmp_path):
    cfg = Notifications(list_file=str(tmp_path / "g.md"))
    assert Notifier(cfg).send_finds([], "x") == []
    assert not (tmp_path / "g.md").exists()


def test_long_lists_are_split_for_telegram(tmp_path):
    requests = []

    def opener(req, timeout):
        requests.append(req)
        return FakeResp()

    cfg = Notifications(desktop=False, telegram_bot_token="1:a", telegram_chat_id="2",
                        list_file=str(tmp_path / "g.md"))
    finds = [dict(FIND, url=f"https://www.instagram.com/p/{i}/") for i in range(60)]
    Notifier(cfg, opener=opener).send_finds(finds, "Overnight: 60 giveaways")
    texts = [urllib.parse.parse_qs(r.data.decode())["text"][0] for r in requests]
    assert len(texts) > 1 and all(len(t) <= 4096 for t in texts)
    assert sum(t.count("instagram.com/p/") for t in texts) == 60


def test_category_from_caption():
    from giveaway_bot.notify import category

    assert category({"caption": "GIVEAWAY! Win the new iPhone 17"}) == "Tech"
    assert category({"caption": "Gewinnspiel: 3x Hautpflege-Sets"}) == "Beauty"
    assert category({"caption": "Concours: gagne un vélo"}) == "Sport"
    assert category({"caption": "Win new running shoes"}) == "Sport"
    assert category({"caption": "Gewinne Futter für deinen Hund"}) == "Pets"
    assert category({"caption": "Win a PS5 and a controller"}) == "Gaming"
    assert category({"caption": "Win a 50€ voucher"}) == "Vouchers & cash"
    assert category({"caption": "Win a mystery box"}) == "Other"
    assert category({}) == "Other"


def test_telegram_groups_by_category():
    from giveaway_bot.notify import grouped_blocks

    finds = [
        dict(FIND, url="u1", caption="win a mystery box"),
        dict(FIND, url="u2", caption="win airpods"),
        dict(FIND, url="u3", caption="win a macbook"),
    ]
    text = "\n\n".join(grouped_blocks(finds))
    assert text.index("TECH (2)") < text.index("u2") < text.index("u3") < text.index("OTHER (1)") < text.index("u1")


def test_alert_goes_to_telegram(tmp_path):
    requests = []
    cfg = Notifications(desktop=False, telegram_bot_token="1:a", telegram_chat_id="42", list_file=str(tmp_path / "g.md"))
    Notifier(cfg, opener=lambda req, timeout: requests.append(req) or FakeResp()).alert("Giveaway bot", "approve the login")
    assert "approve the login" in urllib.parse.parse_qs(requests[0].data.decode())["text"][0]
