"""Map TickTick Open API task objects to the internal Task model.

Every mapping below is covered by the unit tests in tests/test_mapping.py.
Where the API does not return a field the CSV has, the mapping is
documented as a known gap instead of guessed — see docs/backup-format.md.
Real backups are compared with `ticktickback verify`, not in the tests.
"""

from __future__ import annotations

import re

from .model import ITEM_DONE, ITEM_SEP, ITEM_TODO, ChecklistItem, Task

_MILLIS_RE = re.compile(r"\.\d{3}(?=\+)")


def strip_millis(value: str) -> str:
    """``2024-12-13T23:35:50.000+0000`` -> ``2024-12-13T23:35:50+0000``.

    The API returns milliseconds; the backup CSV never has them.
    """
    if not value:
        return ""
    return _MILLIS_RE.sub("", value)


def _checklist_content(items: list[dict]) -> tuple[str, list[ChecklistItem]]:
    """Build the CSV Content field from the API ``items`` array.

    Items are emitted in the order the API returns them (not sorted by
    sortOrder — the API order matches the backup file's order). Each item is
    prefixed with ▪ when done (status 1) or ▫ when open (status 0), items are
    CR-separated, and the field ends with a trailing CR.
    """
    parsed = [
        ChecklistItem(
            title=(item.get("title", "") or "").replace("\n", "\r"),
            done=(item.get("status") == 1),
        )
        for item in items
    ]
    content = "".join(
        (ITEM_DONE if item.done else ITEM_TODO) + item.title + ITEM_SEP
        for item in parsed
    )
    return content, parsed


def _repeat_rule(api_task: dict) -> str:
    """CSV Repeat value from the API ``repeatFlag``.

    The API value looks like ``RRULE:FREQ=YEARLY;INTERVAL=1``; the CSV drops
    the ``RRULE:`` prefix. One exception, observed in manual backups:
    a *completed* occurrence of an indefinitely-repeating task (RRULE with
    neither COUNT nor UNTIL) has an empty Repeat in the backup — the rule
    lives on the current open occurrence. Finite rules (COUNT/UNTIL) are
    kept on completed rows. Open tasks always keep their rule.
    """
    rule = (api_task.get("repeatFlag") or "").removeprefix("RRULE:")
    if rule and int(api_task.get("status") or 0) == 2:
        if "COUNT=" not in rule and "UNTIL=" not in rule:
            return ""
    return rule


def api_task_to_task(api_task: dict, list_name: str, project_kind: str) -> Task:
    """Convert one Open API task object (from /project/{id}/data or
    /task/completed) into a Task. ``list_name`` and ``project_kind`` come
    from the project the task belongs to."""
    kind = api_task.get("kind", "TEXT")
    content = ""
    items: list[ChecklistItem] = []
    if kind == "CHECKLIST":
        content, items = _checklist_content(api_task.get("items") or [])
    else:
        # The API carries both ``content`` and ``desc``; in practice ``desc``
        # is always empty and ``content`` holds the description text.
        # Newlines: the API uses LF, the backup CSV uses CR for line breaks
        # inside Content (verified: API "\\n\\n" appears as "\\r\\r").
        content = (api_task.get("content") or api_task.get("desc") or "").replace(
            "\n", "\r"
        )
    return Task(
        list_name=list_name,
        title=api_task.get("title", ""),
        kind=kind,
        tags=list(api_task.get("tags") or []),
        content=content,
        items=items,
        is_checklist=(kind == "CHECKLIST"),
        start_date=strip_millis(api_task.get("startDate") or ""),
        due_date=strip_millis(api_task.get("dueDate") or ""),
        # KNOWN GAP: the Open API does not return reminders, so an
        # API-generated backup leaves Reminder empty. See docs/backup-format.md.
        reminder="",
        repeat=_repeat_rule(api_task),
        priority=int(api_task.get("priority") or 0),
        status=int(api_task.get("status") or 0),
        created_time=strip_millis(api_task.get("createdTime") or ""),
        # Completed time is preserved even on open tasks: repeating tasks
        # carry the completion time of their last instance.
        completed_time=strip_millis(api_task.get("completedTime") or ""),
        order=int(api_task.get("sortOrder") or 0),
        timezone=api_task.get("timeZone") or "",
        is_all_day="true" if api_task.get("isAllDay") else "false",
        is_floating="true" if api_task.get("isFloating") else "false",
        column_name=api_task.get("columnName") or "",
        # Column order is not returned per task; backup.py fills it in
        # from the project's columns array.
        column_order="",
        column_id=api_task.get("columnId") or "",
        view_mode="list",
        project_kind=project_kind,
        api_id=api_task.get("id", ""),
        parent_api_id=api_task.get("parentId") or "",
    )
