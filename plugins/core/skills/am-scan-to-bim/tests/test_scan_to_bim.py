"""Tests for am-scan-to-bim (scan_to_bim.py).

Fixture point clouds and a fake Cloud2BIM checkout. The fake entry
script reads the generated config and writes a minimal IFC STEP
file to output_ifc. No real scan and no real Cloud2BIM run here.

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

import scan_to_bim as sb  # noqa: E402

FAKE_ENTRY = '''
import re
import sys
from pathlib import Path

config = Path(sys.argv[1]).read_text(encoding="utf-8")
match = re.search(r"^output_ifc: (.+)$", config, re.M)
out = Path(match.group(1).strip())
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("ISO-10303-21;\\nHEADER;\\nENDSEC;\\nDATA;\\n"
               "ENDSEC;\\nEND-ISO-10303-21;\\n", encoding="utf-8")
print("fake cloud2entities done")
'''

SHIPPED_CONFIG = "\n".join("%s: x" % k for k in sb.CONFIG_KEYS) + "\n"


def write_xyz(path, points):
    lines = ["%s %s %s" % p for p in points]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def room_points():
    points = []
    for i in range(41):
        x = i * 0.1
        for j in range(31):
            points.append((round(x, 2), round(j * 0.1, 2), 0.0))
    return points


class ScanToBimTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cloud = self.root / "Cloud2BIM"
        self.cloud.mkdir()
        (self.cloud / "cloud2entities.py").write_text(
            FAKE_ENTRY, encoding="utf-8")
        (self.cloud / "generate_ifc.py").write_text(
            "# fake\n", encoding="utf-8")
        (self.cloud / "config.yaml").write_text(
            SHIPPED_CONFIG, encoding="utf-8")
        (self.cloud / "requirements.txt").write_text(
            "# fake\n", encoding="utf-8")
        self.scan = self.root / "level2.xyz"
        write_xyz(self.scan, room_points())
        self.output = self.root / "out" / "level2.ifc"
        self.plan = {
            "name": "Level 2 scan",
            "inputs": [str(self.scan)],
            "units": "m",
            "output_ifc": str(self.output),
            "project_name": "Project A",
            "building_name": "Building A",
        }
        self.plan_path = self.root / "plan.json"
        self.plan_path.write_text(json.dumps(self.plan),
                                  encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_probe_finds_checkout(self):
        root, code = sb.probe(str(self.cloud))
        self.assertEqual(code, 0)
        self.assertEqual(root, self.cloud)

    def test_probe_missing_checkout_is_loud(self):
        empty = self.root / "empty"
        empty.mkdir()
        old = os.environ.pop("CLOUD2BIM_HOME", None)
        try:
            root, code = sb.probe(str(empty / "nope"))
        finally:
            if old is not None:
                os.environ["CLOUD2BIM_HOME"] = old
        # cwd/home fallbacks may exist on a dev machine; only the
        # explicit-miss contract is asserted when nothing is found.
        if root is None:
            self.assertEqual(code, 4)

    def test_probe_rejects_wrong_shape(self):
        (self.cloud / "config.yaml").write_text("other: 1\n",
                                               encoding="utf-8")
        root, code = sb.probe(str(self.cloud))
        self.assertIsNone(root)
        self.assertEqual(code, 5)

    def test_inspect_xyz_counts_and_box(self):
        report = sb.inspect_xyz(self.scan)
        self.assertEqual(report["points"], 41 * 31)
        self.assertEqual(report["bbox_size_m"], [4.0, 3.0, 0.0])
        self.assertGreater(report["points_per_m2_footprint"], 50)

    def test_inspect_xyz_flags_millimetres(self):
        mm = self.root / "mm.xyz"
        write_xyz(mm, [(0, 0, 0), (4000, 3000, 2700)])
        report = sb.inspect_xyz(mm)
        self.assertTrue(any("millimetres" in w
                            for w in report["warnings"]))

    def test_inspect_e57_header(self):
        good = self.root / "scan.e57"
        good.write_bytes(b"ASTM-E57" + b"\x00" * 64)
        self.assertTrue(sb.inspect_e57(good)["header_ok"])
        bad = self.root / "bad.e57"
        bad.write_bytes(b"not an e57 file at all")
        self.assertFalse(sb.inspect_e57(bad)["header_ok"])

    def test_inspect_refuses_mesh_and_mixed(self):
        mesh = self.root / "part.stl"
        mesh.write_text("solid x\n", encoding="utf-8")
        self.assertEqual(sb.inspect([str(mesh)]), 3)
        e57 = self.root / "scan.e57"
        e57.write_bytes(b"ASTM-E57" + b"\x00" * 8)
        self.assertEqual(
            sb.inspect([str(self.scan), str(e57)]), 3)

    def test_plan_valid_and_config_shape(self):
        self.assertEqual(sb.validate_plan(self.plan), [])
        text = sb.config_yaml(self.plan)
        self.assertIn("e57_input: false", text)
        self.assertIn("xyz_files:", text)
        self.assertIn(str(self.scan.resolve()), text)
        self.assertIn("output_ifc: %s" % self.output.resolve(),
                      text)
        self.assertIn("pc_resolution: 0.002", text)
        self.assertIn("ifc_project_name: Project A", text)

    def test_plan_refusals(self):
        bad = dict(self.plan, units="mm")
        self.assertTrue(sb.validate_plan(bad))
        bad = dict(self.plan, output_ifc=str(self.root / "x.txt"))
        self.assertTrue(sb.validate_plan(bad))
        self.output.parent.mkdir(parents=True)
        self.output.write_text("old", encoding="utf-8")
        self.assertTrue(sb.validate_plan(self.plan))
        self.output.unlink()
        bad = dict(self.plan, tuning={"pc_resolution": 5})
        self.assertTrue(sb.validate_plan(bad))
        bad = dict(self.plan, tuning={"nope": 1})
        self.assertTrue(sb.validate_plan(bad))
        bad = dict(self.plan, inputs=[str(self.root / "gone.xyz")])
        self.assertTrue(sb.validate_plan(bad))

    def test_run_needs_approval(self):
        code = sb.main(["run", "--plan", str(self.plan_path),
                        "--cloud2bim", str(self.cloud)])
        self.assertEqual(code, 3)
        self.assertFalse(self.output.exists())

    def test_run_end_to_end_with_fake(self):
        report = self.root / "report.json"
        code = sb.main(["run", "--plan", str(self.plan_path),
                        "--approved",
                        "--cloud2bim", str(self.cloud),
                        "--python", sys.executable,
                        "--report", str(report)])
        self.assertEqual(code, 0)
        self.assertTrue(self.output.is_file())
        self.assertIn(b"ISO-10303-21",
                      self.output.read_bytes()[:64])
        data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(data["returncode"], 0)
        self.assertIn("am-ifc-check", data["next"])
        config = self.output.with_suffix(".cloud2bim.yaml")
        self.assertTrue(config.is_file())

    def test_run_refuses_second_run_overwrite(self):
        args = ["run", "--plan", str(self.plan_path), "--approved",
                "--cloud2bim", str(self.cloud),
                "--python", sys.executable]
        self.assertEqual(sb.main(args), 0)
        self.assertEqual(sb.main(args), 2)


if __name__ == "__main__":
    unittest.main()
