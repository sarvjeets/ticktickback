"""Parse and write TickTick native backup CSV files.

Byte fidelity is the point: the writer must reproduce TickTick's own output
exactly, so a file it generates is indistinguishable from one the web app
generated, and the Import Backup screen accepts it. The round-trip test
(parse -> emit) must be byte-identical against a real manual backup.

Format facts (reverse-engineered; see docs/backup-format.md):
- UTF-8 with BOM, LF line endings.
- Quoting: every field double-quoted, EXCEPT an empty value in one of three
  columns — Column Name, Column Order, Is All Day — which is written bare
  (``,,``). Those three are the null-valued fields; every other empty field
  is written as ``""``.
- Dates look like ``2026-11-28T08:00:00+0000`` (no milliseconds, +0000).
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone

from .model import (
    COLUMNS,
    ITEM_DONE,
    ITEM_SEP,
    ITEM_TODO,
    ChecklistItem,
    Task,
)

FORMAT_VERSION = "7.2"

# The Status metadata row, exactly as TickTick writes it (note the trailing
# space after "Abandoned" and the embedded newlines).
STATUS_LEGEND = "Status: \n0 Normal\n-1 Abandoned \n2 Completed"


def meta_date_today() -> str:
    """Date metadata value for a fresh backup: current UTC date + ``+0000``."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d") + "+0000"


def parse_backup(path: str) -> tuple[dict, list[Task]]:
    """Parse a native backup CSV. Returns (meta, tasks) in file order."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if len(rows) < 4:
        raise ValueError(f"{path}: too short to be a TickTick backup")
    meta = {
        "date": rows[0][0],
        "version": rows[1][0],
        "status_legend": rows[2][0],
    }
    if rows[3] != COLUMNS:
        raise ValueError(f"{path}: unexpected header: {rows[3]!r}")
    tasks = []
    for row in rows[4:]:
        if len(row) != len(COLUMNS):
            raise ValueError(f"{path}: bad row length {len(row)}: {row!r}")
        tasks.append(_row_to_task(dict(zip(COLUMNS, row))))
    return meta, tasks


def _row_to_task(d: dict) -> Task:
    items: list[ChecklistItem] = []
    content = d["Content"]
    if d["Kind"] == "CHECKLIST" and content:
        # Items are CR-separated, each prefixed with ▪ (done) or ▫ (todo),
        # with a trailing CR after the last item.
        for part in content.split(ITEM_SEP):
            if part == "":
                continue
            marker, title = part[0], part[1:]
            items.append(ChecklistItem(title=title, done=(marker == ITEM_DONE)))
    return Task(
        folder=d["Folder Name"],
        list_name=d["List Name"],
        title=d["Title"],
        kind=d["Kind"],
        tags=[t for t in d["Tags"].split(", ") if t] if d["Tags"] else [],
        content=content,
        items=items,
        is_checklist=(d["Is Check list"] == "Y"),
        start_date=d["Start Date"],
        due_date=d["Due Date"],
        reminder=d["Reminder"],
        repeat=d["Repeat"],
        priority=int(d["Priority"] or 0),
        status=int(d["Status"] or 0),
        created_time=d["Created Time"],
        completed_time=d["Completed Time"],
        order=int(d["Order"] or 0),
        timezone=d["Timezone"],
        is_all_day=d["Is All Day"],
        is_floating=d["Is Floating"],
        column_name=d["Column Name"],
        column_order=d["Column Order"],
        view_mode=d["View Mode"],
        task_id=int(d["taskId"] or 0),
        parent_index=int(d["parentId"]) if d["parentId"] else None,
        project_kind=d["projectKind"],
    )


def write_backup(
    tasks: list[Task],
    path: str,
    date: str | None = None,
    version: str = FORMAT_VERSION,
) -> None:
    """Write tasks as a native backup CSV.

    Assigns sequential taskIds (1-based, in file order) and resolves
    parent_index from parent_api_id where needed. Overwrites ``path``.
    """
    # Resolve parent indices from API ids first, so subtasks point at the
    # parent's backup-local index regardless of input order.
    index_by_api_id = {t.api_id: i + 1 for i, t in enumerate(tasks) if t.api_id}
    for i, task in enumerate(tasks):
        task.task_id = i + 1
        if task.parent_index is None and task.parent_api_id:
            task.parent_index = index_by_api_id.get(task.parent_api_id)
    rows: list[list[str]] = [
        [date or meta_date_today()],
        [f"Version: {version}"],
        [STATUS_LEGEND],
        COLUMNS,
    ]
    for task in tasks:
        rows.append(_task_to_row(task))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(rows):
            # Metadata rows (first 3) and the header are always quoted;
            # data rows use the per-column rule in _emit_row.
            columns = COLUMNS if i >= 3 else [""] * len(row)
            f.write(_emit_row(row, columns) + "\n")


# Columns whose empty value is written bare (unquoted). Every other field is
# always quoted, including empty strings. Verified by tokenizing a real
# manual backup: these three columns are the only ones with bare empties.
_BARE_WHEN_EMPTY = {"Column Name", "Column Order", "Is All Day"}


def _emit_row(row: list[str], columns: list[str]) -> str:
    """Render one CSV record the way TickTick does."""
    parts = []
    for column, value in zip(columns, row):
        if value == "" and column in _BARE_WHEN_EMPTY:
            parts.append("")
        else:
            parts.append('"' + value.replace('"', '""') + '"')
    return ",".join(parts)


def _task_to_row(task: Task) -> list[str]:
    if task.kind == "CHECKLIST":
        content = "".join(
            (ITEM_DONE if item.done else ITEM_TODO) + item.title + ITEM_SEP
            for item in task.items
        )
    else:
        content = task.content
    return [
        task.folder,
        task.list_name,
        task.title,
        task.kind,
        ", ".join(task.tags),
        content,
        "Y" if task.is_checklist else "N",
        task.start_date,
        task.due_date,
        task.reminder,
        task.repeat,
        str(task.priority),
        str(task.status),
        task.created_time,
        task.completed_time,
        str(task.order),
        task.timezone,
        task.is_all_day,
        task.is_floating,
        task.column_name,
        task.column_order,
        task.view_mode,
        str(task.task_id),
        str(task.parent_index) if task.parent_index is not None else "",
        task.project_kind,
    ]
