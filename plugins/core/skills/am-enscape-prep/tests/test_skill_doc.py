"""Doc guards for am-enscape-prep.

SKILL.md, the README, the references and the script must agree:
trigger phrases, the keyword set, the exit codes, the boundary
(no public API starts a render), the not-verified host statement,
the 300-line cap, and the house-rules tail in full.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import enscape_prep as ep  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "enscape_prep.py")
        cls.readme = read(REPO_ROOT / "README.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-enscape-prep\n", self.skill)
        for phrase in ('"prepare my Enscape views"',
                       '"check before Enscape batch render"',
                       '"audit Enscape materials"',
                       '"compare Enscape presets"'):
            self.assertIn(phrase, self.skill)

    def test_metadata_produces_findings(self):
        self.assertIn('produces: "findings"', self.skill)
        self.assertIn('next: "am-safe-change"', self.skill)

    def test_keywords_agree_with_the_script(self):
        for keyword in ep.KEYWORDS:
            self.assertIn("`%s`" % keyword, self.skill, keyword)

    def test_commands_agree_with_the_script(self):
        for command in ("audit-materials", "audit-views",
                        "audit-assets", "preset-validate",
                        "preset-compare", "preset-make",
                        "preset-distribute", "checklist"):
            self.assertIn(command, self.skill, command)
            self.assertIn(command, self.script, command)

    def test_boundary_statements_stay(self):
        for text in ("no public API",
                      "No public API starts a render",
                      "no headless mode and no cloud render",
                      "through the Enscape user interface only",
                      "no official read or write path",
                      "clicks Batch Render in Enscape by hand",
                      "Never promise an automatic render"):
            self.assertIn(text, self.skill, text)

    def test_not_verified_statement_stays(self):
        self.assertIn("not verified in a live Revit or Rhino",
                      self.skill)
        self.assertIn("never overwrites", self.skill)

    def test_preset_schema_warning_stays(self):
        self.assertIn("schema has no official documentation",
                      self.skill)
        reference = read(SKILL_DIR / "references"
                         / "preset-and-materials.md")
        self.assertIn("version upgrade can change the format",
                      reference)
        self.assertIn("not stored in the project file", reference)

    def test_host_paths_are_separate_references(self):
        revit = read(SKILL_DIR / "references" / "host-revit.md")
        rhino = read(SKILL_DIR / "references" / "host-rhino.md")
        self.assertIn("3D view", revit)
        self.assertIn("AssetID", revit)
        self.assertIn("am-safe-change", revit)
        self.assertIn("Named View", rhino)
        self.assertIn("not exposed in block user text", rhino)
        self.assertIn("RESULT_PREFIX", rhino)
        for text in (revit, rhino):
            self.assertIn("not verified in a live", text)
            self.assertIn("Batch Render", text)

    def test_exit_codes_agree(self):
        for text in ("0 done", "1 fail", "2 bad input",
                     "3 output exists"):
            self.assertIn(text, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body_lines = len(self.skill.rstrip().split("\n")) \
            - len(house.split("\n"))
        self.assertLessEqual(body_lines, 300)

    def test_readme_mentions_the_skill_twice(self):
        self.assertGreaterEqual(
            self.readme.count("`am-enscape-prep`"), 2)

    def test_handoff_wiring_is_complete(self):
        source = read(REPO_ROOT / "scripts" / "lib" / "handoff.py")
        copy = read(SKILL_DIR / "scripts" / "handoff.py")
        self.assertEqual(copy, source)
        reference = read(SKILL_DIR / "references" / "handoff.md")
        self.assertIn("am-enscape-prep", reference)
        self.assertIn("references/handoff.md", self.skill)
        shared = read(REPO_ROOT / "scripts" / "lib"
                      / "shared-files.ps1")
        self.assertIn(
            "plugins/core/skills/am-enscape-prep/scripts/handoff.py", shared)


if __name__ == "__main__":
    unittest.main()
