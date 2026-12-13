# Instagram giveaway finder

Scrolls Instagram, spots giveaway posts, reads what you need to do to enter,
and sends you the list. **You enter the giveaways yourself.** The bot never
likes, follows or comments.

Each giveaway comes with its link and entry steps, for example:

```
@brand instagram.com/p/C1x2y3z/ (ends 20 Dec)
follow @brand @sponsor · like · tag 2 · + story
```

## ⚠️ Account safety

Automated use of Instagram is against Instagram's Terms of Use, even when it
only reads. This bot keeps the risk low but not at zero:

- **Your main account is only read.** Scanning scrolls a feed and opens posts. It never clicks, types or changes anything (a test enforces this).
- **The DMs come from a second account.** That's the only part that types, in a real browser at a human pace, a few bundled messages per send. If Instagram ever restricts something, it's the second account.
- Random pauses between posts and scrolls, a cap on posts opened per hour and per day, and the bot stops as soon as Instagram shows a "Try Again Later" style warning.

Keep the limits modest, and if you see a warning, pause the bot for a day or two.

## How it works

1. Opens Instagram in a Chromium window with your saved login (you log in once by hand; the bot never sees your password).
2. Scrolls your home feed, the Explore ("For you") grid, or chosen hashtags.
3. Reads each new caption and decides whether it's a giveaway (English, German and French: *giveaway*, *Gewinnspiel*, *concours*… plus entry rules like *follow*, *like*, *tag*).
4. Works out the steps: which `@accounts` to follow, how many friends to tag ("tag 2 friends", "markiere 3 Freunde", "identifie deux amis"), and extras it noticed (story, share, link in bio). Reads the end date if the caption has one ("bis 20.12.", "ends Dec 20th").
5. Leaves out scams (card details, shipping fees, DMs, crypto…), giveaways whose end date has passed, and accounts you blocked.
6. Sends you the rest and remembers every post it read, so nothing is sent twice.

## Getting the giveaways

All channels are optional and can be combined. Everything is also added to `giveaways.md`.

- **Instagram DM from a second account** (recommended). Set `instagram_dm_to` to your main username and log the second account in with `python -m giveaway_bot login --sender`. From your main account, follow the second account and accept its first message, otherwise the DMs stay in "Message requests".
- **Desktop notification** on the computer running the bot.
- **ntfy** push to your phone: install the free ntfy app, subscribe to a long random topic name, put the same name in `ntfy_topic`.
- **Telegram**: create a bot with @BotFather, send it any message, then open `https://api.telegram.org/bot<token>/getUpdates` to find your chat id.

## Schedule

`python -m giveaway_bot watch` keeps running and handles the timing (local time of the computer):

- **Night, 01:00–08:00**: a scan about every 30 minutes. Nothing is sent at night; everything found is bundled into **one digest at 08:00**.
- **Day**: a smaller scan about every hour. New giveaways are sent right away.

Times vary by ±15% so the scans don't look robotic. Change the window and intervals under `schedule:` in `config.yaml`. The computer needs to be on (and not asleep) for scans to happen; leave the terminal open or run it as a background service.

## Setup

Needs Python 3.10+.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

cp config.example.yaml config.yaml # then edit it
python -m giveaway_bot login       # log in with your MAIN account, press Enter in the terminal
python -m giveaway_bot login --sender   # optional: log in the SECOND account for DMs
```

## Running

```bash
python -m giveaway_bot scan --no-send   # one scan, only print what it finds
python -m giveaway_bot scan             # one scan, send what it finds
python -m giveaway_bot watch            # run on the schedule until you press Ctrl+C
```

Try the caption reader on any text, no browser needed:

```bash
python -m giveaway_bot check "GIVEAWAY! Follow @brand, like and tag 2 friends" --owner brand
```

## Configuration

All options are in `config.example.yaml` with comments. The main ones:

| Setting | What it does |
| --- | --- |
| `feed` | `home`, `explore` or `hashtags` (with the `hashtags` list). |
| `notifications` | DM recipient and second-account profile, desktop, ntfy, Telegram, list file. |
| `schedule` | Night window, scan intervals, posts per scan. |
| `limits` | Max posts opened per hour (60) and per day (500). |
| `delays` | Random waits between posts and scrolls. |
| (Telegram) | Giveaways are grouped by prize type: Tech, Beauty, Sport, Gaming… (`CATEGORIES` in `notify.py`). |
| `blocked_accounts` | Never send giveaways from these accounts. |
| `skip_scam_like`, `skip_ended` | Leave out scam-looking and finished giveaways. |

`config.yaml`, `state.json`, `giveaways.md` and the `.browser-profile*` folders are git-ignored. **Never commit them**: the browser profiles hold your logins, and this repository is public.

## Good to know

- **Instagram changes its page layout often.** The selectors are at the top of `giveaway_bot/instagram.py` (reading) and `giveaway_bot/dm.py` (messages). The code was tested against fake pages shaped like Instagram's, not the live site, so expect to adjust a selector after the first real run. The browser starts in English; some German/French labels are included as a fallback.
- The end date is the latest date in the caption, so "entries until 20.12., winner announced 22.12." shows 22 Dec. Always check the post.
- When a caption says "follow", every `@account` in it is listed, which can include e.g. a photographer credit.
- If more giveaways are found than fit in `instagram_dm_max_messages` messages, the last DM says how many more are in `giveaways.md`.

## Development

```bash
pip install -r requirements-dev.txt
pytest
```

The browser tests (`tests/test_instagram_mock.py`, `tests/test_dm.py`) run the real Playwright code against small fake Instagram pages and are skipped when Chromium isn't installed.
