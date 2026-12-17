"""Tests for am-blender-model's pure-Python layer.

No Blender program is needed: spec validation, plan expansion (wall
openings, roofs), generated bpy script text, Blender lookup, refuse-
overwrite, and read-back parsing of fake .obj/.gltf/.glb exports.

NOT covered here: a real Blender run. The generated bpy script has
not been executed against a live Blender in CI (no Blender there).
That gap is stated in SKILL.md.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import blender_model as bm  # noqa: E402


def sample_spec():
    return {
        "name": "Massing A",
        "materials": {
            "concrete": {"base_color": [0.7, 0.7, 0.7], "roughness": 0.9},
            "glass": {"base_color": [0.6, 0.8, 0.9], "roughness": 0.1,
                      "alpha": 0.3},
        },
        "objects": [
            {"name": "Slab", "kind": "slab", "location": [6, 4, 0.15],
             "size": [12, 8, 0.3], "material": "concrete"},
            {"name": "Wall South", "kind": "wall", "from": [0, 0, 0.3],
             "to": [12, 0, 0.3], "height": 3.2, "thickness": 0.2,
             "material": "concrete",
             "openings": [
                 {"offset": 2, "width": 1, "height": 2.1},
                 {"offset": 6, "width": 2, "height": 1.5, "sill": 0.9},
             ]},
            {"name": "Roof", "kind": "roof", "location": [6, 4, 3.5],
             "size": [12.4, 8.4], "height": 2.0, "roof_type": "gable"},
            {"name": "Column", "kind": "column", "location": [6, 4, 1.9],
             "radius": 0.25, "height": 3.2, "material": "concrete"},
        ],
    }


def plan_of(spec):
    return bm.plan_spec(bm.validate_spec(spec))


class ValidateSpecTest(unittest.TestCase):
    def test_sample_spec_is_cleaned_with_defaults(self):
        spec = bm.validate_spec(sample_spec())
        self.assertEqual(spec["materials"]["glass"]["base_color"],
                         [0.6, 0.8, 0.9, 0.3])
        self.assertEqual(spec["materials"]["concrete"]["metallic"], 0.0)
        wall = spec["objects"][1]
        self.assertEqual(wall["openings"][0]["sill"], 0.0)

    def test_unknown_keys_are_refused_by_name(self):
        spec = sample_spec()
        spec["objects"][0]["colour"] = "red"
        with self.assertRaisesRegex(bm.SpecError, r"objects\[0\]\.colour"):
            bm.validate_spec(spec)
        spec = sample_spec()
        spec["units"] = "mm"
        with self.assertRaisesRegex(bm.SpecError, r"spec\.units"):
            bm.validate_spec(spec)

    def test_bad_numbers_and_kinds_are_refused(self):
        for mutate in (
                lambda s: s["objects"][0].update(size=[12, 8, 0]),
                lambda s: s["objects"][0].update(kind="stairs"),
                lambda s: s["objects"][0].update(material="marble"),
                lambda s: s["materials"]["glass"].update(roughness=2),
                lambda s: s["objects"].append(dict(s["objects"][0])),
        ):
            spec = sample_spec()
            mutate(spec)
            with self.assertRaises(bm.SpecError):
                bm.validate_spec(spec)

    def test_wall_opening_rules(self):
        cases = [
            {"offset": 11.5, "width": 1, "height": 2},       # past the end
            {"offset": 1, "width": 1, "height": 3.0, "sill": 0.5},  # too tall
        ]
        for opening in cases:
            spec = sample_spec()
            spec["objects"][1]["openings"] = [opening]
            with self.assertRaises(bm.SpecError):
                bm.validate_spec(spec)
        spec = sample_spec()
        spec["objects"][1]["openings"] = [
            {"offset": 1, "width": 2, "height": 2},
            {"offset": 2, "width": 2, "height": 2},  # overlaps the first
        ]
        with self.assertRaisesRegex(bm.SpecError, "overlap"):
            bm.validate_spec(spec)

    def test_hip_roof_needs_the_long_side_on_the_ridge(self):
        spec = sample_spec()
        spec["objects"][2].update(roof_type="hip", size=[8, 12],
                                  ridge_axis="x")
        with self.assertRaisesRegex(bm.SpecError, "hip"):
            bm.validate_spec(spec)
        spec["objects"][2]["ridge_axis"] = "y"
        bm.validate_spec(spec)  # no error


class PlanTest(unittest.TestCase):
    def test_wall_with_two_openings_becomes_segments(self):
        plan = plan_of(sample_spec())
        wall_parts = [p for p in plan["primitives"]
                      if p["name"].startswith("Wall South")]
        # solid, lintel over door, solid, sill + lintel at window, solid
        self.assertEqual(len(wall_parts), 6)
        self.assertEqual(wall_parts[0]["name"], "Wall South part 1")
        widths = [round(p["size"][0], 3) for p in wall_parts]
        self.assertEqual(widths, [2.0, 1.0, 3.0, 2.0, 2.0, 4.0])
        heights = [round(p["size"][2], 3) for p in wall_parts]
        self.assertEqual(heights, [3.2, 1.1, 3.2, 0.9, 0.8, 3.2])
        self.assertEqual(plan["object_count"], 1 + 6 + 1 + 1)

    def test_plain_wall_stays_one_object_with_its_name(self):
        spec = {"objects": [{"name": "Wall", "kind": "wall",
                             "from": [0, 0, 0], "to": [0, 5, 0],
                             "height": 3, "thickness": 0.2}]}
        plan = plan_of(spec)
        self.assertEqual([p["name"] for p in plan["primitives"]], ["Wall"])
        self.assertAlmostEqual(plan["primitives"][0]["rotation_z"],
                               math.pi / 2)

    def test_roof_shapes(self):
        def roof(roof_type, size=(10, 6)):
            spec = {"objects": [{"name": "Roof", "kind": "roof",
                                 "location": [0, 0, 3], "size": list(size),
                                 "height": 2, "roof_type": roof_type}]}
            return plan_of(spec)["primitives"][0]

        gable = roof("gable")
        self.assertEqual(gable["shape"], "mesh")
        self.assertEqual(len(gable["vertices"]), 6)
        self.assertEqual(len(gable["faces"]), 5)
        self.assertEqual(max(v[2] for v in gable["vertices"]), 5)
        hip = roof("hip")
        self.assertEqual(len(hip["vertices"]), 6)
        ridge = [v for v in hip["vertices"] if v[2] == 5]
        self.assertEqual(sorted(v[0] for v in ridge), [-2.0, 2.0])
        pyramid = roof("hip", size=(6, 6))
        self.assertEqual(len(pyramid["vertices"]), 5)
        flat = roof("flat")
        self.assertEqual(flat["shape"], "box")
        self.assertEqual(flat["center"], [0, 0, 4.0])

    def test_bounds_cover_every_primitive(self):
        plan = plan_of(sample_spec())
        # Roof footprint is the widest part: 12.4 x 8.4, top at 5.5.
        self.assertAlmostEqual(plan["bounds"]["size"][0], 12.4)
        self.assertAlmostEqual(plan["bounds"]["size"][1], 8.4)
        self.assertAlmostEqual(plan["bounds"]["max"][2], 5.5)
        self.assertAlmostEqual(plan["bounds"]["min"][2], 0.0)


class GeneratedScriptTest(unittest.TestCase):
    def test_build_script_covers_shapes_materials_and_exports(self):
        script = bm.generate_build_script()
        for needle in ("import bpy", "primitive_cube_add",
                       "primitive_cylinder_add", "from_pydata",
                       "BSDF_PRINCIPLED", "Base Color", "Roughness",
                       "Metallic", "Alpha", "save_as_mainfile",
                       'export_format="GLB"', "GLTF_EMBEDDED",
                       "export_scene.fbx", "obj_export",
                       "--background", "AM_BLENDER_RESULT"):
            self.assertIn(needle, script)

    def test_inspect_script_reads_every_format_and_never_saves(self):
        script = bm.generate_inspect_script()
        for needle in ("open_mainfile", "import_scene.gltf",
                       "import_scene.fbx", "obj_import"):
            self.assertIn(needle, script)
        self.assertNotIn("save_as_mainfile", script)

    def test_generated_scripts_are_valid_python(self):
        compile(bm.generate_build_script(), "build.py", "exec")
        compile(bm.generate_inspect_script(), "inspect.py", "exec")


class FindBlenderTest(unittest.TestCase):
    def test_explicit_path_and_env_and_path_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "blender"
            fake.write_text("")
            self.assertEqual(bm.find_blender(str(fake)), str(fake))
            self.assertEqual(
                bm.find_blender(environ={"BLENDER_EXE": str(fake)},
                                which=lambda name: None, candidates=[]),
                str(fake))
            self.assertEqual(
                bm.find_blender(environ={},
                                which=lambda name: str(fake),
                                candidates=[]),
                str(fake))

    def test_missing_blender_fails_loud_with_install_help(self):
        with self.assertRaises(bm.BlenderNotFound) as caught:
            bm.find_blender(environ={}, which=lambda name: None,
                            candidates=[])
        self.assertIn("blender.org/download", str(caught.exception))
        self.assertIn("--blender", str(caught.exception))
        with self.assertRaises(bm.BlenderNotFound):
            bm.find_blender("/no/such/blender")


class RefuseOverwriteTest(unittest.TestCase):
    def test_build_refuses_existing_output_before_blender_lookup(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(sample_spec()))
            out = Path(tmp) / "model.glb"
            out.write_bytes(b"old")
            with self.assertRaises(bm.ExistsError_):
                bm.build(str(spec_path), [str(out)])
            self.assertEqual(out.read_bytes(), b"old")

    def test_dry_run_writes_script_and_refuses_to_replace_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(sample_spec()))
            script = Path(tmp) / "build_model.py"
            result = bm.build(str(spec_path), [str(Path(tmp) / "m.glb")],
                              dry_run=True, script_out=str(script))
            self.assertTrue(result["dry_run"])
            self.assertIn("import bpy", script.read_text())
            self.assertFalse((Path(tmp) / "m.glb").exists())
            with self.assertRaises(bm.ExistsError_):
                bm.build(str(spec_path), [str(Path(tmp) / "m.glb")],
                         dry_run=True, script_out=str(script))

    def test_bad_output_format_and_duplicate_format(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(sample_spec()))
            with self.assertRaises(bm.SpecError):
                bm.build(str(spec_path), [str(Path(tmp) / "m.dwg")])
            with self.assertRaises(bm.SpecError):
                bm.build(str(spec_path), [str(Path(tmp) / "a.glb"),
                                          str(Path(tmp) / "b.glb")])


OBJ_TEXT = """\
o Slab
v 0 0 0
v 12 0 0
v 12 0.3 8
v 0 0.3 8
usemtl concrete
f 1 2 3 4
o Column
v 5.75 0 3.75
v 6.25 3.2 4.25
usemtl concrete
f 5 6
"""


def fake_gltf():
    return {
        "asset": {"version": "2.0"},
        "materials": [{"name": "concrete"}],
        "accessors": [
            {"min": [-6, 0, -4], "max": [6, 0.3, 4]},
            {"min": [-0.25, 0, -0.25], "max": [0.25, 3.2, 0.25]},
        ],
        "meshes": [
            {"name": "Slab", "primitives": [
                {"attributes": {"POSITION": 0}, "material": 0}]},
            {"name": "Column", "primitives": [
                {"attributes": {"POSITION": 1}, "material": 0}]},
        ],
        "nodes": [
            {"name": "Slab", "mesh": 0, "translation": [6, 0, 4]},
            {"name": "Column", "mesh": 1, "translation": [6, 0.3, 4]},
        ],
    }


class ReadBackTest(unittest.TestCase):
    def test_parse_obj(self):
        report = bm.parse_obj(OBJ_TEXT)
        self.assertEqual(report["object_count"], 2)
        self.assertEqual(report["materials"], ["concrete"])
        slab = report["objects"][0]
        self.assertEqual(slab["size"], [12.0, 0.3, 8.0])

    def test_parse_gltf_applies_node_translation(self):
        report = bm.parse_gltf(fake_gltf())
        self.assertEqual(report["object_count"], 2)
        self.assertEqual([o["name"] for o in report["objects"]],
                         ["Slab", "Column"])
        self.assertAlmostEqual(report["bounds"]["size"][0], 12.0)
        self.assertAlmostEqual(report["bounds"]["size"][1], 3.5)
        self.assertEqual(report["materials"], ["concrete"])

    def test_parse_glb_binary(self):
        payload = json.dumps(fake_gltf()).encode()
        payload += b" " * ((4 - len(payload) % 4) % 4)
        data = (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(payload))
                + struct.pack("<I4s", len(payload), b"JSON") + payload)
        self.assertEqual(bm.parse_glb(data)["object_count"], 2)
        with self.assertRaises(bm.RunError):
            bm.parse_glb(b"not a glb file at all")

    def test_inspect_obj_and_gltf_without_blender(self):
        with tempfile.TemporaryDirectory() as tmp:
            obj = Path(tmp) / "model.obj"
            obj.write_text(OBJ_TEXT)
            report = bm.inspect(str(obj))
            self.assertEqual(report["format"], "obj")
            self.assertEqual(report["object_count"], 2)
            gltf = Path(tmp) / "model.gltf"
            gltf.write_text(json.dumps(fake_gltf()))
            self.assertEqual(bm.inspect(str(gltf))["object_count"], 2)
            with self.assertRaises(bm.SpecError):
                bm.inspect(str(Path(tmp) / "missing.obj"))

    def test_compare_reports_catches_count_size_and_material(self):
        plan = plan_of(sample_spec())
        expected = bm.expected_report(plan)
        good = json.loads(json.dumps(expected))
        self.assertEqual(bm.compare_reports(expected, good, "x.glb"), [])
        bad = json.loads(json.dumps(expected))
        bad["object_count"] -= 1
        bad["objects"] = bad["objects"][:-1]
        bad["bounds"]["size"] = [99, 1, 1]
        bad["materials"] = []
        problems = bm.compare_reports(expected, bad, "x.glb")
        self.assertEqual(len(problems), 4)  # count, names, size, material

    def test_compare_ignores_up_axis_swap(self):
        plan = plan_of(sample_spec())
        expected = bm.expected_report(plan)
        swapped = json.loads(json.dumps(expected))
        size = swapped["bounds"]["size"]
        swapped["bounds"]["size"] = [size[0], size[2], size[1]]
        self.assertEqual(bm.compare_reports(expected, swapped, "x"), [])


class CliTest(unittest.TestCase):
    def test_plan_and_inspect_exit_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = Path(tmp) / "spec.json"
            spec_path.write_text(json.dumps(sample_spec()))
            self.assertEqual(
                bm.main(["plan", "--spec", str(spec_path)]), 0)
            bad = Path(tmp) / "bad.json"
            bad.write_text('{"objects": []}')
            self.assertEqual(bm.main(["plan", "--spec", str(bad)]), 2)
            out = Path(tmp) / "model.glb"
            out.write_bytes(b"old")
            self.assertEqual(
                bm.main(["build", "--spec", str(spec_path),
                         "--out", str(out)]), 3)


if __name__ == "__main__":
    unittest.main()
