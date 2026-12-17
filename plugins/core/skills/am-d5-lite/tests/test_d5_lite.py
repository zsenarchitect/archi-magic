"""Tests for am-d5-lite with a fake D5 Lite connector.

No D5 Lite exists on the test computer. The fake connector is a small
Python program that answers help, version and operation calls with
canned data and keeps a scene state file, so probe, plan, run,
read-back comparison and the loud-fail paths all run offline.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import d5_lite as d5  # noqa: E402

FAKE_CLI = '''
import json
import os
import sys

HELP = """D5LiteWorkflowCli - D5 Lite workflow connector (fake, for tests)

Usage: D5LiteWorkflowCli <operation> --json <args>

Operations:
  scene.read        Read the current scene
  material.set      Set material values
  light.set         Set light values
  camera.set        Set the camera
  environment.set   Set the environment
  effect.set        Set post effects
  render.batch      Render a batch of views
  import.model      Import a model file (SketchUp only)
"""

DRIFT_HELP = """Usage: D5LiteWorkflowCli <operation>

Operations:
  scene.read        Read the current scene
  teleport.now      Move somewhere else
"""

STATE_PATH = os.environ["FAKE_D5_STATE"]


def load_state():
    with open(STATE_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def save_state(state):
    with open(STATE_PATH, "w", encoding="utf-8") as handle:
        json.dump(state, handle)


def main(argv):
    mode = os.environ.get("FAKE_D5_HELP", "text")
    if argv[:1] in (["--help"], ["help"], ["-h"]):
        if mode == "json":
            print(json.dumps({"operations": [
                {"name": "scene.read"}, {"name": "material.set"},
                {"name": "light.set"}, {"name": "camera.set"},
                {"name": "environment.set"}, {"name": "effect.set"},
                {"name": "render.batch"}, {"name": "import.model"},
                {"name": "mystery.op"}]}))
        elif mode == "drift":
            print(DRIFT_HELP)
        elif mode == "empty":
            print("No operations here.")
        else:
            print(HELP)
        return 0
    if argv[:1] in (["--version"], ["version"], ["-v"]):
        print("D5LiteWorkflowCli 1.2.0")
        return 0
    operation = argv[0]
    if os.environ.get("FAKE_D5_FAIL_OP") == operation:
        print("fake failure", file=sys.stderr)
        return 9
    args = {}
    if "--json" in argv:
        args = json.loads(argv[argv.index("--json") + 1])
    state = load_state()
    if operation == "scene.read":
        print(json.dumps(state))
    elif operation in ("material.set", "light.set", "camera.set",
                       "environment.set", "effect.set"):
        group = operation.split(".")[0]
        state.setdefault(group, {}).update(args)
        save_state(state)
        print(json.dumps({"ok": True}))
    elif operation == "render.batch":
        for path in args.get("outputs", []):
            folder = os.path.dirname(path)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(b"FAKEPNG" * 64)
        print(json.dumps({"rendered": args.get("outputs", [])}))
    elif operation == "import.model":
        state.setdefault("imported", []).append(args.get("path"))
        save_state(state)
        print(json.dumps({"ok": True}))
    else:
        print("unknown operation", file=sys.stderr)
        return 9
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
'''

OPERATIONS = ["scene.read", "material.set", "light.set", "camera.set",
              "environment.set", "effect.set", "render.batch",
              "import.model"]


def base_plan(out_dir, host="rhino"):
    beauty = str(Path(out_dir) / "view1.png")
    depth = str(Path(out_dir) / "view1_depth.png")
    return {
        "name": "Evening view",
        "host": host,
        "steps": [
            {"operation": "scene.read"},
            {"operation": "material.set",
             "args": {"wall_roughness": 0.4}},
            {"operation": "environment.set", "args": {"sun_hour": 17.5}},
            {"operation": "render.batch",
             "args": {"outputs": [beauty, depth]}},
            {"operation": "scene.read",
             "expect": {"material.wall_roughness": 0.4,
                        "environment.sun_hour": 17.5}},
        ],
        "expected_files": [
            {"path": beauty, "channel": "beauty", "min_bytes": 100},
            {"path": depth, "channel": "depth", "min_bytes": 100},
        ],
    }


class FakeCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.cli = str(root / "fake_d5_cli.py")
        with open(self.cli, "w", encoding="utf-8") as handle:
            handle.write(FAKE_CLI)
        self.state = str(root / "state.json")
        with open(self.state, "w", encoding="utf-8") as handle:
            json.dump({"material": {"wall_roughness": 0.9},
                       "environment": {"sun_hour": 12.0}}, handle)
        self.out_dir = str(root / "renders")
        self._env = dict(os.environ)
        os.environ["FAKE_D5_STATE"] = self.state
        for var in ("FAKE_D5_HELP", "FAKE_D5_FAIL_OP", d5.ENV_CLI):
            os.environ.pop(var, None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        os.environ.clear()
        os.environ.update(self._env)

    def write_plan(self, plan):
        path = str(Path(self.tmp.name) / "plan.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(plan, handle)
        return path


class ProbeTest(FakeCliTest):
    def test_probe_text_help(self):
        result = d5.probe_or_stop(self.cli)
        self.assertEqual(result["operations"], OPERATIONS)
        self.assertEqual(result["version"], "1.2.0")
        self.assertEqual(result["missing_core_groups"], [])
        self.assertEqual(result["unknown_operations"], [])
        self.assertEqual(result["groups"]["import"], ["import.model"])

    def test_probe_json_help_lists_unknown(self):
        os.environ["FAKE_D5_HELP"] = "json"
        result = d5.probe_or_stop(self.cli)
        self.assertEqual(result["unknown_operations"], ["mystery.op"])

    def test_probe_drift_is_loud(self):
        os.environ["FAKE_D5_HELP"] = "drift"
        with self.assertRaises(d5.D5Error) as caught:
            d5.probe_or_stop(self.cli)
        self.assertEqual(caught.exception.code, 5)
        self.assertIn("does not match", str(caught.exception))

    def test_probe_empty_help_is_loud(self):
        os.environ["FAKE_D5_HELP"] = "empty"
        with self.assertRaises(d5.D5Error) as caught:
            d5.probe(self.cli)
        self.assertEqual(caught.exception.code, 5)
        self.assertIn("names no operations", str(caught.exception))

    def test_parse_help_ignores_prose(self):
        text = ("Usage: tool <operation>\n\nOptions:\n"
                "  --help    Show this help\n"
                "  scene.read    Read the scene\n")
        self.assertEqual(d5.parse_help(text), ["scene.read"])


class LocateTest(FakeCliTest):
    def test_locate_explicit_and_env(self):
        self.assertEqual(d5.locate_cli(self.cli), self.cli)
        os.environ[d5.ENV_CLI] = self.cli
        self.assertEqual(d5.locate_cli(), self.cli)

    def test_locate_missing_is_loud_with_install_steps(self):
        missing = str(Path(self.tmp.name) / "nope.exe")
        with self.assertRaises(d5.D5Error) as caught:
            d5.locate_cli(missing)
        self.assertEqual(caught.exception.code, 4)
        self.assertIn("Install D5 Lite", str(caught.exception))

    def test_locate_search_root(self):
        root = Path(self.tmp.name) / "apps"
        folder = root / "D5 Lite" / "cli"
        folder.mkdir(parents=True)
        exe = folder / d5.EXE_NAME
        exe.write_bytes(b"fake")
        # Point the other search roots at empty folders so a real
        # install on the test computer cannot answer first.
        empty = str(Path(self.tmp.name) / "empty")
        os.makedirs(empty)
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            os.environ[var] = empty
        self.assertEqual(d5.locate_cli(None, [str(root)]), str(exe))


class PlanTest(FakeCliTest):
    def test_valid_plan_normalizes(self):
        plan = d5.validate_plan(base_plan(self.out_dir), OPERATIONS)
        self.assertEqual([s["phase"] for s in plan["steps"]],
                         ["read", "write", "write", "render", "read"])

    def test_unknown_operation_is_loud(self):
        plan = base_plan(self.out_dir)
        plan["steps"][1] = {"operation": "material.frobnicate"}
        with self.assertRaises(d5.D5Error) as caught:
            d5.validate_plan(plan, OPERATIONS)
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("unknown operation", str(caught.exception))

    def test_ungrouped_operation_is_loud(self):
        plan = base_plan(self.out_dir)
        plan["steps"][1] = {"operation": "mystery.op"}
        with self.assertRaises(d5.D5Error) as caught:
            d5.validate_plan(plan, OPERATIONS + ["mystery.op"])
        self.assertIn("no known capability group",
                      str(caught.exception))

    def test_import_is_sketchup_only(self):
        plan = base_plan(self.out_dir, host="revit")
        plan["steps"].insert(1, {"operation": "import.model",
                                 "args": {"path": "chair.obj"}})
        with self.assertRaises(d5.D5Error) as caught:
            d5.validate_plan(plan, OPERATIONS)
        self.assertIn("SketchUp-only", str(caught.exception))
        plan["host"] = "sketchup"
        d5.validate_plan(plan, OPERATIONS)  # must not raise

    def test_first_and_last_step_must_read(self):
        plan = base_plan(self.out_dir)
        plan["steps"] = plan["steps"][1:]
        with self.assertRaises(d5.D5Error):
            d5.validate_plan(plan, OPERATIONS)
        plan = base_plan(self.out_dir)
        plan["steps"] = plan["steps"][:-1]
        with self.assertRaises(d5.D5Error):
            d5.validate_plan(plan, OPERATIONS)

    def test_forbidden_d5_files(self):
        for bad in ("scene.drs", "chair.d5a", "oak.d5m"):
            plan = base_plan(self.out_dir, host="sketchup")
            plan["steps"].insert(1, {"operation": "import.model",
                                     "args": {"path": bad}})
            with self.assertRaises(d5.D5Error) as caught:
                d5.validate_plan(plan, OPERATIONS)
            self.assertIn("never reads or writes",
                          str(caught.exception))

    def test_render_needs_expected_files(self):
        plan = base_plan(self.out_dir)
        plan["expected_files"] = []
        with self.assertRaises(d5.D5Error):
            d5.validate_plan(plan, OPERATIONS)

    def test_phase_mismatch_is_loud(self):
        plan = base_plan(self.out_dir)
        plan["steps"][1]["phase"] = "read"
        with self.assertRaises(d5.D5Error):
            d5.validate_plan(plan, OPERATIONS)


class RunTest(FakeCliTest):
    def run_main(self, argv):
        return d5.main(argv)

    def test_run_end_to_end(self):
        plan_path = self.write_plan(base_plan(self.out_dir))
        report_path = str(Path(self.tmp.name) / "report.json")
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path, "--approved",
                              "--report", report_path])
        self.assertEqual(code, 0)
        with open(report_path, encoding="utf-8") as handle:
            report = json.load(handle)
        self.assertTrue(all(c["ok"] for c in report["expect_checks"]))
        self.assertTrue(all(f["ok"] for f in report["files"]))
        changes = {c["path"]: c for c in report["changes"]}
        self.assertEqual(changes["material.wall_roughness"]["before"], 0.9)
        self.assertEqual(changes["material.wall_roughness"]["after"], 0.4)
        self.assertIn(".3dm", report["reminder"])

    def test_run_without_approval_refuses(self):
        plan_path = self.write_plan(base_plan(self.out_dir))
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path])
        self.assertEqual(code, 3)
        self.assertFalse(os.path.exists(self.out_dir))

    def test_run_refuses_existing_outputs(self):
        plan = base_plan(self.out_dir)
        os.makedirs(self.out_dir)
        with open(plan["expected_files"][0]["path"], "wb") as handle:
            handle.write(b"old")
        plan_path = self.write_plan(plan)
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path, "--approved"])
        self.assertEqual(code, 3)

    def test_read_back_mismatch_is_loud(self):
        plan = base_plan(self.out_dir)
        plan["steps"][-1]["expect"] = {"material.wall_roughness": 0.1}
        plan_path = self.write_plan(plan)
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path, "--approved"])
        self.assertEqual(code, 5)

    def test_step_failure_is_loud(self):
        os.environ["FAKE_D5_FAIL_OP"] = "material.set"
        plan_path = self.write_plan(base_plan(self.out_dir))
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path, "--approved"])
        self.assertEqual(code, 5)

    def test_missing_render_channel_is_loud(self):
        plan = base_plan(self.out_dir)
        plan["steps"][3]["args"]["outputs"] = \
            [plan["expected_files"][0]["path"]]
        plan_path = self.write_plan(plan)
        code = self.run_main(["run", "--cli", self.cli,
                              "--plan", plan_path, "--approved"])
        self.assertEqual(code, 5)

    def test_plan_command_runs_nothing(self):
        plan_path = self.write_plan(base_plan(self.out_dir))
        code = self.run_main(["plan", "--cli", self.cli,
                              "--plan", plan_path])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(self.out_dir))
        with open(self.state, encoding="utf-8") as handle:
            self.assertEqual(json.load(handle)["material"]
                             ["wall_roughness"], 0.9)

    def test_check_is_read_only(self):
        code = self.run_main(["check", "--cli", self.cli,
                              "--read-operation", "scene.read"])
        self.assertEqual(code, 0)
        code = self.run_main(["check", "--cli", self.cli,
                              "--read-operation", "material.set"])
        self.assertEqual(code, 2)
        code = self.run_main(["check", "--cli", self.cli,
                              "--read-operation", "nope.op"])
        self.assertEqual(code, 2)

    def test_verify_files(self):
        plan_path = self.write_plan(base_plan(self.out_dir))
        self.assertEqual(self.run_main(["verify-files",
                                        "--plan", plan_path]), 5)
        self.assertEqual(self.run_main(
            ["run", "--cli", self.cli, "--plan", plan_path,
             "--approved"]), 0)
        self.assertEqual(self.run_main(["verify-files",
                                        "--plan", plan_path]), 0)

    def test_locate_command_missing_cli(self):
        code = self.run_main(["locate", "--cli",
                              str(Path(self.tmp.name) / "nope.exe")])
        self.assertEqual(code, 4)


if __name__ == "__main__":
    unittest.main()
