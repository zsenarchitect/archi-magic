"""Doc guards for plugins/revit/skills/am-naming-standards/SKILL.md.

The saved recheck prompt rules backfill a field report on issue
#104: a saved prompt pinned the full model title, the agent
policy and a note element id, and all three values changed
before the next run. These tests fail when an edit removes a
rule, or when the skill outgrows the 300-line cap that applies
when it moves to a plugin.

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
        cls.raw = read(SKILL_DIR / "SKILL.md")
        # Collapse line wraps so a phrase check does not depend
        # on where a paragraph happens to break.
        cls.skill = " ".join(cls.raw.split())
        cls.readme = " ".join(read(REPO_ROOT / "README.md").split())

    def test_saved_recheck_prompt_rules_present(self):
        self.assertIn("## Saved recheck prompts", self.skill)
        for phrase in (
            "Key the project on a stable part of the model title",
            "Do not stop in silence",
            "Read the agent policy with `get_context` at run time",
            "Do not pin the policy in the prompt",
            "Find each view by name",
            "Find each note by its first line",
            "Do not find a view or a note by element id",
        ):
            self.assertIn(phrase, self.skill)

    def test_method_only_principle_at_the_top(self):
        self.assertIn("This skill gives the method only", self.skill)
        self.assertIn("The naming rules come from the user's office",
                      self.skill)

    def test_creator_handback_and_real_properties_present(self):
        # Issue #93 rename-round cases, adopted 2026-12-17:
        # hand a name back to its creator, and build the
        # rename table from real properties, not the old name.
        for phrase in (
            "## Step 3b: Hand a name back to its creator",
            "GetWorksharingTooltipInfo",
            "@<creator> - rename per rule <n> - <old name>",
            'Set "Title on Sheet" to the old name first',
            "Build the rename table from real properties, "
            "not from the old name",
            "flag them as a merge candidate",
            "Linework-tool edge overrides",
            "list them as not checked",
        ):
            self.assertIn(phrase, self.skill)

    def test_readme_carries_the_same_rules(self):
        for phrase in (
            "do not pin the full model title, the agent policy, "
            "or element ids",
            "read the policy with `get_context` at run time",
            "find views by name and notes by first line",
            "it does not stop in silence",
        ):
            self.assertIn(phrase, self.readme)

    def test_line_cap_and_house_rules_tail(self):
        lines = self.raw.rstrip().split("\n")
        self.assertLessEqual(len(lines) - 45, 300)
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.raw.rstrip().endswith(house))


if __name__ == "__main__":
    unittest.main()
