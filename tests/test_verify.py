"""Tests for the backup comparison (verify.py).

Repeating tasks have several rows sharing (list, title, created time) --
one per completed occurrence -- and all share the same sortOrder, so file
order within a key does not pair occurrences correctly. The comparison
must match occurrences by their dates, not by position.

Differences are also split into expected (known API limits) and
unexpected (real discrepancies).
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ticktickback.csv_io import write_backup
from ticktickback.model import Task
from ticktickback.verify import compare


def _task(title, due, completed, status=2, content="", order=-100,
          reminder="", tags=None, is_all_day="false", list_name="Chores"):
    return Task(
        list_name=list_name,
        title=title,
        kind="TEXT",
        status=status,
        created_time="2026-01-01T10:00:00+0000",
        start_date=due,
        due_date=due,
        completed_time=completed,
        order=order,
        timezone="America/Los_Angeles",
        is_all_day=is_all_day,
        is_floating="false",
        content=content,
        reminder=reminder,
        tags=tags or [],
        view_mode="list",
        project_kind="TASK",
    )


def _occurrences():
    # Three completed occurrences of one repeating task, newest first
    # (the order a manual backup writes them).
    return [
        _task("Chore", "2026-12-01T08:00:00+0000", "2026-11-30T17:00:00+0000"),
        _task("Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000"),
        _task("Chore", "2026-11-17T08:00:00+0000", "2026-11-16T17:00:00+0000"),
    ]


def _write(tasks):
    f = tempfile.NamedTemporaryFile(suffix=".csv", delete=False)
    f.close()
    write_backup(tasks, f.name, date="2026-11-26+0000", version="7.2")
    return f.name


class VerifyTest(unittest.TestCase):
    def test_reordered_occurrences_match(self):
        a = _write(_occurrences())
        b = _write(list(reversed(_occurrences())))
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.matched, 3)
        self.assertEqual(diff.column_diffs, {})
        self.assertTrue(diff.is_identical())

    def test_missing_occurrence_reported(self):
        a = _write(_occurrences())
        b = _write(_occurrences()[:2])
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.matched, 2)
        self.assertEqual(len(diff.only_in_a), 1)
        self.assertEqual(diff.only_in_a[0], "Chores / Chore")
        self.assertTrue(diff.has_unexpected())
        self.assertFalse(diff.is_identical())

    def test_changed_due_date_reported(self):
        rows_b = _occurrences()
        rows_b[1] = _task("Chore", "2026-11-25T08:00:00+0000", "2026-11-23T17:00:00+0000")
        a = _write(_occurrences())
        b = _write(rows_b)
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.matched, 3)
        self.assertEqual(diff.column_diffs["Due Date"], 1)
        self.assertEqual(diff.column_diffs.get("Start Date", 0), 1)

    def test_changed_content_reported_despite_matching_dates(self):
        rows_b = _occurrences()
        rows_b[1] = _task(
            "Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000",
            content="edited text",
        )
        a = _write(_occurrences())
        b = _write(rows_b)
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.matched, 3)
        self.assertEqual(diff.column_diffs["Content"], 1)

    def test_expected_gaps_are_classified(self):
        # Reference: a task with a reminder, an uppercase tag and a blank
        # Is All Day, plus an Inbox row. Generated: same task with no
        # reminder, lowercase tag, Is All Day false; no Inbox row.
        ref = [
            _task("Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000",
                  reminder="PT0S", tags=["IT"], is_all_day=""),
            _task("Old", "2026-01-01T08:00:00+0000", "2026-01-01T09:00:00+0000",
                  list_name="Inbox"),
        ]
        gen = [
            _task("Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000",
                  reminder="", tags=["it"], is_all_day="false"),
        ]
        a = _write(ref)
        b = _write(gen)
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.matched, 1)
        self.assertEqual(diff.column_diffs_expected["Reminder"], 1)
        self.assertEqual(diff.column_diffs_expected["Tags"], 1)
        self.assertEqual(diff.column_diffs_expected["Is All Day"], 1)
        self.assertEqual(diff.column_diffs, {})
        self.assertEqual(diff.only_in_a_expected, ["Inbox / Old"])
        self.assertEqual(diff.only_in_a, [])
        self.assertFalse(diff.has_unexpected())
        self.assertFalse(diff.is_identical())

    def test_unexpected_diff_is_flagged(self):
        # A content change is not a known API limit.
        ref = [_task("Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000")]
        gen = [_task("Chore", "2026-11-24T08:00:00+0000", "2026-11-23T17:00:00+0000",
                     content="changed")]
        a = _write(ref)
        b = _write(gen)
        try:
            diff = compare(a, b)
        finally:
            os.unlink(a)
            os.unlink(b)
        self.assertEqual(diff.column_diffs["Content"], 1)
        self.assertEqual(diff.column_diffs_expected, {})
        self.assertTrue(diff.has_unexpected())


if __name__ == "__main__":
    unittest.main()
