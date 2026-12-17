"""Doc guards for am-blender-model.

SKILL.md, the README and the script must agree: trigger phrases, the
object kinds and export formats the script supports, the exit codes,
the not-verified-on-live-Blender statement, the 300-line cap, and
the house-rules tail in full.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import blender_model as bm  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "blender_model.py")
        cls.readme = read(REPO_ROOT / "README.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-blender-model\n", self.skill)
        for phrase in ('"build this massing in Blender"',
                       '"make a Blender model from this spec"',
                       '"inspect this .blend file"'):
            self.assertIn(phrase, self.skill)

    def test_kinds_and_formats_agree_with_the_script(self):
        for kind in bm.OBJECT_KEYS:
            self.assertIn("`" + kind + "`", self.skill, kind)
        for ext in bm.EXPORT_FORMATS:
            self.assertIn("`" + ext + "`", self.skill, ext)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad spec", "3 output exists",
                     "4 Blender not found", "5 Blender run"):
            self.assertIn(text, self.skill)
            self.assertIn(text.split(" ", 1)[0], self.script)

    def test_not_verified_statement_stays(self):
        self.assertIn("Not verified on a live Blender", self.skill)
        self.assertIn("never overwrites", self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body_lines = len(self.skill.rstrip().split("\n")) \
            - len(house.split("\n"))
        self.assertLessEqual(body_lines, 300)

    def test_readme_mentions_the_skill_twice(self):
        self.assertGreaterEqual(self.readme.count("`am-blender-model`"), 2)

    def test_handoff_copy_matches_the_source(self):
        source = read(REPO_ROOT / "scripts" / "lib" / "handoff.py")
        copy = read(SKILL_DIR / "scripts" / "handoff.py")
        self.assertEqual(copy, source)
        self.assertIn("am-blender-model",
                      read(SKILL_DIR / "references" / "handoff.md"))


if __name__ == "__main__":
    unittest.main()
