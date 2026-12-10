import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

from guideline_diff import enqueue, load_json, main, plan_review


EXAMPLES = Path(__file__).resolve().parent
INPUTS = [EXAMPLES / name for name in ("v1.json", "v2.json", "records.json")]


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.before, self.after, self.records = map(load_json, INPUTS)
        self.plan = plan_review(self.before, self.after, self.records)

    def test_split_and_criteria_change(self):
        self.assertEqual(self.plan["new_rules"], ["enthusiastic", "satisfied"])
        self.assertEqual(self.plan["review"], [
            {"id": "r01", "rule_id": "positive", "reason": "rule_removed"},
            {"id": "r03", "rule_id": "negative", "reason": "rule_changed"},
        ])
        self.assertEqual(self.plan, plan_review(self.before, self.after, self.records[::-1]))

    def test_reject_duplicate_ids(self):
        with self.assertRaisesRegex(ValueError, "unique"):
            plan_review(self.before, self.after, self.records + self.records[:1])

    def test_dry_run_preserves_inputs(self):
        initial = [path.read_bytes() for path in INPUTS]
        with tempfile.TemporaryDirectory() as directory, contextlib.redirect_stdout(io.StringIO()):
            copies = [Path(directory) / path.name for path in INPUTS]
            for path, content in zip(copies, initial):
                path.write_bytes(content)
            self.assertEqual(main(list(map(str, copies))), 0)
            self.assertEqual(initial, [path.read_bytes() for path in copies])
            self.assertEqual(set(Path(directory).iterdir()), set(copies))

    def test_csv_contains_only_review_rows(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main([*map(str, INPUTS), "--csv"]), 0)
        self.assertEqual(output.getvalue().splitlines(), [
            "record_id,rule_id,reason",
            "r01,positive,rule_removed",
            "r03,negative,rule_changed",
        ])

    def test_retry_creates_no_duplicate_rows(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "queue.sqlite"
            self.assertEqual(enqueue(db, self.plan), 2)
            self.assertEqual(enqueue(db, self.plan), 0)

    def test_database_failure_rolls_back_and_can_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "queue.sqlite"
            empty = {**self.plan, "plan_id": "empty", "review": []}
            enqueue(db, empty)
            with contextlib.closing(sqlite3.connect(db)) as connection:
                connection.execute("""
                    CREATE TRIGGER reject_second BEFORE INSERT ON review_queue
                    WHEN NEW.record_id = 'r03'
                    BEGIN SELECT RAISE(ABORT, 'forced error'); END
                """)
                with self.assertRaisesRegex(sqlite3.IntegrityError, "forced error"):
                    enqueue(db, self.plan)
                self.assertEqual(connection.execute("SELECT count(*) FROM review_queue").fetchone(), (0,))
                self.assertEqual(connection.execute("SELECT count(*) FROM plans").fetchone(), (1,))
                connection.execute("DROP TRIGGER reject_second")
            self.assertEqual(enqueue(db, self.plan), 2)


if __name__ == "__main__":
    unittest.main()
