"""Tests for photo_plan.py: record checks and spec conversion.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
"""

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).parents[1]
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import photo_plan as pp  # noqa: E402

FIXTURE = {
    "source": {"kind": "photos", "tool": "manual",
               "files": ["room-a-1.jpg", "room-a-2.jpg"]},
    "scale": {"reference": "door leaf measured 0.9 m",
              "confidence": "medium"},
    "rooms": [
        {"name": "Room A", "width_m": 4.5, "length_m": 3.6,
         "height_m": 2.7, "wall_m": 0.2, "confidence": "medium"},
        {"name": "Room B", "width_m": 3.0, "length_m": 3.6,
         "origin_m": [4.5, 0], "confidence": "low"},
    ],
    "openings": [
        {"kind": "door", "room": "Room A", "side": "south",
         "offset_m": 0.9, "width_m": 0.9, "swing": "left",
         "confidence": "high"},
        {"kind": "window", "room": "Room A", "side": "north",
         "offset_m": 1.2, "width_m": 1.5, "sill_m": 0.9,
         "confidence": "medium"},
        {"kind": "door", "room": "Room B", "side": "west",
         "offset_m": 1.0, "width_m": 0.8, "confidence": "low"},
    ],
    "checks": [
        {"item": "Measure Room B width on site", "status": "open"},
        {"item": "Confirm window sill height", "status": "done"},
    ],
}


def fixture():
    return copy.deepcopy(FIXTURE)


class ValidateTest(unittest.TestCase):
    def test_fixture_is_valid_with_two_warnings(self):
        warnings = pp.validate(fixture())
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("Room B" in w for w in warnings))

    def test_missing_scale_reference_warns(self):
        record = fixture()
        del record["scale"]
        warnings = pp.validate(record)
        self.assertTrue(any("scale.reference" in w for w in warnings))

    def test_bad_source_kind_refused(self):
        record = fixture()
        record["source"]["kind"] = "drone"
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_unknown_key_refused(self):
        record = fixture()
        record["rooms"][0]["area_m2"] = 16.2
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_duplicate_room_name_refused(self):
        record = fixture()
        record["rooms"][1]["name"] = "Room A"
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_opening_past_wall_end_refused(self):
        record = fixture()
        record["openings"][0]["offset_m"] = 4.0
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_overlapping_openings_refused(self):
        record = fixture()
        record["openings"].append(
            {"kind": "window", "room": "Room A", "side": "south",
             "offset_m": 1.0, "width_m": 1.0, "confidence": "high"})
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_opening_for_unknown_room_refused(self):
        record = fixture()
        record["openings"][0]["room"] = "Room C"
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_bad_confidence_refused(self):
        record = fixture()
        record["rooms"][0]["confidence"] = "sure"
        with self.assertRaises(pp.RecordError):
            pp.validate(record)

    def test_open_checks_lists_open_only(self):
        record = fixture()
        lines = pp.open_checks(record, pp.validate(record))
        self.assertTrue(any("Measure Room B width" in l for l in lines))
        self.assertFalse(any("sill" in l for l in lines))


class ConvertTest(unittest.TestCase):
    def test_to_autocad_named_room(self):
        spec = pp.to_autocad(fixture(), "Room A")
        self.assertEqual(spec["room"], {"name": "Room A",
                                        "width_mm": 4500,
                                        "length_mm": 3600,
                                        "wall_mm": 200})
        self.assertEqual(spec["doors"],
                         [{"wall": "south", "offset_mm": 900,
                           "width_mm": 900, "swing": "left"}])
        self.assertEqual(spec["windows"],
                         [{"wall": "north", "offset_mm": 1200,
                           "width_mm": 1500, "sill_mm": 900}])

    def test_to_autocad_many_rooms_needs_a_name(self):
        with self.assertRaises(pp.RecordError):
            pp.to_autocad(fixture())

    def test_to_autocad_unknown_room_refused(self):
        with self.assertRaises(pp.RecordError):
            pp.to_autocad(fixture(), "Room C")

    def test_to_blender_walls_and_openings(self):
        spec = pp.to_blender(fixture())
        names = [obj["name"] for obj in spec["objects"]]
        self.assertEqual(len(names), 10)  # 2 rooms x (slab + 4 walls)
        self.assertEqual(len(set(names)), 10)
        south = next(o for o in spec["objects"]
                     if o["name"] == "Room A Wall South")
        self.assertEqual(south["from"], [0.0, 0.0, 0])
        self.assertEqual(south["to"], [4.5, 0.0, 0])
        self.assertEqual(south["openings"],
                         [{"offset": 0.9, "width": 0.9, "height": 2.1}])
        north = next(o for o in spec["objects"]
                     if o["name"] == "Room A Wall North")
        self.assertEqual(north["openings"][0]["sill"], 0.9)
        slab_b = next(o for o in spec["objects"]
                      if o["name"] == "Room B Slab")
        self.assertEqual(slab_b["location"][0], 6.0)


class CliTest(unittest.TestCase):
    def run_cli(self, record, *args):
        tmp = tempfile.mkdtemp()
        path = Path(tmp) / "record.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        out = Path(tmp) / "out.json"
        argv = [a.replace("{record}", str(path))
                 .replace("{out}", str(out)) for a in args]
        return pp.main(argv), out

    def test_validate_exit_0(self):
        code, _ = self.run_cli(fixture(), "validate",
                               "--record", "{record}")
        self.assertEqual(code, 0)

    def test_bad_record_exit_2(self):
        record = fixture()
        record["rooms"] = []
        code, _ = self.run_cli(record, "validate",
                               "--record", "{record}")
        self.assertEqual(code, 2)

    def test_to_blender_writes_new_file_only(self):
        code, out = self.run_cli(fixture(), "to-blender",
                                 "--record", "{record}",
                                 "--out", "{out}")
        self.assertEqual(code, 0)
        self.assertTrue(out.exists())
        code, _ = self.run_cli(fixture(), "to-blender",
                               "--record", "{record}",
                               "--out", str(out))
        self.assertEqual(code, 3)


if __name__ == "__main__":
    unittest.main()
