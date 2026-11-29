# TickTick native backup format (reverse-engineered)

This documents the file TickTick's web app produces via
Settings > Account > Backup & Import > Generate Backup, and which its
Import Backup screen accepts back. Everything here was verified against a
real manual backup and a real Open API snapshot of the same account.

ticktickback's goal is to reproduce this file from the public Open API, so
a timer-generated backup is a usable restore file. It is not byte-identical
to a manual one: a few columns differ (see Known gaps below), and row order
and the backup-local taskIds differ too.

## File layout

- Quoting: every field double-quoted, EXCEPT an empty value in one of three
  columns — Column Name, Column Order, Is All Day — which is written bare
  (`,,`). Those three hold nulls in TickTick's export; every other empty
  field is written as `""`. Verified by tokenizing the raw file: bare empties
  occur only in those columns.
- Line endings: LF (`\n`). CR bytes occur inside Content fields only and
  are data, not terminators.
- Quoting: every field double-quoted, including empty strings
  (Python `csv.QUOTE_ALL`). Embedded quotes are doubled (`""`).
- Three metadata rows, then the header row, then one row per task.

| Row | Content |
| --- | ------- |
| 1 | `"Date: 2026-01-15+0000"` — the UTC date the export was generated, `YYYY-MM-DD+0000` |
| 2 | `"Version: 7.2"` — the backup format version |
| 3 | `"Status: \n0 Normal\n-1 Abandoned \n2 Completed"` — a status legend; note the trailing space after `Abandoned` and the embedded newlines (the field spans 4 physical lines) |
| 4 | Header row (25 columns, see below) |
| 5+ | One row per task |

## Columns (in order)

| # | Column | Format | Source (API field) |
| --- | --- | --- | --- |
| 0 | Folder Name | string, usually empty | project folder (API: not exposed; always `""` in practice) |
| 1 | List Name | project name | project `name` |
| 2 | Title | task title | task `title` |
| 3 | Kind | `TEXT` \| `CHECKLIST` \| `NOTE` | task `kind` |
| 4 | Tags | comma+space separated, e.g. `home, later` | task `tags` (list) joined with `", "`; **case: the API returns tags lowercased (`work`) while the backup preserves display case (`Work`)** |
| 5 | Content | see below | TEXT/NOTE: task `content` with LF → CR; CHECKLIST: built from `items` |
| 6 | Is Check list | `Y` \| `N` | `Y` iff kind is `CHECKLIST` |
| 7 | Start Date | `YYYY-MM-DDTHH:MM:SS+0000` or empty | task `startDate`, milliseconds stripped |
| 8 | Due Date | same format or empty | task `dueDate`, milliseconds stripped |
| 9 | Reminder | ISO 8601 duration, e.g. `PT0S`, `P0DT9H0M0S`, `;RELATED=START:PT0S` | **KNOWN GAP: not returned by the Open API** |
| 10 | Repeat | RRULE without prefix, e.g. `FREQ=DAILY;INTERVAL=1` | task `repeatFlag` minus the `RRULE:` prefix; **empty on completed occurrences of indefinitely-repeating tasks** (rule lives on the open occurrence) — finite rules (with COUNT/UNTIL) are kept on completed rows |
| 11 | Priority | `0` \| `1` \| `3` \| `5` | task `priority` |
| 12 | Status | `0` open \| `2` completed \| `-1` abandoned | task `status` |
| 13 | Created Time | `YYYY-MM-DDTHH:MM:SS+0000` | task `createdTime`, milliseconds stripped |
| 14 | Completed Time | same format or empty; present even on *open* repeating tasks (last instance) | task `completedTime`, milliseconds stripped |
| 15 | Order | large negative integer | task `sortOrder` (exact match verified) |
| 16 | Timezone | IANA name, e.g. `America/Los_Angeles` | task `timeZone` (verbatim) |
| 17 | Is All Day | `true` \| `false` \| empty | task `isAllDay`; **some rows are empty in the observed file** — those lack a due date, but so do other rows that have a value, so there is no rule to copy; the writer emits the API value, see below |
| 18 | Is Floating | `true` \| `false` | task `isFloating` |
| 19 | Column Name | section name, `Not Sectioned`, or empty | task `columnName`, else from the project's columns array via `columnId` |
| 20 | Column Order | `0` \| `-1` or empty | from the project's columns array; `-1`/`0` observed for `Not Sectioned` |
| 21 | View Mode | always `list` in the observed file | — |
| 22 | taskId | sequential integer, 1-based, in file order | **backup-local**; NOT the TickTick id |
| 23 | parentId | the parent's taskId, or empty | resolved from the API `parentId` (hex) via the taskId index |
| 24 | projectKind | `TASK` \| `NOTE` | project `kind` |

