"""Doc guards for am-site-terrain.

SKILL.md, the README and the script must agree: trigger phrases, the
grid formats and outputs, the exit codes, the not-verified statement,
the 300-line cap, and the house-rules tail in full.

Run with pytest (as CI does) or the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import site_terrain as st  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "site_terrain.py")
        cls.readme = read(REPO_ROOT / "README.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-site-terrain\n", self.skill)
        for phrase in ('"make terrain from this DEM"',
                       '"put the massing on the real site"',
                       '"convert this .hgt file"'):
            self.assertIn(phrase, self.skill)

    def test_formats_and_caps_agree_with_the_script(self):
        for token in ("`.hgt`", "`.asc`", "`terrain`", "257", "129"):
            self.assertIn(token, self.skill, token)
        self.assertEqual(st.MAX_DIM, 257)
        self.assertEqual(st.DEFAULT_MAX_DIM, 129)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad input", "3 output exists"):
            self.assertIn(text, self.skill)

    def test_not_verified_statement_stays(self):
        self.assertIn("Not verified on a real terrain download",
                      self.skill)
        self.assertIn("never overwrites", self.skill)

    def test_readme_mentions_the_skill(self):
        self.assertIn("`am-site-terrain`", self.readme)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body = self.skill.rstrip()[: -len(house)]
        self.assertLessEqual(len(body.splitlines()), 300)


if __name__ == "__main__":
    unittest.main()
