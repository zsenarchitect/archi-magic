"""Doc guards for skills/am-design-principles.

The 96 rules, the JSON index, the reference files, and SKILL.md must stay
in step. These tests fail when a rule drops out of any one of them, when
the house-rules tail drifts, or when SKILL.md outgrows the 300-line cap
that applies when a skill moves to a plugin.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[3]

EXPECTED_COUNTS = {"ORD": 10, "ORG": 12, "CIR": 11, "PRO": 10,
                   "FRM": 9, "CON": 12, "GRA": 10, "INT": 14, "TAX": 8}
EXPECTED_SCRIPTABLE = {
    "ORD-03", "ORD-08", "ORG-06", "ORG-11", "CIR-04", "CIR-05",
    "PRO-02", "PRO-04", "PRO-05", "PRO-08", "CON-03", "CON-06",
    "CON-07", "GRA-01", "GRA-03", "GRA-06", "INT-02", "INT-14", "TAX-08",
}
REFERENCE_FILES = {
    "ordering-principles.md", "space-organization.md", "circulation.md",
    "proportion-scale.md", "form.md", "construction-systems.md",
    "drawing-review.md", "interior-design.md", "terminology-taxonomy.md",
    "sources.md",
    "handoff.md",
    "layout-first-pass.md",
}


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class RulesIndexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(read(SKILL_DIR / "data" / "rules.json"))
        cls.rules = cls.data["rules"]

    def test_ninety_six_rules_with_expected_group_counts(self):
        self.assertEqual(len(self.rules), 96)
        counts = {}
        for rule in self.rules:
            counts[rule["id"][:3]] = counts.get(rule["id"][:3], 0) + 1
        self.assertEqual(counts, EXPECTED_COUNTS)
        ids = [r["id"] for r in self.rules]
        self.assertEqual(len(set(ids)), 96)
        for prefix, count in EXPECTED_COUNTS.items():
            expected = {"%s-%02d" % (prefix, i) for i in range(1, count + 1)}
            self.assertEqual({i for i in ids if i.startswith(prefix)},
                             expected)

    def test_scriptable_set_is_eighteen_checks_nineteen_ids(self):
        scriptable = {r["id"] for r in self.rules if r["scriptable"]}
        self.assertEqual(scriptable, EXPECTED_SCRIPTABLE)
        self.assertEqual(self.data["scripted_checks"], 18)
        self.assertEqual(set(self.data["scriptable_rule_ids"]),
                         EXPECTED_SCRIPTABLE)
        for rule in self.rules:
            if rule["scriptable"]:
                self.assertTrue(rule["inputs"], rule["id"])
            self.assertTrue(rule["name"], rule["id"])
            self.assertTrue(rule["source"]["book"], rule["id"])
            self.assertTrue(rule["source"]["chapter"], rule["id"])

    def test_threshold_note_marks_defaults_as_adjustable(self):
        self.assertIn("adjustable defaults", self.data["note"])
        self.assertIn("not claims from the cited books", self.data["note"])


class ReferencesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(read(SKILL_DIR / "data" / "rules.json"))
        cls.refs = {p.name: read(p)
                    for p in (SKILL_DIR / "references").glob("*.md")}

    def test_reference_file_set(self):
        self.assertEqual(set(self.refs), REFERENCE_FILES)

    def test_every_rule_has_a_full_reference_entry(self):
        for rule in self.data["rules"]:
            ref_name = Path(rule["reference"]).name
            text = self.refs[ref_name]
            heading = "## %s %s" % (rule["id"], rule["name"])
            self.assertIn(heading, text)
            section = text.split(heading, 1)[1].split("\n## ", 1)[0]
            for field in ("- Check:", "- Failure signal:", "- Applies:",
                          "- Source concept:", "- Scripted check:"):
                self.assertIn(field, section, rule["id"])
            self.assertIn(rule["source"]["book"], section, rule["id"])
            if rule["scriptable"]:
                self.assertIn("yes, scripts/review.py", section, rule["id"])
            else:
                self.assertIn("agent judgment", section, rule["id"])

    def test_no_rule_heading_outside_the_index(self):
        known = {r["id"] for r in self.data["rules"]}
        for name, text in self.refs.items():
            for found in re.findall(r"^## ([A-Z]{3}-\d{2}) ", text, re.M):
                self.assertIn(found, known, "%s in %s" % (found, name))


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.house = read(REPO_ROOT / "HOUSE-RULES.md").strip()

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-design-principles\n", self.skill)
        for phrase in ('"review my layout"', '"check the design principles"',
                       '"scheme self-check"', '"fit rooms"',
                       '"subdivide a space"', '"draw a layout"'):
            self.assertIn(phrase, self.skill)

    def test_layout_first_pass_is_linked_and_complete(self):
        self.assertIn("references/layout-first-pass.md", self.skill)
        text = read(SKILL_DIR / "references" / "layout-first-pass.md")
        for phrase in ("who draws the layout", "primary, secondary",
                       "must not change", "zoning diagram",
                       "ord-05", "ord-06", "one rejected option",
                       "never say a layout is ready on number checks alone"):
            self.assertIn(phrase, text.lower(), phrase)
        typology = read(REPO_ROOT / "plugins" / "core" / "skills" / "am-typology" / "SKILL.md")
        self.assertIn("layout-first-pass.md", typology)

    def test_house_rules_tail_is_exact_and_body_fits_cap(self):
        self.assertTrue(self.skill.rstrip().endswith(self.house))
        body_lines = (len(self.skill.rstrip().splitlines())
                      - len(self.house.splitlines()))
        self.assertLessEqual(body_lines, 300)

    def test_threshold_discipline_is_stated(self):
        self.assertIn("adjustable defaults", self.skill)
        self.assertIn("not claims from the cited books", self.skill)
        self.assertIn("book title and chapter name", self.skill)

    def test_readme_registers_the_skill_twice(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertGreaterEqual(readme.count("`am-design-principles`"), 2)

    def test_no_old_namespace_and_ascii_script(self):
        for path in SKILL_DIR.rglob("*"):
            if path.is_file() and path.suffix in (".md", ".py", ".json"):
                self.assertNotIn("archi-magic" + ":am-", read(path), str(path))
        script = (SKILL_DIR / "scripts" / "review.py").read_bytes()
        self.assertTrue(all(b < 128 for b in script))


if __name__ == "__main__":
    unittest.main()


class TestEditionCheck20261216(unittest.TestCase):
    def test_checked_editions_named(self):
        text = (SKILL_DIR / "references" / "sources.md").read_text(encoding="utf-8")
        self.assertIn("5th edition", text)
        self.assertIn("9781119853374", text)
        self.assertIn("7th edition", text)
        self.assertIn("9781394279272", text)
        self.assertIn("not", text.split("other")[1][:200])
