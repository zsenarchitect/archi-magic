"""Doc guards for plugins/revit/skills/am-param-qa/SKILL.md and its references.

The rename-by-migration facts (issue #190) and the inventory usage rules
(issue #100) lived only in issue comments once. These tests fail when an
edit removes them, or when the skill outgrows the 300-line cap that
applies when it moves to a plugin.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.rename = read(SKILL_DIR / "references" / "rename-by-migration.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-param-qa\n", self.skill)
        for phrase in ('"are my parameters filled in"',
                       '"parameter inventory"'):
            self.assertIn(phrase, self.skill)

    def test_inventory_usage_rules_present(self):
        # Issue #100: a negative usage result needs proof the check works.
        for phrase in ("positive control",
                       "GetDependentElements",
                       "30+ schedules showed only 1 dependent",
                       "diff the snapshot GUIDs against the live model",
                       "roll back if `doc.Delete` returns any id other "
                       "than the parameter itself"):
            self.assertIn(phrase, self.skill)

    def test_rename_recipe_facts_present(self):
        # Issue #190: the facts that break a naive migration.
        for phrase in ("references/rename-by-migration.md",
                       "GetCombinedParameters",
                       "only when old != new",
                       "DO NOT USE - ",
                       "CONFLICT",
                       "OLD_ONLY",
                       "exactly one binding element",
                       "changed and loaded",
                       "project parameter can be renamed in place"):
            self.assertIn(phrase, self.skill)
        for phrase in ("TableCellCombinedParameterData",
                       "IsValidCombinedParameters",
                       "SetCombinedParameters",
                       "LOST_RISK",
                       "SAME_NO_PREFIX",
                       "built-in default",
                       "every element of the category",
                       "Never read a deleted"):
            self.assertIn(phrase, self.rename)

    def test_line_cap_and_house_rules_tail(self):
        lines = self.skill.rstrip().split("\n")
        self.assertLessEqual(len(lines) - 45, 300)
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-param-qa`", readme)


if __name__ == "__main__":
    unittest.main()
