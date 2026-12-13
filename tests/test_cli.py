from giveaway_bot.__main__ import NotLoggedIn, main, make_jobs
from giveaway_bot.config import Config
from giveaway_bot.finder import ScanSummary
from giveaway_bot.state import State

FIND = {"url": "https://www.instagram.com/p/A/", "owner": "brand", "follow": ["brand"], "like": True}


class FakeNotifier:
    def __init__(self):
        self.sent, self.alerts = [], []

    def send_finds(self, finds, title):
        self.sent.append((title, list(finds)))

    def alert(self, title, body):
        self.alerts.append(body)


def test_night_finds_wait_for_the_digest(tmp_path):
    state = State(tmp_path / "s.json")
    notifier = FakeNotifier()
    scan_job, digest_job = make_jobs(Config(), state, notifier, lambda c, s, n: ScanSummary(found=[FIND]))
    scan_job(25, True)
    scan_job(25, True)
    assert notifier.sent == []
    assert len(State(tmp_path / "s.json").pending) == 2  # survives a restart
    digest_job()
    assert notifier.sent[0][0] == "Overnight: 2 giveaways"
    assert len(notifier.sent[0][1]) == 2
    digest_job()  # nothing left: nothing sent
    assert len(notifier.sent) == 1
    assert State(tmp_path / "s.json").pending == []


def test_day_finds_are_sent_right_away(tmp_path):
    notifier = FakeNotifier()
    scan_job, _ = make_jobs(Config(), State(tmp_path / "s.json"), notifier,
                            lambda c, s, n: ScanSummary(found=[FIND]))
    scan_job(8, False)
    assert notifier.sent[0][0].startswith("New giveaways (")


def test_logged_out_alerts_instead_of_crashing(tmp_path):
    def scan_fn(c, s, n):
        raise NotLoggedIn("Not logged in")

    notifier = FakeNotifier()
    scan_job, _ = make_jobs(Config(), State(tmp_path / "s.json"), notifier, scan_fn)
    scan_job(8, False)
    assert notifier.alerts == ["Not logged in"]

    from giveaway_bot.instagram import ActionBlocked

    def checkpoint(c, s, n):
        raise ActionBlocked("approve the login to continue")

    scan_job, _ = make_jobs(Config(), State(tmp_path / "s.json"), notifier, checkpoint)
    scan_job(8, False)
    assert notifier.alerts[-1] == "approve the login to continue"


def test_check_command(capsys):
    assert main(["check", "GIVEAWAY! Follow @a, like and tag 2 friends", "--owner", "a"]) == 0
    out = capsys.readouterr().out
    assert "is_giveaway=True" in out and "friends_to_tag=2" in out
