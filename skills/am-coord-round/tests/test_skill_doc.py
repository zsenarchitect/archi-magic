"""Doc guards for am-coord-round.

SKILL.md, the README, the references and the script must agree:
trigger phrases, the four log verbs, the two-counter rule, the exit
codes, the bookkeeping boundary, the not-verified statement, the
300-line cap, and the house-rules tail in full.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import coord_round as cr  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "coord_round.py")
        cls.readme = read(REPO_ROOT / "README.md")
        cls.protocol = read(SKILL_DIR / "references" / "protocol.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-coord-round\n", self.skill)
        for phrase in ('"coordinate the trades"',
                       '"coordination round"',
                       '"zero clashes report"'):
            self.assertIn(phrase, self.skill)
            self.assertIn(phrase, self.readme)

    def test_verbs_agree_with_the_script(self):
        for verb in cr.VERBS:
            self.assertIn(verb, self.skill, verb)
            self.assertIn(verb, self.protocol, verb)
        for status in cr.ELEMENT_STATES:
            self.assertIn(status, self.skill, status)
            self.assertIn(status, self.protocol, status)

    def test_two_counter_rule_stays(self):
        for text in ("CLASHES counts geometry collisions only",
                     "CODE ISSUES counts code and clearance items",
                     "Never merge CLASHES and CODE ISSUES",
                     "Clearance space is not a collision"):
            self.assertIn(text, self.skill, text)
        self.assertIn("geometry collisions only", self.readme)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad input", "3 refused"):
            self.assertIn(text, self.skill)
        self.assertIn("Exit codes: 0 done, 2 bad input, 3 refused",
                      self.script)

    def test_boundaries_and_not_verified_stay(self):
        self.assertIn("coordination bookkeeping and acceptance",
                      self.skill)
        self.assertIn("It designs nothing, moves no", self.skill)
        self.assertIn("Not verified on a live project yet", self.skill)
        self.assertIn("am-issue-board", self.skill)
        self.assertIn("am-safe-change", self.skill)
        self.assertIn("references/protocol.md", self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body_lines = len(self.skill.rstrip().split("\n")) \
            - len(house.split("\n"))
        self.assertLessEqual(body_lines, 300)

    def test_readme_mentions_the_skill_twice(self):
        self.assertGreaterEqual(self.readme.count("`am-coord-round`"), 2)

    def test_handoff_copy_matches_the_source(self):
        source = read(REPO_ROOT / "scripts" / "lib" / "handoff.py")
        copy = read(SKILL_DIR / "scripts" / "handoff.py")
        self.assertEqual(copy, source)
        self.assertIn("am-coord-round",
                      read(SKILL_DIR / "references" / "handoff.md"))
        self.assertIn("references/handoff.md", self.skill)
        self.assertIn('produces: "findings"', self.skill)


if __name__ == "__main__":
    unittest.main()
