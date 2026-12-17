"""Behaviour tests for scripts/lookup.py and scripts/check.py.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
LOOKUP = SKILL_DIR / "scripts" / "lookup.py"
CHECK = SKILL_DIR / "scripts" / "check.py"


def run(script, *args):
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True, text=True, encoding="utf-8", timeout=60)


class LookupTest(unittest.TestCase):
    def test_lookup_by_id(self):
        result = run(LOOKUP, "hospital")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Hospital", result.stdout)
        self.assertIn("typical range", result.stdout)
        self.assertIn("hospital-clean-dirty-crossing", result.stdout)

    def test_lookup_by_alias_and_scale(self):
        result = run(LOOKUP, "MOB", "--scale", "large")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Clinic", result.stdout)
        self.assertIn("**large**", result.stdout)
        self.assertNotIn("**small**", result.stdout)

    def test_lookup_by_chinese_name(self):
        result = run(LOOKUP, "综合医院")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hospital", result.stdout)

    def test_lookup_field_only(self):
        result = run(LOOKUP, "clinic", "--field", "circulation")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## Circulation", result.stdout)
        self.assertNotIn("## Must-have spaces", result.stdout)

    def test_lookup_json(self):
        result = run(LOOKUP, "hotel", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        profile = json.loads(result.stdout)
        self.assertEqual(profile["id"], "hotel")
        self.assertTrue(profile["checks"])

    def test_lookup_miss_prints_candidates_and_exits_2(self):
        result = run(LOOKUP, "hospita")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Candidates", result.stderr)
        self.assertIn("hospital", result.stderr)

    def test_list_filter_by_separation(self):
        result = run(LOOKUP, "--list", "--separation", "extreme")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("`hospital`", result.stdout)
        self.assertIn("`courthouse`", result.stdout)
        self.assertNotIn("`office`", result.stdout)

    def test_list_all_thirty_seven(self):
        result = run(LOOKUP, "--list", "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual(len(rows), 37)
        self.assertEqual(
            len([r for r in rows if r["set"] == "core"]), 30)
        self.assertEqual(
            len([r for r in rows if r["set"] == "appendix"]), 7)

    def test_new_core_types_resolve_by_name(self):
        for query, expected in (
                ("supermarket", "supermarket"), ("cafe", "cafe"),
                ("gym", "gym"), ("cinema", "cinema"),
                ("townhouse", "townhouse"),
                ("nursing home", "nursing-home"),
                ("kindergarten", "kindergarten"),
                ("retail mall", "shopping-mall")):
            result = run(LOOKUP, query, "--format", "json")
            self.assertEqual(result.returncode, 0, query + result.stderr)
            profile = json.loads(result.stdout)
            self.assertEqual(profile["id"], expected, query)
            self.assertEqual(profile["set"], "core", query)

    def test_appendix_types_still_resolve(self):
        for query in ("police station", "senior living", "childcare",
                      "mixed-use"):
            result = run(LOOKUP, query, "--format", "json")
            self.assertEqual(result.returncode, 0, query + result.stderr)
            self.assertEqual(json.loads(result.stdout)["set"], "appendix")

    def test_compare_two_types(self):
        result = run(LOOKUP, "--compare", "hospital", "clinic")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Hospital", result.stdout)
        self.assertIn("Clinic", result.stdout)
        self.assertIn("Separation intensity", result.stdout)

    def test_compare_miss_exits_2(self):
        result = run(LOOKUP, "--compare", "hospital", "nope-nope")
        self.assertEqual(result.returncode, 2)


class CheckTest(unittest.TestCase):
    def write_answers(self, payload):
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(payload, handle)
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    def test_template_has_every_check_unknown(self):
        result = run(CHECK, "--typology", "hospital", "--template")
        self.assertEqual(result.returncode, 0, result.stderr)
        template = json.loads(result.stdout)
        self.assertEqual(template["typology"], "hospital")
        self.assertTrue(template["answers"])
        self.assertEqual(set(template["answers"].values()), {"unknown"})

    def test_all_pass_exits_0(self):
        template = json.loads(run(
            CHECK, "--typology", "clinic", "--template").stdout)
        template["answers"] = {key: "pass" for key in template["answers"]}
        path = self.write_answers(template)
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 fail", result.stdout)
        self.assertIn("Pattern-level results", result.stdout)

    def test_one_fail_exits_1_and_names_signal(self):
        path = self.write_answers({
            "typology": "hospital", "scale": "large",
            "answers": {"hospital-clean-dirty-crossing": "fail"},
        })
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAIL `hospital-clean-dirty-crossing`", result.stdout)
        self.assertIn("Fail signal:", result.stdout)

    def test_missing_answer_is_unknown_not_pass(self):
        path = self.write_answers({"typology": "office", "answers": {}})
        result = run(CHECK, "--answers", path, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["counts"]["pass"], 0)
        self.assertGreater(report["counts"]["unknown"], 0)

    def test_missing_must_have_space_warns(self):
        path = self.write_answers({
            "typology": "museum", "spaces": ["galleries"],
            "answers": {},
        })
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WARN missing or unnamed", result.stdout)
        self.assertIn("collection storage", result.stdout)

    def test_pattern_answer_can_fail_the_run(self):
        template = json.loads(run(
            CHECK, "--typology", "clinic", "--template").stdout)
        template["answers"] = {key: "pass" for key in template["answers"]}
        template["pattern_answers"] = {"clean-dirty": "warn"}
        path = self.write_answers(template)
        result = run(CHECK, "--answers", path, "--format", "json")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        pattern = [p for p in report["pattern_results"]
                   if p["id"] == "clean-dirty"][0]
        self.assertEqual(pattern["status"], "warn")

    def test_unknown_check_id_is_input_error(self):
        path = self.write_answers({
            "typology": "office",
            "answers": {"office-no-such-check": "pass"},
        })
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("unknown check id", result.stderr)

    def test_bad_status_is_input_error(self):
        path = self.write_answers({
            "typology": "office",
            "answers": {"office-dead-end-floor": "maybe"},
        })
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 2)

    def test_appendix_check_template_works(self):
        result = run(CHECK, "--typology", "police-station", "--template")
        self.assertEqual(result.returncode, 0, result.stderr)
        template = json.loads(result.stdout)
        self.assertEqual(template["typology"], "police-station")
        self.assertTrue(template["answers"])

    def test_unknown_typology_exits_2_with_candidates(self):
        path = self.write_answers({"typology": "hospita", "answers": {}})
        result = run(CHECK, "--answers", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("candidate: hospital", result.stderr)


if __name__ == "__main__":
    unittest.main()
