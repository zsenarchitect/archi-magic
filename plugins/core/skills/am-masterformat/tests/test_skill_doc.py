"""Doc guards for skills/am-masterformat.

The JSON data file is the single machine-readable source. These tests
fail when the references disagree with it, when a division is missing,
when the SKILL.md outgrows the 300-line cap (house-rules tail aside),
or when a red line (reserved divisions, copyright) is edited out.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]
REFERENCES = ("division-map.md", "section-examples.md",
              "drawing-spec-links.md", "boundaries.md",
              "classification-systems.md")


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        with open(SKILL_DIR / "data" / "keyword-map.json",
                  encoding="utf-8") as handle:
            cls.data = json.load(handle)
        cls.refs = {name: read(SKILL_DIR / "references" / name)
                    for name in REFERENCES}

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-masterformat\n", self.skill)
        for phrase in ('"which division"', '"what division is this in"',
                       '"which spec section"'):
            self.assertIn(phrase, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house = read(REPO_ROOT / "HOUSE-RULES.md").strip()
        self.assertTrue(self.skill.rstrip().endswith(house))
        lines = self.skill.rstrip().split("\n")
        self.assertLessEqual(len(lines) - len(house.split("\n")), 300)

    def test_readme_mentions_the_skill(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertIn("`am-masterformat`", readme)

    def test_red_lines_present(self):
        for text in ("Never output a reserved division",
                     "Do not copy CSI proprietary text",
                     "project manual table of contents governs",
                     "Abstain when nothing decides",
                     "Classify by work result"):
            self.assertIn(text, self.skill)

    def test_fifty_divisions_35_assigned_15_reserved(self):
        divisions = self.data["divisions"]
        self.assertEqual(len(divisions), 50)
        self.assertEqual([d["division"] for d in divisions],
                         ["%02d" % i for i in range(50)])
        assigned = [d for d in divisions if d["status"] == "assigned"]
        reserved = [d for d in divisions if d["status"] == "reserved"]
        self.assertEqual(len(assigned), 35)
        self.assertEqual(len(reserved), 15)
        self.assertEqual(
            [d["division"] for d in reserved],
            ["15", "16", "17", "18", "19", "20", "24", "29", "30",
             "36", "37", "38", "39", "47", "49"])

    def test_division_map_matches_json(self):
        text = self.refs["division-map.md"]
        for div in self.data["divisions"]:
            self.assertIn("| %s |" % div["division"], text)
            self.assertIn(div["scope_en"], text)
            if div["status"] == "assigned":
                self.assertIn(div["name_en"], text)
        for subgroup in {d["subgroup"] for d in self.data["divisions"]}:
            self.assertIn("## " + subgroup, text)

    def test_section_examples_cover_assigned_divisions(self):
        text = self.refs["section-examples.md"]
        for div in self.data["divisions"]:
            if div["status"] == "assigned":
                self.assertIn("| %s |" % div["division"], text)
        self.assertIn("low", text)  # confidence note for 34/35/40-48

    def test_boundary_tags_match_json(self):
        tags = set()
        for entry in self.data["keywords"]:
            tags.update(entry["boundary_tags"])
        for term in self.data["ambiguous_terms"]:
            tags.update(term["boundary_tags"])
        self.assertEqual(len(tags), 16, tags)
        text = self.refs["boundaries.md"]
        for tag in tags:
            self.assertIn("`%s`" % tag, text)
        headings = re.findall(r"^## \d+\. ", text, re.M)
        self.assertEqual(len(headings), 16)

    def test_keyword_map_shape(self):
        keywords = self.data["keywords"]
        self.assertEqual(len(keywords), 163)
        self.assertEqual([k["id"] for k in keywords],
                         ["K%03d" % i for i in range(1, 164)])
        assigned = {d["division"] for d in self.data["divisions"]
                    if d["status"] == "assigned"}
        for entry in keywords:
            self.assertIn(entry["division"], assigned, entry)
            self.assertTrue(entry["keyword"], entry)
            self.assertIn(entry["keyword"], entry["keywords"], entry)
            self.assertIn(entry["confidence"],
                          ("high", "medium", "low"), entry)
            self.assertIsInstance(entry["multi_word"], bool, entry)
            hint = entry["section_hint"]
            if hint is not None:
                self.assertTrue(hint.startswith(entry["division"] + " "),
                                entry)

    def test_references_named_in_skill_exist(self):
        for name in REFERENCES:
            self.assertIn("references/" + name, self.skill)
            self.assertTrue((SKILL_DIR / "references" / name).is_file())
        self.assertIn("data/keyword-map.json", self.skill)
        self.assertIn("scripts/classify.py", self.skill)


if __name__ == "__main__":
    unittest.main()


class TestEditionCheck20261216(unittest.TestCase):
    def test_div40_2026_title(self):
        data = json.loads((SKILL_DIR / "data" / "keyword-map.json").read_text(encoding="utf-8"))
        div40 = [d for d in data["divisions"] if d["division"] == "40"][0]
        self.assertEqual(div40["name_en"], "Process Integration")
        self.assertIn("Dynamic Standards", data["edition_basis"])
    def test_corrected_section_examples(self):
        text = (SKILL_DIR / "references" / "section-examples.md").read_text(encoding="utf-8")
        for good in ("34 41 13", "42 20 00", "44 10 00", "46 43 00", "48 14 00"):
            self.assertIn(good, text)
        for bad in ("42 41 00", "44 46 00", "48 17 00"):
            self.assertNotIn(bad, text)
