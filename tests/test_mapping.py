"""Unit tests for the API -> CSV mapping (mapping.py).

The mapping is tested with hand-written API payloads, so the tests need no
real account data and no network. Checking a generated backup against a
manual one is a different tool: `ticktickback verify`.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ticktickback.mapping import api_task_to_task


def _api_task(**overrides):
    task = {
        "id": "abc123",
        "title": "Buy milk",
        "kind": "TEXT",
        "tags": ["groceries"],
        "content": "2% milk",
        "status": 0,
        "priority": 0,
        "sortOrder": -1000,
        "createdTime": "2026-11-20T10:00:00.000+0000",
        "timeZone": "America/Los_Angeles",
        "isAllDay": False,
        "isFloating": False,
    }
    task.update(overrides)
    return task


class MappingTest(unittest.TestCase):
    def test_text_task(self):
        t = api_task_to_task(_api_task(), "Demo", "TASK")
        self.assertEqual(t.title, "Buy milk")
        self.assertEqual(t.kind, "TEXT")
        self.assertEqual(t.tags, ["groceries"])
        self.assertEqual(t.content, "2% milk")
        self.assertEqual(t.start_date, "")
        self.assertEqual(t.due_date, "")
        self.assertEqual(t.reminder, "")
        self.assertEqual(t.repeat, "")
        self.assertEqual(t.priority, 0)
        self.assertEqual(t.status, 0)
        self.assertEqual(t.created_time, "2026-11-20T10:00:00+0000")
        self.assertEqual(t.order, -1000)
        self.assertEqual(t.timezone, "America/Los_Angeles")
        self.assertEqual(t.is_all_day, "false")
        self.assertEqual(t.is_floating, "false")
        self.assertEqual(t.view_mode, "list")
        self.assertEqual(t.project_kind, "TASK")
        self.assertEqual(t.api_id, "abc123")

    def test_note_content_newlines_become_cr(self):
        t = api_task_to_task(
            _api_task(kind="NOTE", content="line one\nline two"), "Notes", "NOTE"
        )
        self.assertEqual(t.content, "line one\rline two")

    def test_checklist_items(self):
        t = api_task_to_task(
            _api_task(
                kind="CHECKLIST",
                items=[
                    {"title": "Passport", "status": 1},
                    {"title": "Charger", "status": 0},
                ],
            ),
            "Demo",
            "TASK",
        )
        self.assertTrue(t.is_checklist)
        self.assertEqual(t.content, "▪Passport\r▫Charger\r")
        self.assertEqual(len(t.items), 2)
        self.assertTrue(t.items[0].done)
        self.assertFalse(t.items[1].done)

    def test_repeat_kept_on_open_task(self):
        t = api_task_to_task(
            _api_task(repeatFlag="RRULE:FREQ=YEARLY;INTERVAL=1", status=0),
            "Demo",
            "TASK",
        )
        self.assertEqual(t.repeat, "FREQ=YEARLY;INTERVAL=1")

    def test_repeat_blanked_on_completed_indefinite(self):
        # A completed occurrence of an indefinitely-repeating task has an
        # empty Repeat in the backup; the rule lives on the open occurrence.
        t = api_task_to_task(
            _api_task(repeatFlag="RRULE:FREQ=DAILY;INTERVAL=1", status=2),
            "Demo",
            "TASK",
        )
        self.assertEqual(t.repeat, "")

    def test_repeat_kept_on_completed_finite(self):
        t = api_task_to_task(
            _api_task(repeatFlag="RRULE:FREQ=DAILY;COUNT=1", status=2),
            "Demo",
            "TASK",
        )
        self.assertEqual(t.repeat, "FREQ=DAILY;COUNT=1")

    def test_column_id_preserved(self):
        t = api_task_to_task(
            _api_task(columnId="abc", columnName="Someday"), "Demo", "TASK"
        )
        self.assertEqual(t.column_id, "abc")
        self.assertEqual(t.column_name, "Someday")

    def test_subtask_parent(self):
        t = api_task_to_task(_api_task(parentId="def456"), "Demo", "TASK")
        self.assertEqual(t.parent_api_id, "def456")

    def test_all_day(self):
        t = api_task_to_task(_api_task(isAllDay=True), "Demo", "TASK")
        self.assertEqual(t.is_all_day, "true")

    def test_missing_fields_default(self):
        t = api_task_to_task({}, "Demo", "TASK")
        self.assertEqual(t.title, "")
        self.assertEqual(t.status, 0)
        self.assertEqual(t.is_all_day, "false")
        self.assertEqual(t.tags, [])


if __name__ == "__main__":
    unittest.main()
