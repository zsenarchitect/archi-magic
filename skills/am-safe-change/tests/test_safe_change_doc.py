"""Doc guards for the dry-run leak, delete side-effect and ownership rules.

These rules come from field reports in issues #79, #28 and #429. The tests
fail when an edit removes a rule or weakens it back to the old wording, or
when the skill outgrows the 300-line cap that applies without the house
rules.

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


class SafeChangeDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.rules = read(SKILL_DIR / "references" / "rules-detail.md")
        cls.step7 = read(SKILL_DIR / "references" / "step-7-execute.md")
        cls.sync = read(SKILL_DIR / "references" / "sync-handoff.md")

    def test_dry_run_leak_check_reads_back_values(self):
        for text in (self.skill, self.rules):
            self.assertIn("the exact values the script set", text)
            self.assertIn("`doc.IsModified` alone proves neither", text)
            self.assertNotIn("read back the elements or check", text)

    def test_definition_level_change_can_leak_in_part(self):
        for text in (self.skill, self.rules):
            self.assertIn("SetGroupTypeId", text)
            self.assertIn("Do not dry-run a definition-level change", text)
        self.assertIn("change set listed only the text note", self.rules)

    def test_load_family_not_inside_project_transaction(self):
        for text in (self.skill, self.rules):
            self.assertIn("`LoadFamily` inside the project transaction", text)
            self.assertIn("rollback_incomplete", text)
            self.assertIn("TransactionGroup", text)

    def test_extra_delete_can_be_a_real_unwanted_delete(self):
        self.assertIn("real, unwanted delete", self.skill + self.step7)
        self.assertIn("hidden member of a detail group type", self.step7)
        self.assertIn("label_deletes()", self.step7)

    def test_unbound_parameter_delete_rebuilds_title_block_schedule(self):
        self.assertIn("449 deleted, 432 added", self.step7)
        self.assertIn("internal title-block revision schedule", self.step7)
        self.assertIn("net deleted", self.step7)

    def test_deleted_list_is_bare_ids_first_50(self):
        self.assertIn("bare ids only", self.skill + self.step7)
        self.assertIn("only the first 50", self.step7)
        for text in (self.skill, self.step7, self.sync):
            self.assertIn("50-id limit also applies to `changes.deleted`", text)

    def test_after_run_ownership_targets_come_from_modified(self):
        for text in (self.skill, self.sync):
            self.assertIn("changes.modified", text)
        self.assertIn("do not use the deleted ids as the after-run targets",
                      self.sync)
        self.assertIn("144", self.sync)

    def test_keep_prompt_and_capture_view_name_rules(self):
        self.assertIn("a Keep/Discard prompt will wait there", self.skill)
        self.assertIn("`capture_view` takes a view name, not a sheet number",
                      self.skill)
    def test_house_rules_forbid_substitute_safety_script(self):
        # Issue #297: the ban is general, not ownership-only, so it lives in
        # HOUSE-RULES.md and reaches every skill through the synced tail.
        house = read(REPO_ROOT / "HOUSE-RULES.md")
        sentence = ("Never write a substitute for a skill safety script; "
                    "run the file through its loader, or stop.")
        self.assertIn(sentence, house)
        self.assertIn(sentence, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        lines = self.skill.rstrip().split("\n")
        self.assertLessEqual(len(lines) - 45, 300)
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))


if __name__ == "__main__":
    unittest.main()