## Content field details

- **TEXT / NOTE:** the description text verbatim, except newlines: the API
  stores LF (`\n`) and the backup writes CR (`\r`) — verified, API `\n\n`
  appears as `\r\r` in the file. The writer converts LF → CR; the parser
  keeps the file's bytes as-is.
- **CHECKLIST:** items joined with CR (`\r`), each prefixed with
  `▪` (U+25AA, done) or `▫` (U+25AB, open), with a **trailing CR** after the
  last item. Item order is the order the API returns the `items` array
  (not sorted by sortOrder — verified: the API order matches the file).
  Item status: API `status` 1 → done, 0 → open.

## Row order

Rows are grouped by list. Within a list, rows are in ascending `Order`
(sortOrder). The order of the lists in the file is **not** the API's project
order (rule unknown), so a fresh API-generated backup emits lists in API
project order and the verify command compares keyed by task, not by position.

## What the backup contains

- All tasks ever: open and completed, across all lists including the Inbox
  and NOTE-kind projects.
- Subtasks are ordinary rows whose `parentId` points at the parent's
  `taskId`.
- Repeating tasks appear as several rows sharing list/title/created time:
  completed occurrences (status 2, Repeat empty unless the rule is finite)
  plus the current open occurrence (status 0, Repeat set). Rows are
  distinguished by status, due date and completed time — not by created time.
- The status legend also lists the abandoned (`-1`) code.

## Known gaps (API vs native backup)

These are limits of TickTick's public Open API, not of ticktickback:

1. **Inbox is invisible to the API.** The project listing does not include
   it and there is no way to list its tasks. In the observed file the Inbox
   held only completed tasks, no open ones — so the safety-net purpose
   (protecting open tasks) is unaffected. Open question: the Inbox id can be
   discovered by creating and deleting a temporary task; whether listing by
   that id returns tasks is untested.
2. **Reminders are not returned.** The API task object has no reminder
   field, so an API-generated backup leaves Reminder empty on all rows.
   Restoring from an API-generated backup would lose reminder settings.
3. **Is All Day is blank on some rows.** Those rows lack a due date — but
   so do other rows that have a value, so there is no rule to copy; and the
   same rows are blank in manual backups days apart, so it is stable, not
   random — just unexplained. The API returns `false` for these tasks, so
   the writer emits `false` and those rows differ from a manual backup.
   `verify` reports them as Is All Day diffs; the manifest lists this as a
   known gap.
4. **Column Order** comes from the project's columns array; the writer
   fills it in from that array where the column is known.
5. **List order** in the file does not match API project order (rule unknown).
6. **Tag case:** the API returns tags lowercased (`it`) while the backup
   preserves display case (`IT`). The API exposes no display-case field,
   so the writer emits the tags as returned.

The completed-tasks endpoint treats `endDate` as exclusive: a completion
on the end date itself is not returned. This was caught by comparing a
generated backup against a manual one -- the generated file was missing
the completions that fell on a month-end day, and contained no month-end
completions at all. The fetch therefore queries half-open monthly windows
`[first, next_first)`; see `_months` in `backup.py`.

## Restore

Importing a backup merges into the target account; it does not replace.
Restoring into an account that still holds some of the tasks would
duplicate them. The intended disaster flow is: import the newest backup
file through the web UI (Settings > Account > Backup & Import > Import
Backup), into the same account after the data loss, or into a fresh account.
