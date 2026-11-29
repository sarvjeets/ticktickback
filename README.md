# ticktickback

Back up TickTick tasks into **TickTick's own native backup format** — the CSV
the web app produces via Settings > Account > Backup & Import > Generate
Backup, and which its Import Backup screen accepts back. No manual clicks:
the backup runs on a timer, and the file it produces is interchangeable with
a manual one.

Status: v0.1. The format was reverse-engineered from a real manual backup
and verified field-by-field against real API responses. Not affiliated with
TickTick.

## Why

TickTick's only official backup is manual and web-only. Its public Open API
can read (almost) everything, but no open-source tool exports in a format
TickTick will import back. ticktickback closes that gap: it reproduces the
native CSV from the API, so a scheduled backup is a real restore path, not
just a data dump.

## Quick start

```sh
# 1. Create a TickTick developer app (free, works on the free plan):
#    https://developer.ticktick.com/manage — note the client id and secret.
#    Redirect URI: http://localhost:8080/callback (the tool's default;
#    override with --redirect-uri).
#    Scopes: tasks:read is all a backup needs.

# 2. One-time authorization (prints a URL; approve it, paste the code back):
ticktickback auth --client-id ID --client-secret SECRET
#    Tokens go to ~/.config/ticktickback/tokens.json (mode 0600).

# 3. Back up:
ticktickback backup --out-dir ~/ticktickback-backups
#    Writes TickTick-backup-YYYY-MM-DD.csv + a .manifest.json.

# 4. Verify a generated file against a manual backup:
ticktickback verify TickTick-backup-manual.csv ticktickback-backups/TickTick-backup-YYYY-MM-DD.csv
#    `verify` splits the diff into Expected (the documented API limits:
#    empty Reminder, Is All Day on a few rows, lowercase tags, missing
#    Inbox) and Unexpected (anything else -- a real discrepancy). It exits
#    0 when only expected differences remain.
#    Don't compare with plain `diff`: row order and the backup-local taskIds
#    differ, so a line-by-line diff shows nearly every row as changed.
#    `verify` keys rows by task instead.
```

## Running it on a timer

The backup is meant to run as your user on a timer (e.g. a systemd user
timer), reading its token from `~/.config/ticktickback/` (mode 0600).

## What it covers, and what it doesn't

The native backup contains every task ever (open + completed), including
the Inbox and NOTE-kind projects. The Open API cannot see the Inbox at all,
and does not return reminders — so an API-generated backup is missing the
Inbox entirely and has an empty Reminder column. Those are TickTick API limits, listed in the
manifest of every backup and in `docs/backup-format.md`. Restoring is a
manual step: upload the file through the web UI's Import Backup, which
merges (does not replace).

## Tests

```sh
python -m unittest
```

The tests use hand-written API payloads and the synthetic fixture in
`tests/fixtures/`; they need no real account data and no network. To check
a generated backup against a manual one, use `ticktickback verify`.

## Layout

```
ticktickback/
  csv_io.py    parse/write the native CSV (byte-faithful)
  mapping.py   Open API task object -> CSV row (verified field by field)
  api.py       OAuth2 client (read-only; throttled, 429-aware)
  backup.py    fetch everything, write CSV + manifest
  verify.py    keyed diff of two backups, summarized per column
  cli.py       auth / backup / verify
docs/backup-format.md   the reverse-engineered format spec
```

## License

MIT.
