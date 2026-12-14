from giveaway_bot.top import pick, prize_value, recent_finds, top_blocks


def f(caption, **kw):
    return {"url": "u", "owner": "o", "caption": caption, **kw}


def test_prize_value():
    assert prize_value("Gewinne ein Rennrad im Wert von 1.200 €") == 1200
    assert prize_value("win €50 or 300 euro") == 300
    assert prize_value("no money") == 0


def test_pick_ranks_favourites_and_keeps_quota():
    finds = [f("Win a bike"), f("Win a Garmin bike computer"), f("Win a skincare set")]
    picks = pick(finds)
    assert list(picks) == ["Sport"]
    assert picks["Sport"][0]["caption"] == "Win a Garmin bike computer"
    many = pick([f(f"Win an iPhone {i}") for i in range(9)])
    assert len(many["Tech"]) == 5
    assert "TECH" in top_blocks([f("Win an iPhone")])[0]


def test_recent_finds():
    processed = {"a": {"result": "giveaway", "ts": 10, "url": "u"}, "b": {"result": "giveaway", "ts": 1, "url": "u"},
                 "c": {"result": "not_giveaway", "ts": 10}}
    assert len(recent_finds(processed, 5)) == 1
