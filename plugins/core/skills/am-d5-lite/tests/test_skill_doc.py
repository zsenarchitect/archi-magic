"""Doc guards for am-d5-lite.

SKILL.md, the README, the references and the script must agree:
trigger phrases, the capability groups and hosts the script knows,
the exit codes, the boundary statements, the not-verified-on-live
statement, the 300-line cap, and the house-rules tail in full.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import d5_lite as d5  # noqa: E402


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.script = read(SKILL_DIR / "scripts" / "d5_lite.py")
        cls.readme = read(REPO_ROOT / "README.md")
        cls.plan_ref = read(SKILL_DIR / "references"
                            / "operations-and-plan.md")
        cls.works_ref = read(SKILL_DIR / "references" / "d5-works-mcp.md")

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-d5-lite\n", self.skill)
        for phrase in ('"adjust the D5 Lite scene"',
                       '"batch render in D5 Lite"',
                       '"check the D5 Lite connection"'):
            self.assertIn(phrase, self.skill)
            self.assertIn(phrase, self.readme)

    def test_groups_and_hosts_agree_with_the_script(self):
        for group in d5.GROUPS:
            self.assertIn(group, self.plan_ref, group)
        for host in d5.HOSTS:
            self.assertIn("`%s`" % host, self.skill, host)
            self.assertIn(d5.MIN_LITE_VERSION[host], self.skill, host)
        for ext in d5.FORBIDDEN_EXTS:
            self.assertIn("`%s`" % ext, self.skill, ext)

    def test_exit_codes_agree(self):
        for text in ("0 done", "2 bad plan", "3 refused before",
                     "4 D5 Lite CLI not found", "5 probe, run"):
            self.assertIn(text, self.skill)
            self.assertIn(text, self.script)

    def test_boundaries_and_not_verified_stay(self):
        self.assertIn("Not verified on a live D5 Lite", self.skill)
        self.assertIn("cannot control D5 Render itself", self.skill)
        self.assertIn("No headless mode and no render farm", self.skill)
        self.assertIn("cannot place library assets by asset ID",
                      self.skill)
        self.assertIn("SketchUp only", self.skill)
        self.assertIn(".3dm", self.skill)

    def test_works_mcp_reference(self):
        for tool in ("search_free_products", "get_free_product_detail",
                     "create_free_download_url"):
            self.assertIn(tool, self.works_ref)
        self.assertIn("does not place assets", self.works_ref)
        self.assertIn("does not render", self.works_ref)
        self.assertIn("D5A files are outside", self.works_ref)
        self.assertIn("references/d5-works-mcp.md", self.skill)
        self.assertIn("references/operations-and-plan.md", self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        body_lines = len(self.skill.rstrip().split("\n")) \
            - len(house.split("\n"))
        self.assertLessEqual(body_lines, 300)

    def test_readme_mentions_the_skill_twice(self):
        self.assertGreaterEqual(self.readme.count("`am-d5-lite`"), 2)

    def test_handoff_copy_matches_the_source(self):
        source = read(REPO_ROOT / "scripts" / "lib" / "handoff.py")
        copy = read(SKILL_DIR / "scripts" / "handoff.py")
        self.assertEqual(copy, source)
        self.assertIn("am-d5-lite",
                      read(SKILL_DIR / "references" / "handoff.md"))
        self.assertIn("references/handoff.md", self.skill)
        self.assertIn('produces: "image-set"', self.skill)


if __name__ == "__main__":
    unittest.main()
