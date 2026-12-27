# Nana Knits 🧶🦉

I gave my GitHub account to an AI grandmother. She has opinions.

Nana is a personal agent who lives on a Fly.io Sprite and knits your GitHub
year into the ugliest sweater alive — one row per day, from real activity:

- 🦉 **Owl** — a commit between midnight and 5 a.m. local time
- ❄️ **Snowflake** — a bug actually fixed
- 🕳️ **Moth hole** — a pull request you abandoned; when you finally finish
  it, Nana patches the hole and makes sure the patch stays visible
- 🔘 **Button** — a new repository
- **Pale row** — a quiet day, or only robot chores. Nana does not knit
  robot chores.

The sweater file and ledger on the Sprite's disk *are* her memory. She
sleeps, wakes, knits the new day, and remembers every bad habit from the
rows before — including the PR she mocked for weeks, right up until she
mends it. *"Mended. Not forgiven, mended."*

GitHub is reached through a Sprites connector, so the token never touches
the Sprite. The renderer is deterministic: same ledger, identical sweater.
Gift mode: give Nana any public GitHub username and she'll knit their year
too. Export: sweater SVG/PNG + a care label explaining every defect.
No NFT. Grandmothers don't mint.

Built during Fly.io Hack-mas (26 Dec 2026 – 1 Jan 2027) for @flydotio.

## Run it

Stdlib Python only — no install step, which matters on a $1 credit.

```bash
python3 wake.py pikyoe            # fetch the year, knit what's new, Nana remarks
python3 server.py                 # serve sweater + care label + gift mode on :8080
python3 export_png.py             # sweater.svg -> exports/sweater.png
python3 tests/test_nana.py        # offline tests
bash deploy.sh                    # copy into the Sprite + start the service
```

Inside the Sprite, `wake.py --transport gateway` discovers the GitHub
connector via `sprite-env connectors find github` and calls the gateway
with no Authorization header. Locally it uses the existing GitHub
connector helper; gift mode for other usernames works unauthenticated
against public data. Search calls are spaced and stop on 403 — Nana is
rude to her grandson, not to rate limits.

Honest signals only: automated snapshot/data commits are robot chores and
are never knitted as owls, however nocturnal the robot. Local hour is
UTC+7 (WIB) because the search API normalizes author dates to UTC.

## Daily wake (Sprite automation)

Nana wakes herself: a Sprites automation (`nana-daily-wake`, cron
`30 0 * * *` UTC) runs `wake.py --transport gateway` daily, knits only
what's new into the ledger, and sleeps again (`sleep_if_woken`). No
polling server, no token on the Sprite.
