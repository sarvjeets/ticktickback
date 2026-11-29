"""Tests for the backup assembly (backup.py)."""

import os
import sys
import unittest
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ticktickback.backup import _enrich_columns, _months, fetch_all_tasks
from ticktickback.model import Task

COLUMNS = [
    {"id": "c1", "name": "Someday", "sortOrder": 3},
    {"id": "c2", "name": "Not Sectioned", "sortOrder": -1},
]


class EnrichColumnsTest(unittest.TestCase):
    def test_lookup_by_column_id(self):
        # The API task carries a columnId; the columns array is keyed by it.
        task = Task(column_id="c1", column_name="")
        _enrich_columns(task, COLUMNS)
        self.assertEqual(task.column_order, "3")

    def test_lookup_by_column_name(self):
        task = Task(column_id="", column_name="Not Sectioned")
        _enrich_columns(task, COLUMNS)
        self.assertEqual(task.column_order, "-1")

    def test_id_wins_over_name(self):
        task = Task(column_id="c2", column_name="Someday")
        _enrich_columns(task, COLUMNS)
        self.assertEqual(task.column_order, "-1")

    def test_unknown_column_leaves_order_empty(self):
        task = Task(column_id="nope", column_name="Nope")
        _enrich_columns(task, COLUMNS)
        self.assertEqual(task.column_order, "")

    def test_no_column_info_leaves_order_empty(self):
        task = Task()
        _enrich_columns(task, COLUMNS)
        self.assertEqual(task.column_order, "")


class MonthsTest(unittest.TestCase):
    def test_half_open_windows(self):
        # Each window ends on the first day of the next month, not the
        # last day of its own month (the endpoint excludes the end date).
        self.assertEqual(
            list(_months(date(2022, 7, 1), date(2022, 8, 15))),
            [
                (date(2022, 7, 1), date(2022, 8, 1)),
                (date(2022, 8, 1), date(2022, 8, 16)),
            ],
        )

    def test_final_window_includes_today(self):
        self.assertEqual(
            list(_months(date(2026, 11, 1), date(2026, 11, 26))),
            [(date(2026, 11, 1), date(2026, 11, 27))],
        )


def _api_task(task_id, title, completed, due=None, project_id="p1",
              column_name="", column_id=""):
    return {
        "id": task_id,
        "title": title,
        "content": "",
        "desc": "",
        "kind": "TEXT",
        "tags": [],
        "items": [],
        "startDate": due or completed,
        "dueDate": due or completed,
        "repeatFlag": "",
        "priority": 0,
        "status": 2,
        "createdTime": "2022-07-01T10:00:00+0000",
        "completedTime": completed,
        "sortOrder": -100,
        "timeZone": "America/Los_Angeles",
        "isAllDay": False,
        "isFloating": False,
        "columnName": column_name,
        "columnId": column_id,
        "projectId": project_id,
        "parentId": "",
    }


class _FakeClient:
    """Mimics the real API: list_completed returns rows with a completed
    date in [start, end) -- the end date itself is excluded."""

    def __init__(self, completed_rows):
        self._completed = completed_rows

    def list_projects(self):
        return [{"id": "p1", "name": "Chores", "kind": "TASK"}]

    def project_data(self, project_id):
        return {
            "tasks": [],
            "columns": [{"id": "c2", "name": "Not Sectioned", "sortOrder": -1}],
        }

    def list_completed(self, project_ids, start, end):
        return [
            row for row in self._completed
            if start <= row["completedTime"][:10] < end
        ]


class FetchAllTasksTest(unittest.TestCase):
    def test_month_end_completions_included(self):
        rows = [
            _api_task("a", "Daily", "2022-07-31T09:00:00+0000",
                      due="2022-07-31T08:00:00+0000"),
            _api_task("b", "Daily", "2022-08-01T09:00:00+0000",
                      due="2022-08-01T08:00:00+0000"),
        ]
        tasks, stats = fetch_all_tasks(_FakeClient(rows), completed_since=date(2022, 7, 1))
        self.assertEqual(stats["completed"], 2)
        self.assertEqual(
            {t.completed_time[:10] for t in tasks}, {"2022-07-31", "2022-08-01"}
        )

    def test_completed_task_gets_column_order(self):
        # A completed row in a section must get its order from the
        # project's columns array, like an open row does.
        rows = [_api_task(
            "a", "Yearly review", "2026-11-28T12:00:00+0000",
            due="2026-11-28T08:00:00+0000", column_name="Not Sectioned",
        )]
        tasks, stats = fetch_all_tasks(
            _FakeClient(rows), completed_since=date(2026, 11, 1)
        )
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].column_name, "Not Sectioned")
        self.assertEqual(tasks[0].column_order, "-1")

    def test_split_window_covers_whole_month(self):
        # 250 completions in July 2022 force the >=200 split; the split
        # must not lose the boundary day.
        rows = []
        for i in range(250):
            day = i % 31 + 1
            rows.append(_api_task(
                f"t{i}", "Daily", f"2022-07-{day:02d}T09:00:00+0000",
                due=f"2022-07-{day:02d}T08:00:00+0000",
            ))
        tasks, stats = fetch_all_tasks(_FakeClient(rows), completed_since=date(2022, 7, 1))
        self.assertEqual(stats["completed"], 250)
        self.assertEqual(len(tasks), 250)


if __name__ == "__main__":
    unittest.main()
