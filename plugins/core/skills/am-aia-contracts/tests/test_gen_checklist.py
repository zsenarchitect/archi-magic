"""Tests for scripts/gen_checklist.py.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
SCRIPT = SKILL_DIR / "scripts" / "gen_checklist.py"


def load_module():
    spec = importlib.util.spec_from_file_location("gen_checklist", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


gen = load_module()
DATA = gen.load_data()


def checklist(**params):
    return gen.build_checklist(params, DATA)


def recommended(**params):
    forms, _reasons, _warnings = gen.recommend(gen.validate(params))
    return forms


class ScenarioTest(unittest.TestCase):
    def test_each_scenario_has_disclaimer_and_all_sections(self):
        for scenario in ("which-form", "pre-sign-review",
                         "construction-admin"):
            text = checklist(scenario=scenario)
            self.assertIn("Not legal advice", text)
            self.assertIn("does not copy AIA contract text", text)
            self.assertIn("## Recommended forms", text)
            self.assertIn("## Red flags to check before you sign", text)
            self.assertIn("## Construction administration duties", text)
            self.assertIn("check the current aia list", text.lower())

    def test_red_flags_and_ca_tasks_are_complete(self):
        text = checklist(scenario="pre-sign-review")
        for flag in DATA["red_flags"]:
            self.assertIn(flag["id"], text)
            self.assertIn(flag["title"], text)
        for task in DATA["ca_tasks"]:
            self.assertIn(task["duty"], text)

    def test_defaults_work_with_empty_input(self):
        text = checklist()
        self.assertIn("B101", text)
        self.assertIn("Pricing is undecided", text)


class WhichFormTest(unittest.TestCase):
    def test_design_bid_build_by_pricing(self):
        base = {"delivery": "design-bid-build", "scale": "standard"}
        self.assertIn("A101", recommended(pricing="stipulated-sum", **base))
        self.assertIn("A102", recommended(pricing="cost-plus-gmp", **base))
        self.assertIn("A103", recommended(pricing="cost-plus-no-gmp",
                                          **base))
        for pricing in ("stipulated-sum", "cost-plus-gmp",
                        "cost-plus-no-gmp"):
            forms = recommended(pricing=pricing, **base)
            self.assertIn("B101", forms)
            self.assertIn("A201", forms)
            self.assertIn("C401", forms)

    def test_complex_scale_uses_b103(self):
        forms = recommended(delivery="design-bid-build", scale="complex",
                            pricing="cost-plus-gmp")
        self.assertIn("B103", forms)
        self.assertNotIn("B101", forms)

    def test_small_and_limited_scope_pairs(self):
        self.assertEqual(
            recommended(delivery="design-bid-build", scale="small",
                        pricing="stipulated-sum")[:2],
            ["B105", "A105"])
        forms = recommended(delivery="design-bid-build",
                            scale="limited-scope",
                            pricing="stipulated-sum")
        self.assertIn("B104", forms)
        self.assertIn("A104", forms)
        self.assertNotIn("A201", forms)

    def test_small_with_cost_plus_warns(self):
        text = checklist(delivery="design-bid-build", scale="small",
                         pricing="cost-plus-gmp")
        self.assertIn("A105 is a", text)
        self.assertIn("stipulated sum form", text)

    def test_cm_adviser_family(self):
        forms = recommended(delivery="cm-adviser")
        for form_id in ("C132", "B132", "A132", "A232"):
            self.assertIn(form_id, forms)
        self.assertNotIn("A201", forms)
        self.assertIn("Do not use A201", checklist(delivery="cm-adviser"))

    def test_cm_constructor_gmp_branch(self):
        self.assertIn("A133", recommended(delivery="cm-constructor",
                                          pricing="cost-plus-gmp"))
        forms = recommended(delivery="cm-constructor",
                            pricing="cost-plus-no-gmp")
        self.assertIn("A134", forms)
        self.assertNotIn("A133", forms)
        self.assertIn("B133", forms)
        self.assertIn("A201", forms)

    def test_design_build_family_and_edition_warning(self):
        forms = recommended(delivery="design-build")
        for form_id in ("A141", "B141", "C141", "C441"):
            self.assertIn(form_id, forms)
        self.assertNotIn("B101", forms)
        self.assertNotIn("A201", forms)
        text = checklist(delivery="design-build")
        self.assertIn("works for the design-builder", text)
        self.assertIn("does not fix a year", text)

    def test_specialist_scope_adds_b102(self):
        forms = recommended(scope="specialist",
                            pricing="stipulated-sum")
        self.assertIn("B102", forms)

    def test_residential_standard_warns_not_small(self):
        text = checklist(building_type="residential", scale="standard",
                         pricing="stipulated-sum")
        self.assertIn("Residential does not mean small", text)

    def test_bim_exhibit_by_sharing_scope(self):
        self.assertIn("E201", recommended(
            bim="project-wide-enumerated", pricing="stipulated-sum"))
        self.assertIn("E202", recommended(
            bim="project-wide-not-enumerated",
            pricing="stipulated-sum"))
        self.assertIn("E401", recommended(
            bim="design-team", pricing="stipulated-sum"))
        self.assertIn("E402", recommended(
            bim="construction-team", pricing="stipulated-sum"))
        self.assertIn("E242", recommended(
            delivery="design-build",
            bim="project-wide-not-enumerated"))
        text = checklist(delivery="design-build",
                         bim="project-wide-enumerated")
        self.assertIn("E242", text)
        self.assertIn("enumerates no model", text)

    def test_sustainable_exhibit_by_delivery(self):
        self.assertIn("E204", recommended(
            sustainable="yes", pricing="stipulated-sum"))
        self.assertIn("E235", recommended(
            delivery="cm-adviser", sustainable="yes"))
        self.assertIn("E234", recommended(
            delivery="cm-constructor", pricing="cost-plus-gmp",
            sustainable="yes"))
        self.assertNotIn("E204", recommended(
            pricing="stipulated-sum"))

    def test_no_duplicate_forms(self):
        for delivery in gen.ENUMS["delivery"]:
            for scale in gen.ENUMS["scale"]:
                forms = recommended(delivery=delivery, scale=scale,
                                    scope="specialist")
                self.assertEqual(len(forms), len(set(forms)))


class ValidationTest(unittest.TestCase):
    def test_unknown_value_lists_legal_values(self):
        with self.assertRaises(ValueError) as ctx:
            gen.validate({"delivery": "ipd"})
        self.assertIn("design-bid-build", str(ctx.exception))

    def test_unknown_field_is_an_error(self):
        with self.assertRaises(ValueError):
            gen.validate({"project_name": "Project A"})


class CliTest(unittest.TestCase):
    def run_cli(self, args, stdin=""):
        return subprocess.run(
            [sys.executable, str(SCRIPT)] + args, input=stdin,
            capture_output=True, text=True, timeout=60)

    def test_cli_stdin(self):
        result = self.run_cli(
            [], stdin=json.dumps({"scenario": "construction-admin",
                                  "delivery": "cm-constructor",
                                  "pricing": "cost-plus-gmp"}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("A133", result.stdout)
        self.assertIn("G702", result.stdout)

    def test_cli_file_and_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.json"
            out = Path(tmp) / "out.md"
            with open(src, "w", encoding="utf-8") as handle:
                json.dump({"delivery": "design-build"}, handle)
            result = self.run_cli([str(src), "--out", str(out)])
            self.assertEqual(result.returncode, 0, result.stderr)
            with open(out, encoding="utf-8") as handle:
                self.assertIn("B141", handle.read())

    def test_cli_bad_enum_exits_2(self):
        result = self.run_cli([], stdin='{"scale": "huge"}')
        self.assertEqual(result.returncode, 2)
        self.assertIn("small", result.stderr)


if __name__ == "__main__":
    unittest.main()
