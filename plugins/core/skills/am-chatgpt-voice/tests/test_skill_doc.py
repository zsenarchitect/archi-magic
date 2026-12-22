"""Doc guards for skills/am-chatgpt-voice.

Fail when the SKILL.md outgrows the 300-line cap (house-rules tail
aside), when the tail drifts from HOUSE-RULES.md, when a red line is
edited out, or when the README stops naming the skill.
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
        cls.skill = " ".join(cls.skill_raw.split())
        cls.acceptance = " ".join(
            read(SKILL_DIR / "references"
                 / "desktop-acceptance.md").split())
        cls.provider = " ".join(
            read(REPO_ROOT / "providers" / "chatgpt"
                 / "README.md").split())

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("name: am-chatgpt-voice", self.skill)
        for phrase in ('"use archi-magic in ChatGPT"',
                       '"talk to my model by voice"',
                       '"set up voice control for archi-magic"'):
            self.assertIn(phrase, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill_raw.rstrip().endswith(house))
        lines = self.skill_raw.rstrip().split("\n")
        self.assertLessEqual(len(lines) - len(house.split("\n")), 300)

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-chatgpt-voice`", readme)

    def test_red_lines_present(self):
        for text in ("No yes, no write",
                     "never removes the confirmation gate",
                     "does not change a live Revit model",
                     "Skydive is the fallback, not the path",
                     "no developer API",
                     "Low confidence means ask",
                     "viewer_auto_show"):
            self.assertIn(text, self.skill)
        for text in ("not verified on a real desktop",
                     "hands off the keyboard",
                     "Revit 2026"):
            self.assertIn(text, self.acceptance)
        for text in ("never edit it by hand, never commit it",
                      "one MCP server",
                      "Not verified"):
            self.assertIn(text, self.provider)


if __name__ == "__main__":
    unittest.main()
