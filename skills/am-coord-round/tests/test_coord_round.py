"""Tests for am-coord-round scripts/coord_round.py.

The fixture replays a generic two-storey house case end to end: three
client changes, four disciplines, counters that rise in the middle and
end at 0/0, four plan-review rejects fixed, then the report. The other
tests pin the illegal states the script must refuse.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import sys
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import coord_round as cr  # noqa: E402

FIXTURE = SKILL_DIR / "tests" / "fixtures" / "two-storey-house.json"


def replay_fixture():
    with open(FIXTURE, encoding="utf-8") as handle:
        data = json.load(handle)
    state = cr.init_state(data["change_order"], data["initial_counters"])
    for step in data["steps"]:
        if "round" in step:
            r = step["round"]
            cr.add_round(state, r["discipline"], r["why"], r["fix"],
                         r["counters"], r.get("log", ()))
        elif "zone" in step:
            cr.add_zone(state, step["zone"]["owner"],
                        step["zone"]["description"])
        elif "review" in step:
            r = step["review"]
            cr.add_review(state, r["discipline"], r["comment"],
                          reject=r.get("reject", False))
        elif "fix_review" in step:
            cr.fix_review(state, step["fix_review"]["id"],
                          step["fix_review"]["note"])
        else:
            raise AssertionError("unknown fixture step %r" % step)
    return state


def small_state():
    return cr.init_state(
        {"id": "CO-1", "title": "Small case",
         "changes": [{"id": "C1", "text": "Move one door."}],
         "disciplines": ["structural", "plumbing"]},
        {"clashes": 1, "code_issues": 2, "cost": 0})


class FixtureFlowTest(unittest.TestCase):
    def test_full_flow_reaches_zero_zero(self):
        state = replay_fixture()
        self.assertEqual(state["counters"],
                         {"clashes": 0, "code_issues": 0, "cost": 9560})
        self.assertEqual(cr.gate_problems(state), [])
        report = cr.accept(state)
        self.assertEqual(state["status"], "accepted")
        for text in ("REV 1", "CLASHES 0 / CODE ISSUES 0", "$9,560",
                     "Client changes (3)", "Rounds (5)",
                     "NEW (2)", "DEMOLISHED (1)", "UNCHANGED (1)",
                     "HOLDS", "MOVES", "PROPOSES", "AGREES",
                     "Reserved zones (1)", "Plan review (4 items, all fixed)"):
            self.assertIn(text, report, text)

    def test_counters_may_rise_mid_run(self):
        state = replay_fixture()
        seen = [r["counters_after"]["clashes"] for r in state["rounds"]]
        self.assertEqual(seen, [3, 16, 8, 0, 0])

    def test_report_refused_before_the_fix_round(self):
        with open(FIXTURE, encoding="utf-8") as handle:
            data = json.load(handle)
        state = cr.init_state(data["change_order"], data["initial_counters"])
        for step in data["steps"][:5]:  # through the first plumbing round
            if "round" in step:
                r = step["round"]
                cr.add_round(state, r["discipline"], r["why"], r["fix"],
                             r["counters"], r.get("log", ()))
            elif "zone" in step:
                cr.add_zone(state, step["zone"]["owner"],
                            step["zone"]["description"])
        with self.assertRaises(cr.Refused):
            cr.build_report(state)


class GateTest(unittest.TestCase):
    def test_clashes_and_code_issues_gate_separately(self):
        state = small_state()
        cr.add_round(state, "structural", "why", "fix",
                     {"clashes": 0, "code_issues": 2, "cost": 10})
        cr.add_round(state, "plumbing", "why", "fix",
                     {"clashes": 0, "code_issues": 2, "cost": 10})
        problems = cr.gate_problems(state)
        self.assertEqual(len(problems), 1)
        self.assertIn("CODE ISSUES is 2", problems[0])

    def test_open_review_item_shuts_the_gate(self):
        state = small_state()
        for discipline in ("structural", "plumbing"):
            cr.add_round(state, discipline, "why", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0})
        cr.add_review(state, "plumbing", "needs a dimension", reject=True)
        with self.assertRaises(cr.Refused):
            cr.build_report(state)
        cr.fix_review(state, "PR-01", "dimension added")
        self.assertIn("CLASHES 0 / CODE ISSUES 0", cr.build_report(state))

    def test_missing_discipline_shuts_the_gate(self):
        state = small_state()
        cr.add_round(state, "structural", "why", "fix",
                     {"clashes": 0, "code_issues": 0, "cost": 0})
        problems = cr.gate_problems(state)
        self.assertTrue(any("plumbing" in p for p in problems))


class IllegalStateTest(unittest.TestCase):
    def test_bad_change_orders(self):
        base = {"id": "CO-1", "title": "t",
                "changes": [{"id": "C1", "text": "x"}],
                "disciplines": ["structural"]}
        zero = {"clashes": 0, "code_issues": 0, "cost": 0}
        for broken in (
                dict(base, changes=[]),
                dict(base, disciplines=[]),
                dict(base, disciplines=["a", "a"]),
                dict(base, changes=[{"id": "C1", "text": "x"},
                                    {"id": "C1", "text": "y"}]),
                dict(base, elements=[{"id": "E1", "status": "MAYBE"}]),
                dict(base, title="")):
            with self.assertRaises(cr.BadInput, msg=str(broken)):
                cr.init_state(broken, zero)

    def test_negative_counters_refused(self):
        with self.assertRaises(cr.BadInput):
            cr.init_state(
                {"id": "CO-1", "title": "t",
                 "changes": [{"id": "C1", "text": "x"}],
                 "disciplines": ["structural"]},
                {"clashes": -1, "code_issues": 0, "cost": 0})
        state = small_state()
        with self.assertRaises(cr.BadInput):
            cr.add_round(state, "structural", "why", "fix",
                         {"clashes": 0, "code_issues": -2, "cost": 0})

    def test_unknown_discipline_and_verb_refused(self):
        state = small_state()
        with self.assertRaises(cr.BadInput):
            cr.add_round(state, "landscape", "why", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0})
        with self.assertRaises(cr.BadInput):
            cr.add_round(state, "structural", "why", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0},
                         ["WANTS a bigger hole"])
        self.assertEqual(state["rounds"], [])  # nothing half-recorded

    def test_empty_why_or_fix_refused(self):
        state = small_state()
        with self.assertRaises(cr.BadInput):
            cr.add_round(state, "structural", "", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0})
        with self.assertRaises(cr.BadInput):
            cr.add_round(state, "structural", "why", " ",
                         {"clashes": 0, "code_issues": 0, "cost": 0})

    def test_duplicate_zone_refused(self):
        state = small_state()
        cr.add_zone(state, "plumbing", "chase at grid B")
        with self.assertRaises(cr.BadInput):
            cr.add_zone(state, "plumbing", "chase at grid B")

    def test_fix_review_twice_and_unknown_id(self):
        state = small_state()
        cr.add_review(state, "plumbing", "comment", reject=True)
        cr.fix_review(state, "PR-01", "done")
        with self.assertRaises(cr.Refused):
            cr.fix_review(state, "PR-01", "again")
        with self.assertRaises(cr.BadInput):
            cr.fix_review(state, "PR-99", "no such item")

    def test_no_rounds_after_acceptance(self):
        state = small_state()
        for discipline in ("structural", "plumbing"):
            cr.add_round(state, discipline, "why", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0})
        cr.accept(state)
        with self.assertRaises(cr.Refused):
            cr.add_round(state, "structural", "why", "fix",
                         {"clashes": 0, "code_issues": 0, "cost": 0})
        with self.assertRaises(cr.Refused):
            cr.add_zone(state, "plumbing", "late zone")


class CliTest(unittest.TestCase):
    def test_cli_exit_codes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            co = Path(tmp) / "co.json"
            state_path = Path(tmp) / "state.json"
            co.write_text(json.dumps(
                {"id": "CO-1", "title": "t",
                 "changes": [{"id": "C1", "text": "x"}],
                 "disciplines": ["structural"]}), encoding="utf-8")
            self.assertEqual(cr.main(
                ["init", "--change-order", str(co), "--out", str(state_path),
                 "--clashes", "1"]), 0)
            # Refuses to overwrite the state file.
            self.assertEqual(cr.main(
                ["init", "--change-order", str(co),
                 "--out", str(state_path)]), 3)
            # Report refused while CLASHES is 1.
            self.assertEqual(cr.main(
                ["report", "--state", str(state_path)]), 3)
            self.assertEqual(cr.main(
                ["round", "--state", str(state_path),
                 "--discipline", "structural", "--why", "w", "--fix", "f",
                 "--clashes", "0", "--code-issues", "0", "--cost", "5"]), 0)
            self.assertEqual(cr.main(
                ["report", "--state", str(state_path)]), 0)
            # Bad discipline is bad input.
            self.assertEqual(cr.main(
                ["round", "--state", str(state_path),
                 "--discipline", "landscape", "--why", "w", "--fix", "f",
                 "--clashes", "0", "--code-issues", "0", "--cost", "5"]), 3)


if __name__ == "__main__":
    unittest.main()
