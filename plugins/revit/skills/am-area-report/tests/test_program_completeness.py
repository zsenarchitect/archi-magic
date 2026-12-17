"""Tests for program_completeness.py (issue #615).

Acceptance cases from the issue: a standards document adds rooms
that are not in the schedule; unplaced room elements report
unplaced, not present; the report gives required and placed counts.
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import program_completeness as pc  # noqa: E402


def brief():
    return {
        "documents": [
            {"name": "space schedule", "date": "2026-01-15"},
            {"name": "design standards", "date": "2026-03-01"},
            {"name": "corrections log", "date": "2026-04-10"},
        ],
        "required": [
            {"room": "office", "min_area_m2": 20, "floor": "2",
             "source": "space schedule", "in_schedule": True},
            {"room": "janitor", "min_area_m2": 6, "floor": "1",
             "rules": "outside door", "source": "design standards",
             "in_schedule": False},
            {"room": "network", "min_area_m2": 8, "floor": "1",
             "rules": "no plumbing above",
             "source": "corrections log", "in_schedule": False},
            {"room": "electrical", "min_area_m2": 10, "floor": "1",
             "source": "design standards", "in_schedule": False},
        ],
        "model_rooms": [
            {"name": "Office", "area_m2": 22.5, "placed": True},
            {"name": "Janitor", "area_m2": 6.4, "placed": True},
            {"name": "Network", "area_m2": 0, "placed": False},
        ],
    }


class ProgramCompletenessTest(unittest.TestCase):
    def test_two_counts_and_statuses(self):
        result = pc.check(brief())
        self.assertEqual(result["required_rooms"], 4)
        self.assertEqual(result["placed_rooms"], 2)
        self.assertEqual(result["unplaced_rooms"], 1)
        self.assertEqual(result["missing_rooms"], 1)
        by_room = {r["room"]: r for r in result["rows"]}
        self.assertEqual(by_room["network"]["status"], "unplaced")
        self.assertEqual(by_room["electrical"]["status"], "missing")

    def test_not_in_schedule_note_names_the_source(self):
        result = pc.check(brief())
        by_room = {r["room"]: r for r in result["rows"]}
        self.assertIn("not in the schedule, required by design "
                      "standards", by_room["janitor"]["note"])
        self.assertNotIn("note", by_room["office"])

    def test_placed_below_minimum_is_flagged(self):
        data = brief()
        data["model_rooms"][1]["area_m2"] = 4.0
        result = pc.check(data)
        by_room = {r["room"]: r for r in result["rows"]}
        self.assertEqual(by_room["janitor"]["status"], "placed")
        self.assertIn("below the minimum", by_room["janitor"]["note"])

    def test_conflict_keeps_the_newer_document(self):
        data = brief()
        data["required"].append(
            {"room": "janitor", "min_area_m2": 9, "floor": "1",
             "source": "corrections log", "in_schedule": False})
        result = pc.check(data)
        self.assertEqual(len(result["conflicts"]), 1)
        conflict = result["conflicts"][0]
        self.assertEqual(conflict["kept"], 9)
        self.assertEqual(conflict["kept_source"], "corrections log")
        by_room = {r["room"]: r for r in result["rows"]}
        self.assertEqual(by_room["janitor"]["min_area_m2"], 9)
        self.assertEqual(result["required_rooms"], 4)

    def test_doc_guard(self):
        skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        recipe = (SKILL_DIR / "references" /
                  "program-completeness.md").read_text(encoding="utf-8")
        self.assertIn("program-completeness.md", skill)
        self.assertIn("program_completeness.py", recipe)
        self.assertIn('"program completeness"', skill)


if __name__ == "__main__":
    unittest.main()
