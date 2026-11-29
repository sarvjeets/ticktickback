"""ticktickback — back up TickTick tasks in TickTick's own native backup format.

The native format is the CSV that TickTick's web app produces via
Settings > Account > Backup & Import > Generate Backup, and which its
Import Backup accepts back. ticktickback reproduces that file from the public
TickTick Open API, so the backup can run on a timer with no manual clicks.

Not affiliated with TickTick. The format was reverse-engineered from a
manual backup; see docs/backup-format.md.
"""

__version__ = "0.1.0"
