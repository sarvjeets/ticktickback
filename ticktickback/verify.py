"""Compare two native backup CSVs and report the differences.

Comparison is keyed by task identity (list + title + created time), not by
file position, because a fresh API-generated backup may order lists
differently from a manual one. Differences are summarized per column so a
known gap (e.g. the empty Reminder column) shows up as one line, not a wall
of diffs.

Repeating tasks have several rows sharing that key -- one per completed
occurrence -- and all share the same sortOrder, so file order within a key
does not pair occurrences correctly. Rows are therefore matched by their
dates first (start, due, completed); only if no candidate shares the dates
does the comparison fall back to the closest match.

Differences are split into expected and unexpected. Expected differences
are the known limits of the Open API (the Inbox, empty reminders,
lowercase tags, blank Is All Day cells); unexpected differences are real
discrepancies between the two files.
"""

from __future__ import annotations

from collections import Counter

from .csv_io import parse_backup
from .model import Task


class Diff:
    """The differences between two backups, split into expected and unexpected.

    Expected differences are the known limits of TickTick's public Open API
    (see _is_expected_*). Everything else is unexpected -- a real
    difference between the two files.
    """

    def __init__(self) -> None:
        self.rows_a = 0
        self.rows_b = 0
        self.matched = 0
        self.only_in_a: list[str] = []
        self.only_in_a_expected: list[str] = []
        self.only_in_b: list[str] = []
        self.column_diffs: Counter = Counter()
        self.column_diffs_expected: Counter = Counter()
        self.examples: list[str] = []
        self.examples_expected: list[str] = []

    def is_identical(self) -> bool:
        return (
            not self.only_in_a
            and not self.only_in_a_expected
            and not self.only_in_b
            and not self.column_diffs
            and not self.column_diffs_expected
            and self.rows_a == self.rows_b
        )

    def has_unexpected(self) -> bool:
        return bool(self.only_in_a or self.only_in_b or self.column_diffs)


def _key(task: Task) -> tuple:
    return (task.list_name, task.title, task.created_time)


def _row_values(task: Task) -> dict:
    from .csv_io import _task_to_row
    from .model import COLUMNS

    return dict(zip(COLUMNS, _task_to_row(task)))


def _diff_columns(values_a: dict, values_b: dict, ignore: set[str]) -> dict:
    """Columns where the two rows differ (excluding ignored + ids)."""
    out = {}
    for column in values_a:
        if column in ignore or column in ("taskId", "parentId"):
            continue
        if values_a[column] != values_b[column]:
            out[column] = (values_a[column], values_b[column])
    return out


def _pick_candidate(values_a: dict, candidates: list, ignore: set[str]):
    """Pick the candidate row that best matches values_a.

    Repeating tasks have several rows sharing (list, title, created time),
    one per completed occurrence, all with the same sortOrder -- so file
    order within a key does not pair occurrences correctly. Prefer a
    candidate whose dates match exactly (the same occurrence); otherwise
    take the one with the fewest differing columns.
    """
    dates_a = (
        values_a["Start Date"],
        values_a["Due Date"],
        values_a["Completed Time"],
    )
    for task_b, values_b in candidates:
        dates_b = (
            values_b["Start Date"],
            values_b["Due Date"],
            values_b["Completed Time"],
        )
        if dates_b == dates_a:
            return task_b, values_b
    best = None
    best_diffs = None
    for task_b, values_b in candidates:
        diffs = _diff_columns(values_a, values_b, ignore)
        if best_diffs is None or len(diffs) < len(best_diffs):
            best, best_diffs = (task_b, values_b), diffs
            if not diffs:
                break
    return best


def _is_expected_column_diff(column: str, value_a: str, value_b: str) -> bool:
    """True if this column difference is a known API limitation."""
    if column == "Reminder":
        # The Open API returns no reminders, so a generated backup has none.
        return value_b == ""
    if column == "Tags":
        # The API lowercases tags; only the case differs.
        return value_a.lower() == value_b.lower()
    if column == "Is All Day":
        # Some manual rows have an empty cell where the API says false.
        return value_a == "" and value_b == "false"
    return False


