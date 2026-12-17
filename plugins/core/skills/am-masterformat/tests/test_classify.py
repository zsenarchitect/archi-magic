"""Tests for plugins/core/skills/am-masterformat/scripts/classify.py.

The sixteen boundary cases of references/boundaries.md each have at
least one test. So do abstain, legacy numbers, reserved divisions,
longest-match, context rules, and the 163-keyword self-test.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import subprocess
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

from classify import Classifier, load_data  # noqa: E402


class ClassifyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()
        cls.c = Classifier(cls.data)
        cls.reserved = {d["division"] for d in cls.data["divisions"]
                        if d["status"] == "reserved"}

    def div(self, text, context=""):
        return self.c.classify(text, context=context)

    def assertDivision(self, text, division, context=""):
        row = self.div(text, context)
        self.assertEqual(row["status"], "classified", row)
        self.assertEqual(row["division"], division, row)
        return row

    def assertAbstain(self, text, candidates=None):
        row = self.div(text)
        self.assertEqual(row["status"], "abstain", row)
        self.assertIsNone(row["division"], row)
        self.assertTrue(row["ask"], row)
        if candidates is not None:
            self.assertEqual(row["candidates"], candidates, row)
        return row

    # --- decision order -------------------------------------------------
    def test_explicit_section_number_wins(self):
        row = self.assertDivision("keynote 09 21 16 gypsum", "09")
        self.assertEqual(row["method"], "explicit-section")
        self.assertEqual(row["section_hint"], "09 21 16")
        self.assertEqual(row["confidence"], "high")

    def test_explicit_section_with_suffix(self):
        row = self.assertDivision("07 42 13.A11 wall panel type", "07")
        self.assertEqual(row["section_hint"], "07 42 13")

    def test_explicit_division_words(self):
        self.assertDivision("put it in division 9", "09")

    def test_longest_phrase_wins(self):
        self.assertDivision("fire alarm", "28")
        self.assertDivision("manufactured casework", "12")
        self.assertDivision("window shades", "12")
        self.assertDivision("fire extinguisher cabinet", "10")

    def test_context_rules_correct_the_keyword(self):
        self.assertDivision("duct insulation", "23")
        self.assertDivision("pipe insulation", "22")
        self.assertDivision("elevator shaft wall partition", "09")
        self.assertDivision("cold-formed metal framing partition", "09")
        self.assertDivision("data receptacle", "27")
        self.assertDivision("masonry grout", "04")
        self.assertDivision("tile grout", "09")

    def test_context_argument_helps(self):
        row = self.div("elevator", context="partition schedule shaft wall")
        self.assertEqual(row["division"], "09", row)

    def test_chinese_keyword(self):
        self.assertDivision("石膏板", "09")
        self.assertDivision("幕墙", "08")

    # --- abstain --------------------------------------------------------
    def test_ambiguous_terms_abstain_with_question(self):
        self.assertAbstain("fire", ["21", "28", "10"])
        self.assertAbstain("casework", ["06", "12"])
        self.assertAbstain("controls", ["23", "25", "26"])
        self.assertAbstain("concrete", ["03", "09", "32"])
        self.assertAbstain("insulation", ["07", "22", "23"])

    def test_no_match_abstains(self):
        row = self.assertAbstain("unknown widget")
        self.assertEqual(row["method"], "no-match")

    def test_sheet_keynote_number_abstains(self):
        # A plain sequence number holds no division.
        self.assertAbstain("keynote 3")

    # --- legacy five-digit numbers --------------------------------------
    def test_legacy_number_maps(self):
        row = self.assertDivision("08710", "08")
        self.assertEqual(row["method"], "legacy-16div")
        self.assertEqual(row["section_hint"], "08 71 00")
        self.assertDivision("09250", "09")

    def test_legacy_split_divisions_abstain(self):
        self.assertAbstain("15400", ["21", "22", "23"])
        self.assertAbstain("16100", ["25", "26", "27", "28"])
        self.assertAbstain("02200", ["02", "31", "32", "33"])

    # --- reserved divisions never output --------------------------------
    def test_reserved_explicit_section_warns(self):
        for text in ("15 00 00", "24 10 00", "division 30", "49 00 00"):
            row = self.div(text)
            self.assertEqual(row["status"], "warning", row)
            self.assertIsNone(row["division"], row)
            self.assertTrue(row["ask"], row)

    def test_no_keyword_points_at_reserved(self):
        for entry in self.data["keywords"]:
            self.assertNotIn(entry["division"], self.reserved, entry)
            for alt in entry["alternates"]:
                self.assertNotIn(alt["division"], self.reserved, entry)
            for rule in entry["context_rules"]:
                self.assertNotIn(rule["division"], self.reserved, entry)
        for term in self.data["ambiguous_terms"]:
            for cand in term["candidates"]:
                self.assertNotIn(cand, self.reserved, term)

    def test_every_keyword_classifies_to_its_division(self):
        self.assertEqual(len(self.data["keywords"]), 163)
        for entry in self.data["keywords"]:
            row = self.div(entry["keyword"])
            self.assertEqual(row["division"], entry["division"],
                             (entry["id"], entry["keyword"], row))

    # --- the sixteen boundaries -----------------------------------------
    def test_b01_casework_06_vs_12(self):
        self.assertDivision("custom casework", "06")
        row = self.assertDivision("manufactured casework", "12")
        self.assertIn("06", [a["division"] for a in row["alternates"]])

    def test_b02_enclosure_07_vs_08(self):
        self.assertDivision("curtain wall", "08")
        self.assertDivision("waterproofing", "07")
        row = self.assertDivision("flashing at window", "07")
        self.assertTrue(row["ask"], row)

    def test_b03_hvac_23_vs_electrical_26(self):
        self.assertDivision("air handling unit", "23")
        self.assertDivision("panelboard", "26")
        self.assertDivision("lighting fixtures", "26")

    def test_b04_controls_23_09_vs_25(self):
        row = self.assertDivision("building automation system", "25")
        self.assertIn("23", [a["division"] for a in row["alternates"]])
        self.assertTrue(row["ask"], row)
        self.assertEqual(row["confidence"], "medium")

    def test_b05_power_communications_security(self):
        self.assertDivision("conduit and wire", "26")
        self.assertDivision("structured cabling", "27")
        self.assertDivision("access control", "28")
        self.assertDivision("cctv", "28")

    def test_b06_fire_three_ways(self):
        self.assertDivision("sprinkler", "21")
        self.assertDivision("fire pump", "21")
        self.assertDivision("fire alarm", "28")
        self.assertDivision("fire extinguisher cabinet", "10")

    def test_b07_metal_studs_05_vs_09(self):
        self.assertDivision("cold-formed metal framing", "05")
        self.assertDivision("metal stud partition", "09")
        self.assertDivision("gypsum board", "09")

    def test_b08_concrete_three_ways(self):
        self.assertDivision("cast-in-place concrete", "03")
        self.assertDivision("polished concrete finish", "09")
        self.assertDivision("exterior concrete paving", "32")

    def test_b09_building_line(self):
        self.assertDivision("domestic water piping", "22")
        self.assertDivision("domestic water piping site", "33")
        self.assertDivision("water main", "33")
        self.assertDivision("site electrical ductbank", "33")

    def test_b10_equipment_11_vs_furnishings_12(self):
        self.assertDivision("foodservice equipment", "11")
        self.assertDivision("laboratory equipment", "11")
        self.assertDivision("laboratory casework", "12")
        self.assertDivision("furniture", "12")

    def test_b11_insulation_coating_plaster(self):
        self.assertDivision("thermal insulation", "07")
        self.assertDivision("eifs", "07")
        self.assertDivision("plaster", "09")
        self.assertDivision("painting", "09")
        self.assertDivision("spray fireproofing", "07")

    def test_b12_site_three_ways(self):
        self.assertDivision("excavation and fill", "31")
        self.assertDivision("asphalt paving", "32")
        self.assertDivision("planting", "32")
        self.assertDivision("sanitary sewer", "33")

    def test_b13_generation_26_vs_48(self):
        self.assertDivision("standby generator", "26")
        self.assertDivision("power generation", "48")
        self.assertAbstain("generator", ["26", "48"])

    def test_b14_elevator_vs_shaft_wall(self):
        self.assertDivision("elevator", "14")
        self.assertDivision("escalator", "14")
        self.assertDivision("gypsum board shaft wall", "09")

    def test_b15_louver_08_vs_10(self):
        row = self.assertDivision("louver", "08")
        self.assertIn("10", [a["division"] for a in row["alternates"]])
        self.assertTrue(row["ask"], row)
        self.assertAbstain("access door", ["10", "08"])

    def test_b16_water_and_heat_22_vs_23(self):
        self.assertDivision("water heater", "22")
        self.assertDivision("boiler", "23")
        self.assertDivision("hydronic piping", "23")
        self.assertDivision("gas utility to boiler", "23")

    # --- command line ----------------------------------------------------
    def test_cli_arguments_and_stdin(self):
        script = str(SKILL_DIR / "scripts" / "classify.py")
        out = subprocess.run(
            [sys.executable, script, "fire alarm", "fire"],
            capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual([r["division"] for r in rows], ["28", None])
        out = subprocess.run(
            [sys.executable, script], input="curtain wall\ncasework\n",
            capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        rows = [json.loads(line) for line in out.stdout.splitlines()]
        self.assertEqual([r["status"] for r in rows],
                         ["classified", "abstain"])


if __name__ == "__main__":
    unittest.main()
