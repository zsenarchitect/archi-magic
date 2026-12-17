"""Doc guards for skills/am-portfolio-layout.

These tests fail when an edit removes a rule that came from field
reports in issue #432, or when the skill outgrows the 300-line cap
that applies without the 45-line house-rules tail.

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
        cls.indesign = read(SKILL_DIR / "references" / "indesign.md")
        cls.images = read(SKILL_DIR / "references" / "image-recipes.md")

    def test_doscript_null_reference_means_syntax_error(self):
        self.assertIn("null-reference error at `DoScript`", self.indesign)
        self.assertIn("usually means a syntax error", self.indesign)
        self.assertIn(
            "Object reference not set to an instance of an object.",
            self.indesign,
        )

    def test_getactiveobject_can_fail_while_indesign_runs(self):
        self.assertIn("GetActiveObject", self.indesign)
        self.assertIn("0x800401E3", self.indesign)
        self.assertIn("MK_E_UNAVAILABLE", self.indesign)

    def test_page_titles_same_position_on_all_pages(self):
        self.assertIn(
            "Every page title sits in the same position on all pages.",
            self.skill,
        )
        self.assertIn(
            "Do not align a title to the image of one page.", self.skill
        )

    def test_video_pan_stitch_is_unreliable_ask_for_source(self):
        self.assertIn(
            "Stitching a video pan into one image is unreliable.",
            self.images,
        )
        self.assertIn(
            "Ask the user for a source render or a source frame first.",
            self.images,
        )
        self.assertIn(
            "ask for a source render or frame first", self.skill
        )

    def test_line_cap_and_house_rules_tail(self):
        lines = self.skill.rstrip().split("\n")
        self.assertLessEqual(len(lines) - 45, 300)
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-portfolio-layout`", readme)


if __name__ == "__main__":
    unittest.main()
