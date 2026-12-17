"""Doc guard: am-welcome is app-neutral (plugin split plan, section C.5).

am-welcome ships in archi-magic-core, so core-only and core+rhino users
run it too. The description must not promise Revit, the body must branch
on the installed parts (from list-skills.ps1 output), and the office
files, language and orchestrator sections must stay. The trigger phrases
stay as they were, so no other skill's triggers collide with them.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
MARKER = "## House rules (all am-* skills)"
MAX_BODY_LINES = 300

TRIGGERS = [
    "what is archi-magic",
    "how do I use archi-magic",
    "what can archi-magic do",
    "what can you do in Revit",
    "how do I use Claude with Revit",
    "getting started with archi-magic",
    "I'm new to archi-magic",
    "where do I start with Revit",
    "where is our office template",
    "remember where our office standards are",
    "change my archi-magic language",
    "talk to me in Chinese",
    "enable orchestrator mode",
    "disable orchestrator mode",
    "change my orchestration preference",
]


def read_skill():
    return (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").replace(
        "\r\n", "\n"
    )


class AppNeutralTest(unittest.TestCase):
    def setUp(self):
        self.text = read_skill()
        self.body = self.text.split(MARKER)[0]
        self.description = next(
            line for line in self.text.splitlines()
            if line.startswith("description:")
        )

    def test_description_makes_no_revit_promise(self):
        self.assertNotIn("teach how to use Claude with Revit",
                         self.description)
        self.assertIn("with the tools they have installed",
                      self.description)

    def test_trigger_phrases_unchanged(self):
        for trigger in TRIGGERS:
            self.assertIn('"%s"' % trigger, self.description)

    def test_branches_on_installed_parts(self):
        # Branch markers come from list-skills.ps1 output, not from a
        # plugin manifest the skill cannot read after the split.
        self.assertIn("list-skills.ps1", self.body)
        self.assertIn("`am-pyrevit7-setup` or `am-safe-change`", self.body)
        self.assertIn("`am-rhino-setup`", self.body)
        self.assertIn("core only", self.body)

    def test_revit_setup_is_branch_gated(self):
        for heading in ("### Revit part", "### Rhino part",
                        "### Core only"):
            self.assertIn(heading, self.body)
        self.assertIn("Revit part only", self.body)
        self.assertIn("Rhino part only", self.body)

    def test_app_neutral_sections_stay(self):
        for heading in ("## Language: how skills talk to you",
                        "## Orchestrator mode: optional delegation "
                        "preference",
                        "## Office files: where the template lives"):
            self.assertIn(heading, self.body)

    def test_body_within_line_cap(self):
        self.assertLessEqual(self.body.count("\n"), MAX_BODY_LINES)


if __name__ == "__main__":
    unittest.main()
