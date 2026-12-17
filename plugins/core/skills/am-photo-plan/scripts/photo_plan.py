#!/usr/bin/env python3
"""Turn a photo/scan extraction record into plan and model specs.

The record is a JSON file that a person or an external tool filled in
from room photos, a phone scan, a video or a listing photo. It holds
rectangular rooms, door and window openings, a confidence value for
each item, and the scale reference that sets the size.

This script never reads a photo and never runs an external tool. It
checks the record, lists the human checks that are still open, and
converts the record to a spec for am-autocad-draw (one room, JSON,
millimetres) or am-blender-model (all rooms, JSON, metres).

    python photo_plan.py validate   --record record.json
    python photo_plan.py checklist  --record record.json
    python photo_plan.py to-autocad --record record.json --out room.json
    python photo_plan.py to-autocad --record record.json --room "Room A" --out room.json
    python photo_plan.py to-blender --record record.json --out model.json

Exit codes: 0 done, 2 bad record, 3 output exists.
Python 3 standard library only. Sizes in the record are metres.
"""
import argparse
import json
import sys
from pathlib import Path

SIDES = ("north", "south", "east", "west")
CONFIDENCE = ("high", "medium", "low")
SOURCE_KINDS = ("photos", "scan", "video", "listing")
OPENING_KINDS = ("door", "window")
RECORD_KEYS = {"source", "scale", "rooms", "openings", "checks"}
SOURCE_KEYS = {"kind", "tool", "files", "captured"}
SCALE_KEYS = {"reference", "confidence"}
ROOM_KEYS = {"name", "width_m", "length_m", "height_m", "wall_m",
             "origin_m", "confidence"}
OPENING_KEYS = {"kind", "room", "side", "offset_m", "width_m",
                "height_m", "sill_m", "swing", "confidence"}
CHECK_KEYS = {"item", "status", "note"}
DEFAULT_HEIGHT_M = 2.7
DEFAULT_WALL_M = 0.15
DEFAULT_DOOR_HEIGHT_M = 2.1
DEFAULT_WINDOW_HEIGHT_M = 1.5
DEFAULT_SILL_M = 0.9


class RecordError(Exception):
    """One record problem. The message names the bad value."""


