"""Doc guards for am-photo-plan.

SKILL.md, the README and the script must agree: trigger phrases, the
record fields and confidence values, the exit codes, the estimate
and license warnings, the 300-line cap, and the house-rules tail.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import photo_plan as pp  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "photo_plan.py")
        cls.readme = read(REPO_ROOT / "README.md")
        cls.tools = read(SKILL_DIR / "references"
                         / "tools-and-licenses.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-photo-plan\n", self.skill)
        for phrase in ('"turn these room photos into a plan"',
                       '"plan from a phone scan"',
                       '"estimate this room from photos"'):
            self.assertIn(phrase, self.skill)

    def test_record_vocabulary_agrees_with_the_script(self):
        for word in pp.SIDES + pp.CONFIDENCE + pp.SOURCE_KINDS:
            self.assertIn("`" + word + "`", self.skill, word)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad record", "3 output exists"):
            self.assertIn(text, self.skill)
            self.assertIn(text.split(" ", 1)[0], self.script)

    def test_estimate_and_license_warnings_stay(self):
        self.assertIn("Measure on site", self.skill)
        self.assertIn("CC-BY-NC", self.skill)
        self.assertIn("CC-BY-NC", self.tools)
        self.assertIn("never overwrites", self.skill)
        self.assertIn("not verified", self.skill.lower())

    def test_readme_rows_exist(self):
        self.assertIn("`am-photo-plan`", self.readme)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body = self.skill.rstrip()[: -len(house)]
        self.assertLessEqual(len(body.splitlines()), 300)


if __name__ == "__main__":
    unittest.main()
