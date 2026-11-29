"""Assemble a full backup from the Open API and write the native CSV."""

from __future__ import annotations

import json
from datetime import date, timedelta

from .api import Client
from .csv_io import write_backup
from .mapping import api_task_to_task
from .model import Task

# The completed-tasks endpoint requires a start/end date range; this is
# where the fetch starts. Monthly windows keep each call well under the
# endpoint's 200-task cap. 2019-01-01 is the default; --completed-since
# goes further back if your account is older.
COMPLETED_SINCE = date(2019, 1, 1)


def _months(start: date, end: date):
    """Yield (first, next_first) dates for each month in [start, end].

    Windows are half-open: the second date is the first day of the NEXT
    month, not the last day of the month itself. The completed-tasks
    endpoint treats endDate as exclusive -- a completion on the end date
    is not returned (verified: a backup built with closed windows was
    missing exactly the 51 completions that fell on a month-end day, plus
    the one completed on the final window's end date). The final window
    ends the day after `end`, so today's completions are included.
    """
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        if cursor.month == 12:
            nxt = date(cursor.year + 1, 1, 1)
        else:
            nxt = date(cursor.year, cursor.month + 1, 1)
        yield cursor, min(nxt, end + timedelta(days=1))
        cursor = nxt


def _enrich_columns(task: Task, columns: list[dict]) -> None:
    """Fill Column Name / Column Order from the project's columns array.

    ``columns`` entries look like {"id": ..., "name": ..., "sortOrder": ...}.
    Tasks without a column keep empty values; tasks whose columnName is
    already known (e.g. "Not Sectioned") get their order from the array.
    """
    by_id = {c.get("id"): c for c in columns}
    by_name = {c.get("name"): c for c in columns}
    entry = None
    # Prefer the column id (the API task carries it); fall back to the
    # column name, which is empty when the task has no section.
    if task.column_id:
        entry = by_id.get(task.column_id)
    if entry is None and task.column_name:
        entry = by_name.get(task.column_name)
    if entry is None:
        return
    if entry.get("sortOrder") is not None:
        task.column_order = str(entry["sortOrder"])


def fetch_all_tasks(
    client: Client, completed_since: date = COMPLETED_SINCE
) -> tuple[list[Task], dict]:
    """Fetch every open and completed task. Returns (tasks, stats)."""
    projects = client.list_projects()
    project_by_id = {p["id"]: p for p in projects}
    tasks: list[Task] = []
    seen_ids: set[str] = set()
    stats: dict = {"projects": [], "open": 0, "completed": 0}

    # Open tasks, project by project (API order). Keep each project's
    # columns array: completed tasks need it too (see below).
    columns_by_project: dict[str, list[dict]] = {}
    for project in projects:
        data = client.project_data(project["id"])
        columns = data.get("columns") or []
        columns_by_project[project["id"]] = columns
        project_kind = project.get("kind", "TASK")
        for api_task in data.get("tasks", []):
            task = api_task_to_task(api_task, project["name"], project_kind)
            _enrich_columns(task, columns)
            tasks.append(task)
            seen_ids.add(task.api_id)
        stats["projects"].append(
            {"name": project["name"], "open": len(data.get("tasks", []))}
        )
        stats["open"] += len(data.get("tasks", []))

    # Completed tasks, in monthly windows. The endpoint treats endDate as
    # exclusive, so windows are half-open [first, next_first) -- see
    # _months. A window returning exactly 200 rows is split in half and
    # retried, so nothing is silently truncated.
    project_ids = [p["id"] for p in projects]
    today = date.today()
    completed: list[Task] = []
    for first, last in _months(completed_since, today):
        windows = [(first, last)]
        while windows:
            start, end = windows.pop(0)
            rows = client.list_completed(
                project_ids, start.isoformat(), end.isoformat()
            )
            if len(rows) >= 200 and (end - start).days > 1:
                mid = start + timedelta(days=(end - start).days // 2)
                windows.insert(0, (start, mid))
                windows.insert(1, (mid, end))
                continue
            for api_task in rows:
                if api_task.get("id") in seen_ids:
                    continue  # open listing wins (e.g. reopened repeaters)
                project = project_by_id.get(api_task.get("projectId", ""), {})
                task = api_task_to_task(
                    api_task,
                    project.get("name", ""),
                    project.get("kind", "TASK"),
                )
                # Completed tasks carry a column name (e.g. "Not Sectioned")
                # but no order; fill it from the project's columns array
                # the same way open tasks are filled. Without this, every
                # completed row in a section came out with an empty
                # Column Order.
                _enrich_columns(
                    task,
                    columns_by_project.get(api_task.get("projectId", ""), []),
                )
                completed.append(task)
                seen_ids.add(task.api_id)
    # Completed tasks go after the open ones, grouped by project in the same
    # order, sorted by sortOrder within each project.
    project_order = {p["name"]: i for i, p in enumerate(projects)}
    completed.sort(key=lambda t: (project_order.get(t.list_name, 99), t.order))
    tasks.extend(completed)
    stats["completed"] = len(completed)
    return tasks, stats


def run_backup(
    client: Client, out_path: str, completed_since: date = COMPLETED_SINCE
) -> dict:
    """Fetch everything and write the native backup CSV + manifest."""
    tasks, stats = fetch_all_tasks(client, completed_since)
    write_backup(tasks, out_path)
    manifest = {
        "generated_by": "ticktickback",
        "format_version": "7.2",
        "tasks_total": len(tasks),
        "open": stats["open"],
        "completed": stats["completed"],
        "projects": stats["projects"],
        "known_gaps": [
            "Inbox: not available via the Open API, so Inbox tasks are "
            "missing from this file.",
            "Reminder: the Open API does not return reminders; the Reminder "
            "column is empty in this file.",
            "Is All Day: some rows in a manual backup have an empty Is All "
            "Day cell even though the API returns true/false for those "
            "tasks; this file emits the API value, so those rows differ.",
            "Column Order: filled from the project columns array where known.",
            "Tags: the API returns tags lowercased; a manual backup "
            "preserves display case, so tags can differ in case.",
        ],
    }
    manifest_path = out_path.rsplit(".", 1)[0] + ".manifest.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)
    return manifest
