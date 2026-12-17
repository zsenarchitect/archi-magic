"""Tests for plugins/core/skills/am-are/scripts/coverage.py and data/objectives.json.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
EXPECTED_COUNTS = {"PcM": 12, "PjM": 17, "PA": 16, "PPD": 17, "PDD": 17, "CE": 12}
EXPECTED_ROUTES = {"skill": 15, "checklist": 73, "gap": 3}
EXPECTED_GAPS = ["PcM 4.1", "PjM 3.3", "PA 4.6"]


def load_coverage():
    spec = importlib.util.spec_from_file_location(
        "am_are_coverage", SKILL_DIR / "scripts" / "coverage.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_data():
    text = (SKILL_DIR / "data" / "objectives.json").read_text(encoding="utf-8")
    return json.loads(text)


class ObjectivesDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()
        cls.objectives = cls.data["objectives"]

    def test_91_objectives_with_division_counts(self):
        self.assertEqual(len(self.objectives), 91)
        for code, count in EXPECTED_COUNTS.items():
            rows = [o for o in self.objectives if o["division"] == code]
            self.assertEqual(len(rows), count, code)

    def test_ids_unique_and_well_formed(self):
        ids = [o["id"] for o in self.objectives]
        self.assertEqual(len(ids), len(set(ids)))
        for objective in self.objectives:
            code, number = objective["id"].split(" ")
            self.assertEqual(code, objective["division"])
            self.assertEqual(int(number.split(".")[0]), objective["section_no"])

    def test_fields_and_enums(self):
        for objective in self.objectives:
            for field in ("id", "division", "section_no", "section", "objective",
                          "scenario", "check", "check_type", "route", "skills"):
                self.assertIn(field, objective)
            self.assertIn(objective["check_type"],
                          ("model", "document", "process", "judgement"))
            self.assertIn(objective["route"], ("skill", "checklist", "gap"))
            self.assertTrue(objective["objective"].strip())
            self.assertTrue(objective["check"].strip())

    def test_section_names_match_division_metadata(self):
        sections = {}
        for division in self.data["divisions"]:
            for section in division["sections"]:
                sections[(division["code"], section["no"])] = section["name"]
        self.assertEqual(len(sections), 27)
        for objective in self.objectives:
            key = (objective["division"], objective["section_no"])
            self.assertEqual(objective["section"], sections[key])

    def test_route_skill_rules(self):
        for objective in self.objectives:
            if objective["route"] == "skill":
                self.assertTrue(objective["skills"], objective["id"])
            if objective["route"] == "gap":
                self.assertEqual(objective["skills"], [], objective["id"])
                self.assertEqual(objective["check_type"], "judgement")

    def test_named_skills_exist_in_repo(self):
        for objective in self.objectives:
            for skill in objective["skills"]:
                self.assertTrue(any((REPO_ROOT / "plugins" / part / "skills" / skill / "SKILL.md").is_file()
                                    for part in ("core", "revit", "rhino")),
                                "%s names missing skill %s" % (objective["id"], skill))


class CoverageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.coverage = load_coverage()
        cls.objectives = load_data()["objectives"]

    def test_summary_matches_json_counts(self):
        summary = self.coverage.summarize(self.objectives)
        self.assertEqual(summary["ALL"]["total"], 91)
        for route, count in EXPECTED_ROUTES.items():
            self.assertEqual(summary["ALL"][route], count, route)
        for code, count in EXPECTED_COUNTS.items():
            entry = summary[code]
            self.assertEqual(entry["total"], count, code)
            self.assertEqual(
                entry["skill"] + entry["checklist"] + entry["gap"], count, code)
            for route in ("skill", "checklist", "gap"):
                self.assertEqual(len(entry[route + "_ids"]), entry[route])

    def test_gap_list_is_exact(self):
        summary = self.coverage.summarize(self.objectives)
        self.assertEqual(summary["ALL"]["gap_ids"], EXPECTED_GAPS)

    def test_division_filter(self):
        summary = self.coverage.summarize(self.objectives, "PDD")
        self.assertEqual(list(summary), ["PDD"])
        self.assertEqual(summary["PDD"]["total"], 17)
        self.assertEqual(summary["PDD"]["skill"], 8)

    def test_cli_json_and_division_filter(self):
        script = str(SKILL_DIR / "scripts" / "coverage.py")
        out = subprocess.run(
            [sys.executable, script, "--division", "CE", "--json"],
            capture_output=True, text=True, check=True)
        summary = json.loads(out.stdout)
        self.assertEqual(summary["CE"]["total"], 12)
        self.assertEqual(summary["CE"]["gap"], 0)
        out = subprocess.run([sys.executable, script],
                             capture_output=True, text=True, check=True)
        self.assertIn("ALL: total 91, skill 15, checklist 73", out.stdout)
        self.assertIn("gap: PcM 4.1, PjM 3.3, PA 4.6", out.stdout)


if __name__ == "__main__":
    unittest.main()
