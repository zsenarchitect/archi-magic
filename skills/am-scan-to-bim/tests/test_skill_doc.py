"""Doc guards for am-scan-to-bim.

SKILL.md, the README, the reference and the script must agree:
trigger phrases, input extensions, exit codes, the boundary
statements, the not-verified-on-a-real-scan statement, the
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

import scan_to_bim as sb  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "scan_to_bim.py")
        cls.readme = read(REPO_ROOT / "README.md")
        cls.ref = read(SKILL_DIR / "references"
                       / "cloud2bim-and-plan.md")
        cls.house = read(REPO_ROOT / "HOUSE-RULES.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-scan-to-bim\n", self.skill)
        for phrase in ('"convert this scan to BIM"',
                       '"point cloud to IFC"',
                       '"scan to BIM"'):
            self.assertIn(phrase, self.skill)
            self.assertIn(phrase, self.readme)

    def test_extensions_and_keys_agree(self):
        for ext in sb.INPUT_EXTS:
            self.assertIn("`%s`" % ext, self.skill, ext)
        for key in sb.TUNING:
            self.assertIn("`%s`" % key, self.ref, key)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad plan", "3 refused before",
                     "4 Cloud2BIM not found", "5 probe, run"):
            self.assertIn(text, self.skill)
            self.assertIn(text, self.script)

    def test_boundaries_and_limits_stated(self):
        for text in ("Not verified on a real scan",
                     "no MEP, stairs, furniture or structure",
                     "am-ifc-check",
                     "cloud2entities.py",
                     "MIT"):
            self.assertIn(text, self.skill, text)
        self.assertIn("VaclavNezerka/Cloud2BIM", self.ref)

    def test_line_cap_and_house_tail(self):
        lines = self.skill.splitlines()
        tail_start = lines.index("## House rules (all am-* skills)")
        self.assertLessEqual(tail_start, 300)
        tail = "\n".join(lines[tail_start:]).strip()
        self.assertEqual(tail, self.house.strip())


if __name__ == "__main__":
    unittest.main()
