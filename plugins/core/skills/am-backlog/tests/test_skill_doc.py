"""Doc guards for plugins/core/skills/am-backlog/SKILL.md and references/dispositions.md.

The comments rule is the core of this skill. These tests fail when an
edit removes the rule, a disposition, or a safety rail, or when the
skill outgrows the 300-line cap that applies when it moves to a plugin.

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
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.refs = read(SKILL_DIR / "references" / "dispositions.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-backlog\n", self.skill)
        for phrase in ('"clear the backlog"', '"resolve the backlog"',
                       '"work the issue list"'):
            self.assertIn(phrase, self.skill)

    def test_comments_rule_is_a_step_not_a_footnote(self):
        self.assertIn("## The comments rule", self.skill)
        self.assertIn("check its comments first", self.skill)
        for kind in ("issue comments", "review comments", "reviews"):
            self.assertIn(kind, self.skill)
        self.assertIn("Read the comments first", self.refs)

    def test_all_dispositions_present(self):
        for disposition in ("Do now", "Done already", "Duplicate",
                           "Superseded", "Wait for the owner",
                           "Blocked by the environment"):
            self.assertIn(disposition, self.skill)
            self.assertIn(disposition, self.refs)

    def test_safety_rails_present(self):
        for rail in ("Never rebase", "Never force-push",
                     "Do not merge your own pull request",
                     "close #<number>", "Refs #<number>",
                     "fully contained in `main`",
                     "file-level diff"):
            self.assertIn(rail, self.skill + self.refs)

    def test_line_cap_and_house_rules_tail(self):
        lines = self.skill.rstrip().split("\n")
        self.assertLessEqual(len(lines) - 45, 300)
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-backlog`", readme)


if __name__ == "__main__":
    unittest.main()
