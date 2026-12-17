"""Tests for scripts/read_job_steps.py (issue #616).

Acceptance cases from the issue: stop a worker after step 2 of 5,
the next worker runs only steps 3 to 5; when the model changed
between two runs, the worker reads all steps again.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import read_job_steps as rjs  # noqa: E402

STEPS = ["s1", "s2", "s3", "s4", "s5"]


class ReadJobStepsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def test_next_worker_runs_only_the_left_steps(self):
        rjs.save(self.dir, "s1", "model-a", {"rooms": 10})
        rjs.save(self.dir, "s2", "model-a", {"doors": 4})
        result = rjs.status(self.dir, "model-a", STEPS)
        self.assertEqual(result["done"], ["s1", "s2"])
        self.assertEqual(result["todo"], ["s3", "s4", "s5"])
        self.assertEqual(result["stale"], [])

    def test_changed_model_reads_all_steps_again(self):
        for step in STEPS:
            rjs.save(self.dir, step, "model-a", {"x": 1})
        result = rjs.status(self.dir, "model-b", STEPS)
        self.assertEqual(result["done"], [])
        self.assertEqual(result["todo"], STEPS)
        self.assertEqual(result["stale"], STEPS)

    def test_step_file_holds_step_time_and_model(self):
        rjs.save(self.dir, "s1", "model-a", {"rooms": 10})
        record = rjs.read_step(self.dir, "s1")
        self.assertEqual(record["step"], "s1")
        self.assertEqual(record["model"], "model-a")
        self.assertTrue(record["saved_at"])
        self.assertEqual(record["result"], {"rooms": 10})

    def test_save_refuses_to_replace_another_model(self):
        rjs.save(self.dir, "s1", "model-a", {"rooms": 10})
        with self.assertRaises(ValueError):
            rjs.save(self.dir, "s1", "model-b", {"rooms": 11})
        rjs.save(self.dir, "s1", "model-b", {"rooms": 11}, force=True)
        self.assertEqual(rjs.read_step(self.dir, "s1")["model"],
                         "model-b")

    def test_collect_reads_only_this_model(self):
        rjs.save(self.dir, "s1", "model-a", {"rooms": 10})
        rjs.save(self.dir, "s2", "model-a", {"doors": 4})
        self.assertEqual(rjs.collect(self.dir, "model-a"),
                         {"s1": {"rooms": 10}, "s2": {"doors": 4}})
        self.assertEqual(rjs.collect(self.dir, "model-b"), {})

    def test_house_rules_state_the_three_lines(self):
        house = (ROOT / "HOUSE-RULES.md").read_text(encoding="utf-8")
        self.assertIn("read job with more than one step", house)
        self.assertIn("read_job_steps.py", house)
        self.assertIn("reads the files, not only the worker", house)


if __name__ == "__main__":
    unittest.main()
