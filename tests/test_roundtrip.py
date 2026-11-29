"""Parse a backup and re-emit it: the bytes must be identical.

This test proves the reader/writer reproduce TickTick's CSV dialect
exactly -- quoting, bare empty cells, LF line endings, CR newlines inside
Content. If the writer drifts from the dialect, this test fails. It runs
against the synthetic fixture in tests/fixtures/, which covers those edge
cases and is safe to commit.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ticktickback.csv_io import parse_backup, write_backup

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "synthetic.csv")


class RoundtripTest(unittest.TestCase):
    def test_roundtrip_byte_identical(self):
        meta, tasks = parse_backup(FIXTURE)
        self.assertGreater(len(tasks), 0)
        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as f:
            out = f.name
        try:
            write_backup(
                tasks,
                out,
                date=meta["date"],
                version=meta["version"][len("Version: "):],
            )
            with open(FIXTURE, "rb") as f:
                original = f.read()
            with open(out, "rb") as f:
                emitted = f.read()
            self.assertEqual(original, emitted, "round-trip bytes differ")
        finally:
            os.unlink(out)


if __name__ == "__main__":
    unittest.main()
