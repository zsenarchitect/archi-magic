"""Doc guard for the low-tier model warning.

A low-tier model must trigger a quality warning in general, not only
when it runs the orchestrator. Design judgment work (layout, modeling,
test-fit) must name a high-tier model as the recommendation. The rule
lives in HOUSE-RULES.md, in every synced SKILL.md tail, in the
am-welcome body, and in providers/shared/ARCHI-MAGIC.md.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
MARKER = "## House rules (all am-* skills)"
WARNING = (
    "If a low-tier model runs the orchestrator, or does design judgment work "
    "(layout, modeling, test-fit), warn the user first. "
    "Say that output quality can drop. "
    "Recommend a high-tier model for planning and design judgment."
)
OLD_NARROW = "If a low-end model runs the orchestrator"


def read(path):
    return Path(path).read_text(encoding="utf-8").replace("\r\n", "\n")


def skill_files():
    return sorted(REPO_ROOT.glob("skills/*/SKILL.md")) + sorted(
        REPO_ROOT.glob("plugins/*/skills/*/SKILL.md")
    )


class LowTierWarningTest(unittest.TestCase):
    def test_house_rules_carry_general_warning(self):
        self.assertIn(WARNING, read(REPO_ROOT / "HOUSE-RULES.md"))

    def test_am_welcome_body_carries_general_warning(self):
        body = read(SKILL_DIR / "SKILL.md").split(MARKER)[0]
        self.assertIn(WARNING, body)

    def test_every_skill_tail_matches_house_rules(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        files = skill_files()
        self.assertTrue(files)
        for path in files:
            self.assertTrue(
                read(path).rstrip().endswith(house),
                "%s tail differs from HOUSE-RULES.md" % path,
            )

    def test_provider_copy_carries_general_warning(self):
        self.assertIn(WARNING, read(REPO_ROOT / "providers/shared/ARCHI-MAGIC.md"))

    def test_old_orchestrator_only_warning_is_gone(self):
        paths = [REPO_ROOT / "HOUSE-RULES.md",
                 REPO_ROOT / "providers/shared/ARCHI-MAGIC.md"] + skill_files()
        for path in paths:
            self.assertNotIn(OLD_NARROW, read(path), str(path))


if __name__ == "__main__":
    unittest.main()
