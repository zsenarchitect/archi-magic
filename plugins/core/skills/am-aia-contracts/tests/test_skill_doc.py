"""Doc guards for am-aia-contracts.

The data file, the references, and SKILL.md must agree: 52 forms,
22 red flags, 13 CA tasks, a not-legal-advice disclaimer in each
document, no fixed design-build edition year, no day count for
concealed-conditions notice, and the house-rules tail in full.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
REFERENCES = ["family-map.md", "which-form.md", "risk-allocation.md",
              "red-flags.md", "ca-duties.md"]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.refs = {name: read(SKILL_DIR / "references" / name)
                    for name in REFERENCES}
        with open(SKILL_DIR / "data" / "contracts.json",
                  encoding="utf-8") as handle:
            cls.data = json.load(handle)
        cls.all_text = cls.skill + "\n" + "\n".join(cls.refs.values())

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-aia-contracts\n", self.skill)
        for phrase in ('"which AIA form"',
                       '"check this contract for red flags"',
                       '"AIA contract checklist"'):
            self.assertIn(phrase, self.skill)

    def test_disclaimer_in_skill_and_each_reference(self):
        for name, text in [("SKILL.md", self.skill)] + \
                sorted(self.refs.items()):
            self.assertIn("Not legal advice", text, name)
            self.assertIn("does not copy AIA contract text", text, name)
            self.assertIn("current AIA list", text, name)

    def test_form_counts_agree(self):
        forms = self.data["forms"]
        self.assertEqual(len(forms), 52)
        by_series = {}
        for form in forms:
            by_series[form["series"]] = by_series.get(form["series"], 0) + 1
        self.assertEqual(by_series, {"A": 13, "B": 8, "C": 6, "D": 3,
                                     "E": 9, "G": 13})
        family_map = self.refs["family-map.md"]
        rows = re.findall(r"^\| ([A-Z]\d+[A-Z]?) \(", family_map,
                          flags=re.MULTILINE)
        self.assertEqual(sorted(rows),
                         sorted(form["id"] for form in forms))

    def test_red_flag_and_ca_counts_agree(self):
        self.assertEqual(len(self.data["red_flags"]), 22)
        for flag in self.data["red_flags"]:
            self.assertIn(flag["id"], self.refs["red-flags.md"])
        self.assertEqual(len(self.data["ca_tasks"]), 13)
        for task in self.data["ca_tasks"]:
            self.assertIn(task["duty"], self.refs["ca-duties.md"])
            for form_id in task["forms"]:
                self.assertIn(form_id,
                              [f["id"] for f in self.data["forms"]])

    def test_design_build_edition_is_not_fixed(self):
        for form in self.data["forms"]:
            if form["family"] == "design-build":
                self.assertEqual(form["edition"], "verify-current",
                                 form["id"])
        self.assertNotRegex(self.all_text,
                            r"\b[ABC]141-20\d\d\b|\bC441-20\d\d\b")

    def test_no_day_count_for_concealed_conditions(self):
        self.assertIn("prompt written notice", self.all_text)
        self.assertIn("before it disturbs", self.all_text)
        for match in re.finditer(r"concealed", self.all_text,
                                 flags=re.IGNORECASE):
            window = self.all_text[match.start():match.start() + 400]
            self.assertNotRegex(window, r"\b\d+\s*days?\b")

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body_lines = len(self.skill.rstrip().split("\n")) \
            - len(house.split("\n"))
        self.assertLessEqual(body_lines, 300)

    def test_readme_mentions_the_skill_twice(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertGreaterEqual(readme.count("`am-aia-contracts`"), 2)


if __name__ == "__main__":
    unittest.main()