def _is_expected_missing(task: Task) -> bool:
    """True if a row missing from the generated file is a known API limit."""
    # The Inbox is invisible to the Open API.
    return task.list_name == "Inbox"


def compare(path_a: str, path_b: str, ignore_columns: set[str] | None = None) -> Diff:
    """Compare the backup at path_a (reference) with path_b (generated)."""
    ignore = ignore_columns or set()
    _, tasks_a = parse_backup(path_a)
    _, tasks_b = parse_backup(path_b)
    diff = Diff()
    diff.rows_a, diff.rows_b = len(tasks_a), len(tasks_b)

    by_key_b: dict[tuple, list] = {}
    for task in tasks_b:
        by_key_b.setdefault(_key(task), []).append((task, _row_values(task)))

    for task_a in tasks_a:
        candidates = by_key_b.get(_key(task_a), [])
        if not candidates:
            title = f"{task_a.list_name} / {task_a.title}"
            if _is_expected_missing(task_a):
                diff.only_in_a_expected.append(title)
            else:
                diff.only_in_a.append(title)
            continue
        values_a = _row_values(task_a)
        task_b, values_b = _pick_candidate(values_a, candidates, ignore)
        idx = next(i for i, (tb, _) in enumerate(candidates) if tb is task_b)
        candidates.pop(idx)
        diff.matched += 1
        for column, (va, vb) in _diff_columns(values_a, values_b, ignore).items():
            example = (
                f"{task_a.list_name} / {task_a.title[:50]}: "
                f"{column}: {va[:60]!r} != {vb[:60]!r}"
            )
            if _is_expected_column_diff(column, va, vb):
                diff.column_diffs_expected[column] += 1
                if len(diff.examples_expected) < 5:
                    diff.examples_expected.append(example)
            else:
                diff.column_diffs[column] += 1
                if len(diff.examples) < 5:
                    diff.examples.append(example)
    for remaining in by_key_b.values():
        for task, _ in remaining:
            diff.only_in_b.append(f"{task.list_name} / {task.title}")
    return diff


def format_diff(diff: Diff) -> str:
    lines = [
        f"rows: reference={diff.rows_a} generated={diff.rows_b} matched={diff.matched}",
        f"only in reference: {len(diff.only_in_a) + len(diff.only_in_a_expected)}"
        f" ({len(diff.only_in_a_expected)} expected)",
        f"only in generated: {len(diff.only_in_b)}",
    ]
    if diff.only_in_a_expected or diff.column_diffs_expected:
        lines.append("Expected differences (known API limits):")
        if diff.only_in_a_expected:
            by_list = Counter(
                title.split(" / ", 1)[0] for title in diff.only_in_a_expected
            )
            lines.append(
                "  only in reference: %d (%s)"
                % (
                    len(diff.only_in_a_expected),
                    ", ".join(f"{name} ({n})" for name, n in by_list.items()),
                )
            )
        if diff.column_diffs_expected:
            lines.append("  column diffs:")
            for column, count in diff.column_diffs_expected.most_common():
                lines.append(f"    {column}: {count} rows")
        for example in diff.examples_expected:
            lines.append(f"  e.g. {example}")
    if diff.has_unexpected():
        lines.append("Unexpected differences:")
        if diff.only_in_a:
            lines.append(f"  only in reference: {len(diff.only_in_a)}")
            for title in diff.only_in_a[:100]:
                lines.append(f"    - {title}")
            if len(diff.only_in_a) > 100:
                lines.append(f"    ... and {len(diff.only_in_a) - 100} more")
        if diff.only_in_b:
            lines.append(f"  only in generated: {len(diff.only_in_b)}")
            for title in diff.only_in_b[:100]:
                lines.append(f"    + {title}")
            if len(diff.only_in_b) > 100:
                lines.append(f"    ... and {len(diff.only_in_b) - 100} more")
        if diff.column_diffs:
            lines.append("  column diffs:")
            for column, count in diff.column_diffs.most_common():
                lines.append(f"    {column}: {count} rows")
        for example in diff.examples:
            lines.append(f"  e.g. {example}")
    return "\n".join(lines)
