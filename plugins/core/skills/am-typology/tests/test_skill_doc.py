"""Doc and data guards for am-typology.

The JSON file is the single source of truth. The 37 profile markdown
files carry the same fields. These tests fail when a profile is
missing, when JSON and markdown disagree, when a check loses its
failure signal, when SKILL.md outgrows the 300-line cap (house rules
excluded), or when the house-rules tail drifts from HOUSE-RULES.md.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
REPO_ROOT = SKILL_DIR.parents[1]


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read().replace("\r\n", "\n")


class TypologyDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(read(SKILL_DIR / "data" / "typologies.json"))
        cls.profiles = cls.data["typologies"]

    def test_core_thirty_plus_appendix_seven(self):
        self.assertEqual(len(self.profiles), 37)
        ids = [p["id"] for p in self.profiles]
        self.assertEqual(len(set(ids)), 37)
        core = [p["id"] for p in self.profiles if p["set"] == "core"]
        appendix = [p["id"] for p in self.profiles if p["set"] == "appendix"]
        self.assertEqual(core, [
            "hospital", "airport-terminal", "museum", "office",
            "apartment-multifamily", "hotel", "school-k12",
            "university-building", "library", "shopping-mall",
            "supermarket", "restaurant", "cafe", "warehouse-logistics",
            "factory-industrial", "laboratory", "clinic", "nursing-home",
            "kindergarten", "gym", "theater-performing-arts", "cinema",
            "church-worship", "parking-garage", "transit-station",
            "data-center", "fire-station", "courthouse",
            "single-family-house", "townhouse"])
        self.assertEqual(appendix, [
            "police-station", "retail-store", "stadium-arena",
            "senior-living", "childcare", "convention-center", "mixed-use"])
        self.assertEqual(
            sum(len(p["checks"]) for p in self.profiles), 206)

    def test_twelve_patterns(self):
        self.assertEqual(len(self.data["patterns"]), 12)
        pattern_ids = {p["id"] for p in self.data["patterns"]}
        patterns_md = read(SKILL_DIR / "references" / "patterns.md")
        for pattern_id in pattern_ids:
            self.assertIn("`{}`".format(pattern_id), patterns_md)

    def test_every_profile_file_exists_and_agrees(self):
        for profile in self.profiles:
            path = SKILL_DIR / "references" / "profiles" / (profile["id"] + ".md")
            self.assertTrue(path.exists(), "missing profile " + str(path))
            text = read(path)
            self.assertIn(profile["name_en"], text)
            self.assertIn("`{}`".format(profile["id"]), text)
            self.assertIn("- Set: " + profile["set"], text, profile["id"])
            for space in profile["must_have_spaces"]:
                self.assertIn(space, text, profile["id"])
            for check in profile["checks"]:
                self.assertIn(check["id"], text, profile["id"])
                self.assertIn(check["ask"], text, profile["id"])
                self.assertIn(check["fail_signal"], text, profile["id"])
            for band in ("small", "medium", "large"):
                self.assertIn(profile["scale_variants"][band], text, profile["id"])
            self.assertIn("typical range", text, profile["id"])

    def test_no_extra_profile_files(self):
        files = {p.stem for p in (SKILL_DIR / "references" / "profiles").glob("*.md")}
        self.assertEqual(files, {p["id"] for p in self.profiles})

    def test_schema_discipline(self):
        pattern_ids = {p["id"] for p in self.data["patterns"]}
        check_ids = []
        for profile in self.profiles:
            self.assertIn(profile["set"], ("core", "appendix"))
            self.assertIn("threshold_questions", profile)
            self.assertIsInstance(profile["threshold_questions"], list)
            self.assertIn(profile["separation_intensity"],
                          ("low", "medium", "medium-high", "high", "extreme"))
            self.assertEqual(profile["scale_bands"], ["small", "medium", "large"])
            self.assertTrue(profile["must_have_spaces"])
            self.assertTrue(profile["aliases"])
            structure = profile["structure"]
            self.assertIn("typical range", structure["range_note"].lower())
            for key in ("floor_to_floor_m", "grid_m"):
                value = structure.get(key)
                if value is not None:
                    self.assertEqual(len(value), 2, profile["id"])
                    self.assertLessEqual(value[0], value[1], profile["id"])
            for check in profile["checks"]:
                self.assertTrue(check["fail_signal"], check["id"])
                self.assertTrue(check["ask"], check["id"])
                self.assertIn(check["pattern_ref"], pattern_ids)
                check_ids.append(check["id"])
        self.assertEqual(len(check_ids), len(set(check_ids)))

    def test_index_lists_every_type(self):
        index = read(SKILL_DIR / "references" / "index.md")
        self.assertIn("core 30 + appendix 7", index)
        for profile in self.profiles:
            self.assertIn("`{}`".format(profile["id"]), index)

    def test_thresholds_reference_covers_key_flips(self):
        text = read(SKILL_DIR / "references" / "occupancy-thresholds.md")
        for phrase in ("50 occupants", "2.5 years", "control area",
                       "Open against enclosed", "self-evacuate"):
            self.assertIn(phrase, text)


class SkillDocTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = read(SKILL_DIR / "SKILL.md")
        cls.house = read(REPO_ROOT / "HOUSE-RULES.md").strip()

    def test_frontmatter_name_and_triggers(self):
        self.assertIn("\nname: am-typology\n", self.skill)
        for phrase in ('"typology profile"', '"check my clinic layout"',
                       '"which occupancy group is this"'):
            self.assertIn(phrase, self.skill)

    def test_trigger_phrases_are_unique_across_skills(self):
        description = re.search(r"(?m)^description:\s*(.+)$", self.skill).group(1)
        mine = {p.strip().lower() for p in re.findall(r'"([^"]+)"', description)}
        self.assertTrue(mine)
        for other in sorted((REPO_ROOT / "skills").glob("*/SKILL.md")):
            if other.parent.name == "am-typology":
                continue
            match = re.search(r"(?m)^description:\s*(.+)$", read(other))
            if not match:
                continue
            theirs = {p.strip().lower()
                      for p in re.findall(r'"([^"]+)"', match.group(1))}
            self.assertFalse(mine & theirs,
                             "shared trigger with " + other.parent.name)

    def test_data_discipline_is_stated(self):
        for phrase in ("typical range", "not a code value",
                       "not a code review", "threshold"):
            self.assertIn(phrase, self.skill)

    def test_line_cap_and_house_rules_tail(self):
        house_lines = len(self.house.split("\n"))
        body_lines = len(self.skill.rstrip().split("\n")) - house_lines
        self.assertLessEqual(body_lines, 300)
        self.assertTrue(self.skill.rstrip().endswith(self.house))

    def test_readme_mentions_the_skill_twice(self):
        readme = read(REPO_ROOT / "README.md")
        self.assertGreaterEqual(readme.count("`am-typology`"), 2)

    def test_scripts_are_ascii_and_use_with_open(self):
        for script in (SKILL_DIR / "scripts").glob("*.py"):
            text = read(script)
            text.encode("ascii")  # raises on a non-ASCII character
            for line in text.split("\n"):
                if re.search(r"(?<![\w.])open\(", line):
                    self.assertTrue(line.strip().startswith("with "),
                                    script.name + ": " + line)


if __name__ == "__main__":
    unittest.main()


class TestRangeStrength20261216(unittest.TestCase):
    def test_every_profile_labels_range_strength(self):
        data = json.loads((SKILL_DIR / "data" / "typologies.json").read_text(encoding="utf-8"))
        for prof in data["typologies"]:
            st = prof["structure"]
            self.assertIn(st["range_strength"], ("spot-checked", "experience-default"), prof["id"])
            profile = (SKILL_DIR / "references" / "profiles" / (prof["id"] + ".md")).read_text(encoding="utf-8")
            self.assertIn("Range strength: " + st["range_strength"], profile, prof["id"])
