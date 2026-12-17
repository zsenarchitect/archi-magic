"""Doc guards for skills/am-sun-study.

Fail when the SKILL.md outgrows the 300-line cap (house-rules tail
aside), when the tail drifts from HOUSE-RULES.md, when a red line
is edited out, or when the README stops naming the skill.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill_raw = read(SKILL_DIR / "SKILL.md")
        # Collapse line wraps so phrase checks survive reflow.
        cls.skill = " ".join(cls.skill_raw.split())
        cls.method = " ".join(
            read(SKILL_DIR / "references" / "method.md").split())

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("name: am-sun-study", self.skill)
        for phrase in ('"sun hours"', '"winter solstice sun"',
                       '"does this facade get sun"'):
            self.assertIn(phrase, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill_raw.rstrip().endswith(house))
        lines = self.skill_raw.rstrip().split("\n")
        self.assertLessEqual(len(lines) - len(house.split("\n")), 300)

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-sun-study`", readme)

    def test_red_lines_present(self):
        for text in ("code-compliance sun-hours filing",
                     "Do not use Ladybug Tools code",
                     "AGPL-3.0",
                     "does not guess daylight saving time"):
            self.assertIn(text, self.skill)
        for text in ("NOAA", "Spencer (1971)", "pvlib",
                     "BSD-3-Clause"):
            self.assertIn(text, self.method)

    def test_references_named_in_skill_exist(self):
        for name in ("method.md", "handoff.md"):
            self.assertIn("references/" + name, self.skill)
            self.assertTrue(
                (SKILL_DIR / "references" / name).is_file())
        self.assertIn("scripts/sun_study.py", self.skill)


if __name__ == "__main__":
    unittest.main()
