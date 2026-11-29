"""Internal model: one task as it appears in a native backup CSV row.

Field names follow the CSV column names. All values are kept as strings
exactly as they appear in the file, except tags/items which are structured.
The writer is responsible for the exact CSV rendering (quoting, CRLF, BOM);
the parser is responsible for the exact inverse, so a parse -> emit round
trip is byte-identical.
"""

from __future__ import annotations

from dataclasses import dataclass, field

# CSV column order, exactly as TickTick writes it (backup format v7.2).
COLUMNS = [
    "Folder Name",
    "List Name",
    "Title",
    "Kind",
    "Tags",
    "Content",
    "Is Check list",
    "Start Date",
    "Due Date",
    "Reminder",
    "Repeat",
    "Priority",
    "Status",
    "Created Time",
    "Completed Time",
    "Order",
    "Timezone",
    "Is All Day",
    "Is Floating",
    "Column Name",
    "Column Order",
    "View Mode",
    "taskId",
    "parentId",
    "projectKind",
]

# Status codes, from the metadata legend row of the backup file.
STATUS_OPEN = 0
STATUS_ABANDONED = -1
STATUS_COMPLETED = 2

# Checklist item markers inside the Content field (see docs/backup-format.md).
ITEM_DONE = "\u25aa"      # ▪ BLACK SMALL SQUARE
ITEM_TODO = "\u25ab"      # ▫ WHITE SMALL SQUARE
ITEM_SEP = "\r"           # items are CR-separated, with a trailing CR


@dataclass
class ChecklistItem:
    title: str
    done: bool


@dataclass
class Task:
    folder: str = ""
    list_name: str = ""
    title: str = ""
    kind: str = "TEXT"  # TEXT | CHECKLIST | NOTE
    tags: list[str] = field(default_factory=list)
    content: str = ""  # TEXT/NOTE: description; CHECKLIST: built from items
    items: list[ChecklistItem] = field(default_factory=list)
    is_checklist: bool = False
    start_date: str = ""
    due_date: str = ""
    reminder: str = ""
    repeat: str = ""
    priority: int = 0
    status: int = STATUS_OPEN
    created_time: str = ""
    completed_time: str = ""
    order: int = 0
    timezone: str = ""
    is_all_day: str = ""  # "true" | "false" | "" ("" observed on some rows)
    is_floating: str = "false"
    column_name: str = ""
    column_order: str = ""
    # TickTick API column id (from the project's columns array). Never
    # written to the CSV; used to fill column_order (see backup.py).
    column_id: str = ""
    view_mode: str = "list"
    # Backup-local sequential index (1-based, in file order). Assigned on write;
    # the parser reads it from the file. NOT the TickTick id.
    task_id: int = 0
    # Backup-local index of the parent task (subtasks only). Resolved on write
    # from parent_api_id; the parser reads it from the file.
    parent_index: int | None = None
    project_kind: str = "TASK"  # TASK | NOTE
    # TickTick API ids. Never written to the CSV; used to resolve parent_index
    # and to match tasks against API responses in tests.
    api_id: str = ""
    parent_api_id: str = ""
