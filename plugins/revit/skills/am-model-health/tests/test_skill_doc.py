"""Doc guards for the am-model-health backfill notes.

These tests fail when an edit removes a field-report fact that lives
only in these files: the scheduled-run PATH trap, the color scheme
entry rule, the sync deletion report, and the dangling marker check.
They also hold SKILL.md under the 300-line cap (house-rules tail
included in the count, so the cap here is stricter than the rule).

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.scheduled = read(SKILL_DIR / "recipes" / "scheduled-read-only-check.md")
        cls.color = read(SKILL_DIR / "references" / "color-fill-schemes.md")
        cls.sync = read(SKILL_DIR / "recipes" / "sync-deletion-report.md")
        cls.markers = read(SKILL_DIR / "references" / "dangling-reference-markers.md")

    def test_skill_under_line_cap_and_index_rows_present(self):
        self.assertLessEqual(len(self.skill.splitlines()), 300)
        for row in ("references/dangling-reference-markers.md",
                    "recipes/sync-deletion-report.md",
                    "filled region types aligned with a color scheme"):
            self.assertIn(row, self.skill)

    def test_scheduled_recipe_full_path_rule(self):
        self.assertIn("may not be on PATH in the tool shell or in Task Scheduler",
                      self.scheduled)
        self.assertIn("Use the full path in the scheduler command", self.scheduled)
        self.assertIn("--version", self.scheduled)
        self.assertIn("Not verified for other install types", self.scheduled)

    def test_color_scheme_entry_rule_and_align_method(self):
        self.assertIn("normalized name and by RGB", self.color)
        self.assertIn("1 to 10 units", self.color)
        self.assertIn("all area schemes have the same entries", self.color)
        self.assertIn("ColorFillSchemeEntry", self.color)
        self.assertIn("Revit adds and removes scheme entries by itself", self.color)
        self.assertIn('"delete the entry" does nothing', self.color)

    def test_sync_deletion_report_both_options(self):
        self.assertIn("DocumentChanged", self.sync)
        self.assertIn("must not be counted as the user's own deletions", self.sync)
        self.assertIn("Reload Latest", self.sync)
        self.assertIn("compare ids before and after the sync", self.sync)
        self.assertIn("opt-in report, not a default", self.sync)

    def test_dangling_marker_check(self):
        self.assertIn("target view is on no sheet", self.markers)
        self.assertIn("-/---", self.markers)
        self.assertIn("deletes the viewport", self.markers)
        self.assertIn("Revit gives no warning", self.markers)
        self.assertIn("views_not_on_sheets", self.markers)
        self.assertIn("Remove a detail view", self.markers)


if __name__ == "__main__":
    unittest.main()