def _num(value, where, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RecordError("%s must be a number, got %r" % (where, value))
    if not low <= value <= high:
        raise RecordError("%s must be %s to %s, got %s"
                          % (where, low, high, value))
    return float(value)


def _text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise RecordError("%s must be text, got %r" % (where, value))
    return value


def _keys(obj, allowed, where):
    if not isinstance(obj, dict):
        raise RecordError("%s must be an object, got %r" % (where, obj))
    unknown = sorted(set(obj) - allowed)
    if unknown:
        raise RecordError("%s has unknown key %r" % (where, unknown[0]))


def _confidence(obj, where):
    value = obj.get("confidence", "low")
    if value not in CONFIDENCE:
        raise RecordError("%s.confidence must be high, medium or low, "
                          "got %r" % (where, value))
    return value


def validate(record):
    """Check the whole record. Return a list of warning lines."""
    warnings = []
    _keys(record, RECORD_KEYS, "record")

    source = record.get("source", {})
    _keys(source, SOURCE_KEYS, "source")
    if source.get("kind") not in SOURCE_KINDS:
        raise RecordError("source.kind must be photos, scan, video or "
                          "listing, got %r" % (source.get("kind"),))
    if "tool" in source:
        _text(source["tool"], "source.tool")

    scale = record.get("scale")
    if not isinstance(scale, dict) or not scale.get("reference"):
        warnings.append("scale.reference is missing: sizes have no "
                        "measured reference and stay estimates")
    else:
        _keys(scale, SCALE_KEYS, "scale")
        _text(scale["reference"], "scale.reference")
        if _confidence(scale, "scale") == "low":
            warnings.append("scale.confidence is low: measure one real "
                            "size on site before you trust any size")

    rooms = record.get("rooms")
    if not isinstance(rooms, list) or not rooms:
        raise RecordError("rooms must be a list with one room or more")
    by_name = {}
    for i, room in enumerate(rooms):
        where = "rooms[%d]" % i
        _keys(room, ROOM_KEYS, where)
        name = _text(room.get("name"), where + ".name")
        if name in by_name:
            raise RecordError("%s.name %r is used two times"
                              % (where, name))
        _num(room.get("width_m"), where + ".width_m", 0.5, 60)
        _num(room.get("length_m"), where + ".length_m", 0.5, 60)
        if "height_m" in room:
            _num(room["height_m"], where + ".height_m", 1.8, 12)
        if "wall_m" in room:
            _num(room["wall_m"], where + ".wall_m", 0.05, 1.0)
        origin = room.get("origin_m", [0, 0])
        if (not isinstance(origin, list) or len(origin) != 2):
            raise RecordError("%s.origin_m must be [x, y] in metres"
                              % where)
        _num(origin[0], where + ".origin_m[0]", -500, 500)
        _num(origin[1], where + ".origin_m[1]", -500, 500)
        if _confidence(room, where) == "low":
            warnings.append("%s (%s) confidence is low: measure the "
                            "room on site" % (where, name))
        by_name[name] = room

    openings = record.get("openings", [])
    if not isinstance(openings, list):
        raise RecordError("openings must be a list")
    seen = {}
    for i, opening in enumerate(openings):
        where = "openings[%d]" % i
        _keys(opening, OPENING_KEYS, where)
        if opening.get("kind") not in OPENING_KINDS:
            raise RecordError("%s.kind must be door or window, got %r"
                              % (where, opening.get("kind")))
        room = by_name.get(opening.get("room"))
        if room is None:
            raise RecordError("%s.room %r names no room in rooms"
                              % (where, opening.get("room")))
        side = opening.get("side")
        if side not in SIDES:
            raise RecordError("%s.side must be north, south, east or "
                              "west, got %r" % (where, side))
        wall_len = (room["width_m"] if side in ("north", "south")
                    else room["length_m"])
        offset = _num(opening.get("offset_m"), where + ".offset_m",
                      0, 60)
        width = _num(opening.get("width_m"), where + ".width_m",
                     0.2, 12)
        if offset + width > wall_len + 1e-9:
            raise RecordError("%s runs past the %s wall end: offset "
                              "%s + width %s > wall %s"
                              % (where, side, offset, width, wall_len))
        if "height_m" in opening:
            _num(opening["height_m"], where + ".height_m", 0.2, 6)
        if "sill_m" in opening:
            _num(opening["sill_m"], where + ".sill_m", 0, 4)
        if opening.get("swing") not in (None, "left", "right"):
            raise RecordError("%s.swing must be left or right, got %r"
                              % (where, opening.get("swing")))
        key = (opening["room"], side)
        for other_offset, other_width, other_i in seen.get(key, []):
            if offset < other_offset + other_width and \
                    other_offset < offset + width:
                raise RecordError("%s overlaps openings[%d] on the %s "
                                  "wall of %s" % (where, other_i, side,
                                                  opening["room"]))
        seen.setdefault(key, []).append((offset, width, i))
        if _confidence(opening, where) == "low":
            warnings.append("%s (%s on %s %s wall) confidence is low: "
                            "check it in the photo or on site"
                            % (where, opening["kind"], opening["room"],
                               side))

    checks = record.get("checks", [])
    if not isinstance(checks, list):
        raise RecordError("checks must be a list")
    for i, check in enumerate(checks):
        where = "checks[%d]" % i
        _keys(check, CHECK_KEYS, where)
        _text(check.get("item"), where + ".item")
        if check.get("status", "open") not in ("open", "done"):
            raise RecordError("%s.status must be open or done, got %r"
                              % (where, check.get("status")))
    return warnings


def open_checks(record, warnings):
    """Human check lines: warnings first, then open record checks."""
    lines = list(warnings)
    for check in record.get("checks", []):
        if check.get("status", "open") == "open":
            line = "check: " + check["item"]
            if check.get("note"):
                line += " (" + check["note"] + ")"
            lines.append(line)
    return lines


def _mm(metres):
    return int(round(metres * 1000))


def to_autocad(record, room_name=None):
    """One room as an am-autocad-draw spec (millimetres)."""
    rooms = record["rooms"]
    if room_name is None:
        if len(rooms) > 1:
            names = ", ".join(r["name"] for r in rooms)
            raise RecordError("record holds %d rooms (%s): name one "
                              "with --room" % (len(rooms), names))
        room = rooms[0]
    else:
        room = next((r for r in rooms if r["name"] == room_name), None)
        if room is None:
            raise RecordError("--room %r names no room in the record"
                              % room_name)
    spec = {"room": {
        "name": room["name"],
        "width_mm": _mm(room["width_m"]),
        "length_mm": _mm(room["length_m"]),
        "wall_mm": _mm(room.get("wall_m", DEFAULT_WALL_M)),
    }, "doors": [], "windows": []}
    for opening in record.get("openings", []):
        if opening["room"] != room["name"]:
            continue
        if opening["kind"] == "door":
            spec["doors"].append({
                "wall": opening["side"],
                "offset_mm": _mm(opening["offset_m"]),
                "width_mm": _mm(opening["width_m"]),
                "swing": opening.get("swing", "left"),
            })
        else:
            spec["windows"].append({
                "wall": opening["side"],
                "offset_mm": _mm(opening["offset_m"]),
                "width_mm": _mm(opening["width_m"]),
                "sill_mm": _mm(opening.get("sill_m", DEFAULT_SILL_M)),
            })
    return spec


def to_blender(record):
    """All rooms as an am-blender-model spec (metres).

    Each room gets a floor slab and four walls with its openings.
    Two rooms that share a wall get two walls in the same place;
    delete one in Blender, or merge the rooms in the record first.
    """
    objects = []
    for room in record["rooms"]:
        name = room["name"]
        width = float(room["width_m"])
        length = float(room["length_m"])
        height = float(room.get("height_m", DEFAULT_HEIGHT_M))
        wall = float(room.get("wall_m", DEFAULT_WALL_M))
        ox, oy = [float(v) for v in room.get("origin_m", [0, 0])]
        objects.append({
            "name": name + " Slab", "kind": "slab",
            "location": [ox + width / 2, oy + length / 2, -0.075],
            "size": [width, length, 0.15],
        })
        edges = {
            "south": ([ox, oy, 0], [ox + width, oy, 0]),
            "north": ([ox, oy + length, 0],
                      [ox + width, oy + length, 0]),
            "west": ([ox, oy, 0], [ox, oy + length, 0]),
            "east": ([ox + width, oy, 0],
                     [ox + width, oy + length, 0]),
        }
        for side in SIDES:
            start, end = edges[side]
            wall_openings = []
            for opening in record.get("openings", []):
                if opening["room"] != name or opening["side"] != side:
                    continue
                if opening["kind"] == "door":
                    wall_openings.append({
                        "offset": float(opening["offset_m"]),
                        "width": float(opening["width_m"]),
                        "height": float(opening.get(
                            "height_m", DEFAULT_DOOR_HEIGHT_M)),
                    })
                else:
                    wall_openings.append({
                        "offset": float(opening["offset_m"]),
                        "width": float(opening["width_m"]),
                        "height": float(opening.get(
                            "height_m", DEFAULT_WINDOW_HEIGHT_M)),
                        "sill": float(opening.get(
                            "sill_m", DEFAULT_SILL_M)),
                    })
            obj = {
                "name": "%s Wall %s" % (name, side.capitalize()),
                "kind": "wall", "from": start, "to": end,
                "height": height, "thickness": wall,
            }
            if wall_openings:
                obj["openings"] = wall_openings
            objects.append(obj)
    return {"name": "Photo plan estimate", "objects": objects}


def load_record(path):
    try:
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except OSError as exc:
        raise RecordError("cannot read record file: %s" % exc)
    except json.JSONDecodeError as exc:
        raise RecordError("record file is not valid JSON: %s" % exc)
    if not isinstance(record, dict):
        raise RecordError("record must be a JSON object")
    return record


def write_new(path, data):
    target = Path(path)
    if target.exists():
        print("refused: %s already exists; use a new name" % target)
        return 3
    target.write_text(json.dumps(data, indent=2) + "\n",
                      encoding="utf-8")
    print("wrote %s" % target)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("validate", "checklist", "to-autocad", "to-blender"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--record", required=True)
        if name in ("to-autocad", "to-blender"):
            cmd.add_argument("--out", required=True)
        if name == "to-autocad":
            cmd.add_argument("--room")
    args = parser.parse_args(argv)
    try:
        record = load_record(args.record)
        warnings = validate(record)
        if args.command == "validate":
            print("record ok: %d room(s), %d opening(s)"
                  % (len(record["rooms"]),
                     len(record.get("openings", []))))
            for line in open_checks(record, warnings):
                print("open check: " + line)
            return 0
        if args.command == "checklist":
            lines = open_checks(record, warnings)
            if not lines:
                print("no open checks: every item is medium or high "
                      "confidence and the scale has a reference")
            for line in lines:
                print("- " + line)
            print("Sizes are estimates from photos or a scan. "
                  "Measure on site before you build or order.")
            return 0
        if args.command == "to-autocad":
            spec = to_autocad(record, args.room)
        else:
            spec = to_blender(record)
    except RecordError as exc:
        print("bad record: %s" % exc)
        return 2
    for line in open_checks(record, warnings):
        print("open check: " + line)
    print("Sizes are estimates. Measure on site before you build.")
    return write_new(args.out, spec)


if __name__ == "__main__":
    sys.exit(main())
