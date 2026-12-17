"""Draw a simple dimensioned room plan as a new DXF file.

Headless route (no AutoCAD): ezdxf writes the DXF. This script never edits
a file in place. It writes a NEW file and refuses to overwrite one that
already exists. It reads only the spec file you name.

Design follows U-C4N/Autocad-MCP (MIT), headless ezdxf engine:
validate the whole spec before any draw, measure areas off the drawn walls
(never type them), refuse by name when a value is wrong.

Usage:
    python draw_room_plan.py --spec room.json --out plan.dxf

Exit codes: 0 drawn, 2 bad spec or bad arguments, 3 output file exists.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import tempfile

import ezdxf
from ezdxf.enums import TextEntityAlignment

WALLS = ("north", "south", "east", "west")
SPEC_KEYS = {"room", "doors", "windows"}
ROOM_KEYS = {"name", "width_mm", "length_mm", "wall_mm"}
DOOR_KEYS = {"wall", "offset_mm", "width_mm", "swing"}
WINDOW_KEYS = {"wall", "offset_mm", "width_mm", "sill_mm"}
LAYERS = {
    "A-WALL": 7,
    "A-DOOR": 3,
    "A-GLAZ": 5,
    "A-ANNO-DIMS": 2,
    "A-ANNO-TEXT": 7,
}
DIM_OFFSET_MM = 600
TEXT_HEIGHT_MM = 250


def fail(message):
    """Build one named validation error."""
    raise ValueError(message)


def _number(value, path, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail(path + ": give a number.")
    if not math.isfinite(value) or value < low or value > high:
        fail(path + ": give a number from " + str(low) + " to " + str(high) + ".")
    return float(value)


def _check_keys(obj, allowed, path):
    if not isinstance(obj, dict):
        fail(path + ": give an object.")
    for key in obj:
        if key not in allowed:
            fail(path + "." + str(key) + ": unknown key.")


def _check_opening(item, keys, path, wall_len):
    _check_keys(item, keys, path)
    wall = item.get("wall")
    if wall not in WALLS:
        fail(path + ".wall: use north, south, east or west.")
    offset = _number(item.get("offset_mm"), path + ".offset_mm", 0, wall_len)
    width = _number(item.get("width_mm"), path + ".width_mm", 100, wall_len)
    if offset + width > wall_len:
        fail(path + ": the opening runs past the end of the wall.")
    return {"wall": wall, "offset": offset, "width": width}


def validate_spec(spec):
    """Check the whole spec before any draw. Return a clean spec."""
    _check_keys(spec, SPEC_KEYS, "spec")
    room = spec.get("room")
    _check_keys(room, ROOM_KEYS, "room")
    width = _number(room.get("width_mm"), "room.width_mm", 500, 30000)
    length = _number(room.get("length_mm"), "room.length_mm", 500, 30000)
    wall = _number(room.get("wall_mm"), "room.wall_mm", 50, 1000)
    if wall * 2 >= min(width, length):
        fail("room.wall_mm: the walls meet in the middle; use thinner walls.")
    name = room.get("name", "Room A")
    if not isinstance(name, str) or not name.strip() or len(name) > 60:
        fail("room.name: give a short room name.")
    wall_len = {"north": width, "south": width, "east": length, "west": length}
    doors = []
    for index, item in enumerate(spec.get("doors") or []):
        path = "doors[" + str(index) + "]"
        door = _check_opening(item, DOOR_KEYS, path, wall_len[item.get("wall", "")] if item.get("wall") in WALLS else width)
        swing = item.get("swing", "left")
        if swing not in ("left", "right"):
            fail(path + ".swing: use left or right.")
        door["swing"] = swing
        doors.append(door)
    windows = []
    for index, item in enumerate(spec.get("windows") or []):
        path = "windows[" + str(index) + "]"
        window = _check_opening(item, WINDOW_KEYS, path, wall_len[item.get("wall", "")] if item.get("wall") in WALLS else width)
        _number(item.get("sill_mm", 0), path + ".sill_mm", 0, 3000)
        window["sill_mm"] = float(item.get("sill_mm", 0))
        windows.append(window)
    for wall_name in WALLS:
        spans = []
        for index, item in enumerate(doors):
            if item["wall"] == wall_name:
                spans.append((item["offset"], item["offset"] + item["width"], "doors[" + str(index) + "]"))
        for index, item in enumerate(windows):
            if item["wall"] == wall_name:
                spans.append((item["offset"], item["offset"] + item["width"], "windows[" + str(index) + "]"))
        spans.sort()
        for first, second in zip(spans, spans[1:]):
            if second[0] < first[1]:
                fail(first[2] + " overlaps " + second[2] + " on the " + wall_name + " wall.")
    return {
        "room": {"name": name.strip(), "width": width, "length": length, "wall": wall},
        "doors": doors,
        "windows": windows,
    }


def _wall_runs(wall_len, openings):
    """Split one wall into solid runs around its openings."""
    spans = sorted((item["offset"], item["offset"] + item["width"]) for item in openings)
    runs = []
    start = 0.0
    for low, high in spans:
        if low > start:
            runs.append((start, low))
        start = max(start, high)
    if start < wall_len:
        runs.append((start, wall_len))
    return runs


def _to_global(wall_name, width, length, u, v):
    """Map wall-local (u along the wall, v into the room) to plan (x, y)."""
    if wall_name == "south":
        return (u, v)
    if wall_name == "north":
        return (u, length - v)
    if wall_name == "west":
        return (v, u)
    return (width - v, u)


def _arc_angles(closed_dir, open_dir):
    """Return (start, end) degrees for the 90 degree swing arc."""
    a0 = math.degrees(math.atan2(closed_dir[1], closed_dir[0])) % 360.0
    a1 = math.degrees(math.atan2(open_dir[1], open_dir[0])) % 360.0
    if (a1 - a0) % 360.0 == 90.0:
        return (a0, a1)
    return (a1, a0)


def draw_plan(spec, out_path):
    """Draw the validated spec into a new DXF file. Return the preview."""
    room = spec["room"]
    width = room["width"]
    length = room["length"]
    wall = room["wall"]
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for layer_name, color in LAYERS.items():
        doc.layers.add(layer_name, color=color)
    msp = doc.modelspace()
    wall_len = {"north": width, "south": width, "east": length, "west": length}
    for wall_name in WALLS:
        openings = [item for item in spec["doors"] + spec["windows"] if item["wall"] == wall_name]
        # Local v: 0 is the outer face, wall is the inner face, for every wall.
        outer, inner = 0.0, wall
        for low, high in _wall_runs(wall_len[wall_name], openings):
            p1 = _to_global(wall_name, width, length, low, outer)
            p2 = _to_global(wall_name, width, length, high, outer)
            msp.add_line(p1, p2, dxfattribs={"layer": "A-WALL"})
            q1 = _to_global(wall_name, width, length, low, inner)
            q2 = _to_global(wall_name, width, length, high, inner)
            msp.add_line(q1, q2, dxfattribs={"layer": "A-WALL"})
    for door in spec["doors"]:
        wall_name = door["wall"]
        hinge_u = door["offset"] if door["swing"] == "left" else door["offset"] + door["width"]
        hinge = _to_global(wall_name, width, length, hinge_u, wall)
        leaf_end = _to_global(wall_name, width, length, hinge_u, wall + door["width"])
        msp.add_line(hinge, leaf_end, dxfattribs={"layer": "A-DOOR"})
        closed_end = _to_global(wall_name, width, length, hinge_u + door["width"] if door["swing"] == "left" else hinge_u - door["width"], wall)
        closed_dir = (closed_end[0] - hinge[0], closed_end[1] - hinge[1])
        open_dir = (leaf_end[0] - hinge[0], leaf_end[1] - hinge[1])
        start, end = _arc_angles(closed_dir, open_dir)
        msp.add_arc(hinge, radius=door["width"], start_angle=start, end_angle=end, dxfattribs={"layer": "A-DOOR"})
    for window in spec["windows"]:
        wall_name = window["wall"]
        for frac in (1.0 / 3.0, 2.0 / 3.0):
            p1 = _to_global(wall_name, width, length, window["offset"], wall * frac)
            p2 = _to_global(wall_name, width, length, window["offset"] + window["width"], wall * frac)
            msp.add_line(p1, p2, dxfattribs={"layer": "A-GLAZ"})
    # Signed distance from the measured line, along the left side of p1 -> p2.
    dims = [
        ((0.0, 0.0), (width, 0.0), -DIM_OFFSET_MM),
        ((0.0, length), (width, length), DIM_OFFSET_MM),
        ((0.0, 0.0), (0.0, length), DIM_OFFSET_MM),
        ((width, 0.0), (width, length), -DIM_OFFSET_MM),
    ]
    for p1, p2, distance in dims:
        dim = msp.add_aligned_dim(p1=p1, p2=p2, distance=distance, dxfattribs={"layer": "A-ANNO-DIMS"})
        dim.render()
    area_m2 = round((width - 2.0 * wall) * (length - 2.0 * wall) / 1000000.0, 2)
    center = (width / 2.0, length / 2.0)
    name_text = msp.add_text(room["name"], dxfattribs={"layer": "A-ANNO-TEXT", "height": TEXT_HEIGHT_MM})
    name_text.set_placement((center[0], center[1] + TEXT_HEIGHT_MM), align=TextEntityAlignment.MIDDLE_CENTER)
    area_text = msp.add_text(str(area_m2) + " m2", dxfattribs={"layer": "A-ANNO-TEXT", "height": TEXT_HEIGHT_MM})
    area_text.set_placement((center[0], center[1] - TEXT_HEIGHT_MM), align=TextEntityAlignment.MIDDLE_CENTER)
    counts = {}
    for entity in msp:
        layer = entity.dxf.layer
        counts[layer] = counts.get(layer, 0) + 1
    preview = {
        "output": str(out_path),
        "room": {
            "name": room["name"],
            "width_mm": width,
            "length_mm": length,
            "wall_mm": wall,
            "area_m2": area_m2,
        },
        "openings": {"doors": len(spec["doors"]), "windows": len(spec["windows"])},
        "counts": counts,
        "bounds": {
            "min": [-DIM_OFFSET_MM, -DIM_OFFSET_MM],
            "max": [width + DIM_OFFSET_MM, length + DIM_OFFSET_MM],
        },
    }
    out_dir = os.path.dirname(os.path.abspath(out_path))
    handle = tempfile.NamedTemporaryFile(prefix="archi-plan-", suffix=".dxf", dir=out_dir, delete=False)
    tmp_path = handle.name
    handle.close()
    try:
        doc.saveas(tmp_path)
        os.replace(tmp_path, out_path)
    except BaseException:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise
    return preview


def load_spec(spec_path):
    """Read and validate one spec file. Return the clean spec."""
    with open(spec_path, "r", encoding="utf-8") as handle:
        raw = json.load(handle)
    if not isinstance(raw, dict):
        fail("spec: give one JSON object.")
    return validate_spec(raw)


def main(argv=None):
    """Run the draw. Return an exit code."""
    parser = argparse.ArgumentParser(description="Draw a dimensioned room plan as a new DXF file.")
    parser.add_argument("--spec", required=True, help="JSON room spec file.")
    parser.add_argument("--out", required=True, help="New DXF file to write. Must not exist yet.")
    args = parser.parse_args(argv)
    if not args.out.lower().endswith(".dxf"):
        print("error: --out must end with .dxf (ezdxf cannot write DWG).", file=sys.stderr)
        return 2
    if os.path.exists(args.out):
        print("error: output already exists, will not overwrite: " + args.out, file=sys.stderr)
        return 3
    try:
        spec = load_spec(args.spec)
        preview = draw_plan(spec, args.out)
    except ValueError as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2
    except (OSError, ezdxf.DXFError) as exc:
        print("error: " + str(exc), file=sys.stderr)
        return 2
    print(json.dumps(preview, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
