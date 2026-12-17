"""Doc guards for plugins/core/skills/am-are/SKILL.md and its references.

The references and data/objectives.json must carry the same 91 rows.
The skill must stay inside the 300-line cap without the house rules.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
DIVISION_FILES = {"PcM": "pcm.md", "PjM": "pjm.md", "PA": "pa.md",
                  "PPD": "ppd.md", "PDD": "pdd.md", "CE": "ce.md"}
EXPECTED_COUNTS = {"PcM": 12, "PjM": 17, "PA": 16, "PPD": 17, "PDD": 17, "CE": 12}
TRIGGERS = ('"ARE objectives"', '"what should I check at this phase"',
            '"map this to the ARE"', '"which skill covers this objective"',
            '"ARE coverage"')


def read(path):
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.data = json.loads(read(SKILL_DIR / "data" / "objectives.json"))

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-are\n", self.skill)
        for phrase in TRIGGERS:
            self.assertIn(phrase, self.skill)

    def test_triggers_not_shared_with_other_skills(self):
        for other in (REPO_ROOT / "plugins").glob("*/skills/*/SKILL.md"):
            if other.parent.name == "am-are":
                continue
            text = read(other).lower()
            for phrase in TRIGGERS:
                self.assertNotIn(phrase.lower(), text,
                                 "%s shares trigger %s" % (other.parent.name, phrase))

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        house_lines = len(house.split("\n"))
        body_lines = len(self.skill.rstrip().split("\n")) - house_lines
        self.assertLessEqual(body_lines, 300)

    def test_judgement_boundary_and_gap_notes_present(self):
        for text in ("never gets a tool verdict", "PcM 4.1", "PjM 3.3", "PA 4.6",
                     "No skill does clash detection",
                     "original paraphrase"):
            self.assertIn(text, self.skill)

    def test_reference_rows_match_json(self):
        for code, filename in DIVISION_FILES.items():
            text = read(SKILL_DIR / "references" / filename)
            ref_ids = re.findall(r"^\| (%s \d+\.\d+) \|" % code, text, re.M)
            json_ids = [o["id"] for o in self.data["objectives"]
                        if o["division"] == code]
            self.assertEqual(ref_ids, json_ids, filename)
            self.assertEqual(len(ref_ids), EXPECTED_COUNTS[code], filename)

    def test_overview_and_cross_cutting_present(self):
        overview = read(SKILL_DIR / "references" / "overview.md")
        self.assertIn("91 objectives", overview)
        for code in DIVISION_FILES:
            self.assertIn(code, overview)
        cross = read(SKILL_DIR / "references" / "cross-cutting.md")
        for theme in ("Codes", "Contracts", "Cost", "Sustainability",
                      "Coordination and quality", "Change",
                      "Communication and records", "Risk"):
            self.assertIn(theme, cross)

    def test_readme_registers_skill_twice(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertGreaterEqual(readme.count("`am-are`"), 2)

    def test_no_old_namespace(self):
        for path in SKILL_DIR.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".py", ".json"):
                self.assertNotIn("archi-magic:" + "am-", read(path), str(path))


if __name__ == "__main__":
    unittest.main()


class TestGuidelinesCheck20261216(unittest.TestCase):
    def test_guidelines_edition_named(self):
        text = (SKILL_DIR / "references" / "overview.md").read_text(encoding="utf-8")
        self.assertIn("2026-10-01", text)
        self.assertIn("ARE-5-Guidelines.pdf", text)
        data = json.loads((SKILL_DIR / "data" / "objectives.json").read_text(encoding="utf-8"))
        self.assertIn("2026-10-01", data["source"])
