# -*- coding: utf-8 -*-
"""am-accessibility-plan: pure checks on the JSON from read_accessibility.py.

No Revit needed. This is NOT a code review. The thresholds are example values from a
config file. The user must check them against the code that applies to the project.

Checks:
  1. door clear width below a threshold (door_widths)
  2. rooms with no accessible door (rooms_without_accessible_door)
  3. a simple room-graph route from the entrance room(s) to each target room, through
     doors that pass, and through lifts and ramps (routes)
  4. corridor width, estimated from the room boundary (corridor_widths)
  5. door maneuvering clearance rectangles inside the room boundary (door_clearances)
  6. lifts and ramps as route edges (build_links, ramp_rows)

Usage:
  python accessibility_checks.py read.json [--config thresholds.json] [--level NAME ...]
         [--start ROOM[,ROOM...]] [--targets REGEX] [--link "A@LEVEL=B@LEVEL" ...] [--json]

--start gives the entrance room(s) as room number or room id ("number@level" when the
number repeats on several levels). Without --start, the route check is skipped.
--level can repeat. Without --link, the route uses doors, ramps read from the model, and
(only when the config says auto_link_lifts is true) lifts that the name match finds.
--link adds a lift or a ramp that the model cannot show. It can repeat.
Plan units in the read are feet. Thresholds in the config are inches.
"""
import argparse
import heapq
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CONFIG = os.path.join(HERE, "..", "config", "default-thresholds.json")

DISCLAIMER = "Not a code review. The checks use the thresholds in the config file only."


class InputError(ValueError):
    """The read file or the config cannot support the checks."""


def load_json(path):
    with open(path, "r") as handle:
        return json.load(handle)


def load_config(path=None):
    cfg = load_json(path or DEFAULT_CONFIG)
    for key in ("min_door_clear_width_in", "door_width_deduction_in",
                "double_door_active_leaf_share"):
        if not isinstance(cfg.get(key), (int, float)) or isinstance(cfg.get(key), bool):
            raise InputError("config value %s must be a number" % key)
    if cfg["min_door_clear_width_in"] <= 0:
        raise InputError("min_door_clear_width_in must be above 0")
    if not 0 < cfg["double_door_active_leaf_share"] <= 1:
        raise InputError("double_door_active_leaf_share must be above 0 and at most 1")
    numbers = {"corridor_min_width_in": 44, "corridor_parallel_tol_deg": 5, "corridor_min_overlap_in": 6,
               "pull_side_depth_in": 60, "pull_side_latch_extension_in": 18,
               "push_side_depth_in": 48, "push_side_latch_extension_in": 12,
               "clearance_tolerance_in": 1, "default_wall_thickness_in": 8,
               "ramp_max_slope": 0.0833}
    for key, default in numbers.items():
        cfg.setdefault(key, default)
        if not isinstance(cfg[key], (int, float)) or isinstance(cfg[key], bool) or cfg[key] < 0:
            raise InputError("config value %s must be a number, 0 or more" % key)
    if cfg["corridor_min_width_in"] <= 0:
        raise InputError("corridor_min_width_in must be above 0")
    if cfg["ramp_max_slope"] <= 0:
        raise InputError("ramp_max_slope must be above 0")
    cfg.setdefault("corridor_name_regex", "corridor|hall|lobby|passage")
    cfg.setdefault("lift_room_regex", "elev|lift")
    for key in ("corridor_name_regex", "lift_room_regex"):
        try:
            re.compile(cfg[key])
        except re.error as err:
            raise InputError("config value %s is not a valid regex: %s" % (key, err))
    for key in ("clearance_include_room_regex", "clearance_exclude_room_regex"):
        cfg.setdefault(key, None)
        if cfg[key] in ("", []):
            cfg[key] = None
        if cfg[key] is not None:
            if not isinstance(cfg[key], str):
                raise InputError("config value %s must be text or null" % key)
            try:
                re.compile(cfg[key])
            except re.error as err:
                raise InputError("config value %s is not a valid regex: %s" % (key, err))
    cfg.setdefault("auto_link_lifts", False)
    cfg.setdefault("unknown_slope_passes", False)
    cfg.setdefault("door_swing_toward_facing", True)
    cfg.setdefault("door_latch_toward_hand", True)
    cfg.setdefault("extra_links", [])
    if not isinstance(cfg["extra_links"], list):
        raise InputError("extra_links must be a list")
    cfg.setdefault("double_door_name_words", [])
    cfg.setdefault("never_accessible_door_words", [])
    cfg.setdefault("unknown_width_passes", False)
    cfg.setdefault("confirmed_by_user", False)
    cfg.setdefault("status", "")
    cfg.setdefault("code_basis", "")
    return cfg


def _text(door):
    return ("%s %s" % (door.get("family") or "", door.get("type") or "")).lower()


def _has_word(text, words):
    return any(w.lower() in text for w in words)


def is_double(door, cfg):
    return _has_word(_text(door), cfg["double_door_name_words"])


def clear_width(door, cfg):
    """Clear width in inches, or None when the width is unknown.

    A value "clear_width_in" on the door (measured by the user) wins. Otherwise the clear
    width is the nominal width, split to the active leaf for a double door, minus the
    deduction from the config.
    """
    if door.get("clear_width_in") is not None:
        return float(door["clear_width_in"])
    width = door.get("width_in")
    if width is None:
        return None
    if is_double(door, cfg):
        width = width * cfg["double_door_active_leaf_share"]
    return width - cfg["door_width_deduction_in"]


def door_status(door, cfg):
    """PASS, FAIL, UNKNOWN (no width) or EXCLUDED (door type never accessible)."""
    if _has_word(_text(door), cfg["never_accessible_door_words"]):
        return "EXCLUDED"
    clear = clear_width(door, cfg)
    if clear is None:
        return "PASS" if cfg["unknown_width_passes"] else "UNKNOWN"
    return "PASS" if clear >= cfg["min_door_clear_width_in"] else "FAIL"


def level_set(level):
    """A level name, a list of names or None. Returns a set of names, or None for all."""
    if level is None:
        return None
    if isinstance(level, (list, tuple, set)):
        names = set(l for l in level if l)
        return names or None
    return set([level]) if level else None


def doors_on_level(data, level):
    doors = data.get("doors") or []
    names = level_set(level)
    if names:
        doors = [d for d in doors if d.get("level") in names]
    return doors


def rooms_on_level(data, level):
    rooms = data.get("rooms") or []
    names = level_set(level)
    if names:
        rooms = [r for r in rooms if r.get("level") in names]
    return rooms


def door_widths(doors, cfg):
    """One row per door: id, mark, family, type, width_in, clear_in, status."""
    rows = []
    for d in doors:
        clear = clear_width(d, cfg)
        rows.append({"id": d.get("id"), "mark": d.get("mark"), "level": d.get("level"),
                     "family": d.get("family"), "type": d.get("type"),
                     "width_in": d.get("width_in"),
                     "clear_in": None if clear is None else round(clear, 1),
                     "double": is_double(d, cfg),
                     "status": door_status(d, cfg)})
    return rows


# ---------------------------------------------------------------------------
# Plan geometry (feet). Boundary = {"outer": [[x, y], ...], "inner": [[[x, y], ...], ...]}.
# ---------------------------------------------------------------------------

EPS = 1e-6


def _clean_loop(points):
    """Tuples, no repeated point, no closing point."""
    out = []
    for p in points or []:
        p = (float(p[0]), float(p[1]))
        if out and abs(p[0] - out[-1][0]) < EPS and abs(p[1] - out[-1][1]) < EPS:
            continue
        out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < EPS and abs(out[0][1] - out[-1][1]) < EPS:
        out.pop()
    return out


def _signed_area(loop):
    total = 0.0
    for i in range(len(loop)):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % len(loop)]
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _loops(boundary):
    """(outer, [holes]) as clean loops, or (None, []) when the boundary is unusable."""
    if not boundary or not boundary.get("outer"):
        return None, []
    outer = _clean_loop(boundary["outer"])
    if len(outer) < 3:
        return None, []
    holes = [_clean_loop(h) for h in boundary.get("inner") or []]
    return outer, [h for h in holes if len(h) >= 3]


def oriented_segments(boundary):
    """Boundary segments with the room interior on the left of each segment.

    The outer loop runs counter-clockwise. Inner loops (holes: columns, shafts) run
    clockwise. Returns [] when the boundary is unusable.
    """
    outer, holes = _loops(boundary)
    if outer is None:
        return []
    if _signed_area(outer) < 0:
        outer.reverse()
    loops = [outer]
    for hole in holes:
        if _signed_area(hole) > 0:
            hole.reverse()
        loops.append(hole)
    segments = []
    for loop in loops:
        for i in range(len(loop)):
            segments.append((loop[i], loop[(i + 1) % len(loop)]))
    return segments


def _seg_distance(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 < EPS:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def _locate(p, loop, tol):
    """1 inside the loop, 0 on its edge (within tol), -1 outside."""
    n = len(loop)
    for i in range(n):
        if _seg_distance(p, loop[i], loop[(i + 1) % n]) <= tol:
            return 0
    inside = False
    for i in range(n):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % n]
        if (y1 > p[1]) != (y2 > p[1]):
            x_cross = x1 + (p[1] - y1) * (x2 - x1) / (y2 - y1)
            if p[0] < x_cross:
                inside = not inside
    return 1 if inside else -1


def point_in_room(p, boundary, tol=0.0):
    """True when p is inside the outer loop (or on it) and not inside a hole.
    A point on the edge of a hole counts as inside the room."""
    outer, holes = _loops(boundary)
    if outer is None:
        return False
    if _locate(p, outer, tol) < 0:
        return False
    for hole in holes:
        if _locate(p, hole, tol) == 1:
            return False
    return True


def corridor_width(boundary, parallel_tol_deg=5.0, min_overlap_ft=0.5):
    """Estimate the narrowest clear width of a room from its boundary, in feet.

    For each pair of boundary segments that are roughly parallel, face each other (the
    room interior lies between them) and overlap in projection, the distance between them
    is a width. The smallest one is the estimate. A hole (column) gives a width beside it.
    Returns {"width_ft", "at": [x, y], "pairs": n} or None when no pair is found.
    The estimate does not see furniture, columns that are not in the boundary, or door
    swings.
    """
    segs = oriented_segments(boundary)
    sin_tol = math.sin(math.radians(parallel_tol_deg))
    best = None
    pairs = 0
    for i in range(len(segs)):
        a, b = segs[i]
        la = math.hypot(b[0] - a[0], b[1] - a[1])
        if la < EPS:
            continue
        ux, uy = (b[0] - a[0]) / la, (b[1] - a[1]) / la
        nx, ny = -uy, ux  # left normal: the interior side of this segment
        for j in range(i + 1, len(segs)):
            c, d = segs[j]
            lc = math.hypot(d[0] - c[0], d[1] - c[1])
            if lc < EPS:
                continue
            vx, vy = (d[0] - c[0]) / lc, (d[1] - c[1]) / lc
            if ux * vx + uy * vy >= 0 or abs(ux * vy - uy * vx) > sin_tol:
                continue  # not opposite-facing and roughly parallel
            tc = (c[0] - a[0]) * ux + (c[1] - a[1]) * uy
            td = (d[0] - a[0]) * ux + (d[1] - a[1]) * uy
            lo, hi = max(0.0, min(tc, td)), min(la, max(tc, td))
            if hi - lo < min_overlap_ft:
                continue
            px, py = a[0] + ux * (lo + hi) / 2.0, a[1] + uy * (lo + hi) / 2.0
            dist = (px - c[0]) * (-vy) + (py - c[1]) * vx  # distance to the second line, on its interior side
            if dist <= EPS:
                continue
            # the second segment must lie on the interior side of the first
            if ((c[0] + d[0]) / 2.0 - a[0]) * nx + ((c[1] + d[1]) / 2.0 - a[1]) * ny <= EPS:
                continue
            mid = (px + nx * dist / 2.0, py + ny * dist / 2.0)
            if not point_in_room(mid, boundary, 0.01):
                continue  # something else lies between the two segments
            pairs += 1
            if best is None or dist < best["width_ft"]:
                best = {"width_ft": dist, "at": [round(mid[0], 2), round(mid[1], 2)]}
    if best is not None:
        best["pairs"] = pairs
    return best


def rect_in_room(origin, u, s, t0, t1, d0, d1, boundary, tol_ft):
    """Is the rectangle origin + u*t + s*d (t0..t1, d0..d1) inside the room?

    Checks the four corners, sample points about every 0.5 ft along the four edges and the
    center. A point on the boundary within tol_ft counts as inside. Holes are not inside.
    Also fails when a boundary vertex (a column corner, a wall jog) lies inside the
    rectangle. Returns (ok, reason).
    """
    def pt(t, d):
        return (origin[0] + u[0] * t + s[0] * d, origin[1] + u[1] * t + s[1] * d)

    samples = [pt((t0 + t1) / 2.0, (d0 + d1) / 2.0)]
    edges = [((t0, d0), (t1, d0)), ((t1, d0), (t1, d1)), ((t1, d1), (t0, d1)), ((t0, d1), (t0, d0))]
    for (ta, da), (tb, db) in edges:
        length = math.hypot(tb - ta, db - da)
        steps = max(2, int(math.ceil(length / 0.5)))
        for k in range(steps + 1):
            f = k / float(steps)
            samples.append(pt(ta + (tb - ta) * f, da + (db - da) * f))
    for p in samples:
        if not point_in_room(p, boundary, tol_ft):
            return False, "the rectangle leaves the room boundary"
    outer, holes = _loops(boundary)
    for loop in [outer] + holes:
        for v in loop:
            t = (v[0] - origin[0]) * u[0] + (v[1] - origin[1]) * u[1]
            d = (v[0] - origin[0]) * s[0] + (v[1] - origin[1]) * s[1]
            if t0 + tol_ft < t < t1 - tol_ft and d0 + tol_ft < d < d1 - tol_ft:
                return False, "a boundary corner (column or wall jog) lies inside the rectangle"
    return True, ""


def rect_corners(origin, u, s, t0, t1, d0, d1):
    """The four corners (x, y in feet, rounded to 0.001 ft) of the rectangle that
    rect_in_room tests. door_clearance stores them so that a drawing uses the same box."""
    def pt(t, d):
        return [round(origin[0] + u[0] * t + s[0] * d, 3), round(origin[1] + u[1] * t + s[1] * d, 3)]
    return [pt(t0, d0), pt(t1, d0), pt(t1, d1), pt(t0, d1)]


def _rooms_by_id(rooms):
    return dict((str(r.get("id")), r) for r in rooms)


def corridor_widths(rooms, cfg):
    """One row per room whose name matches corridor_name_regex.

    status PASS / FAIL against corridor_min_width_in, or UNKNOWN (no boundary in the read,
    or no pair of facing segments). width_in is the estimate from the boundary only.
    """
    rows = []
    min_in = cfg["corridor_min_width_in"]
    for room in rooms:
        if not _room_matches(room, cfg["corridor_name_regex"]):
            continue
        row = {"room_id": room.get("id"), "number": room.get("number"), "name": room.get("name"),
               "level": room.get("level"), "width_in": None, "at": None,
               "min_in": min_in, "status": "UNKNOWN", "reason": ""}
        boundary = room.get("boundary")
        if not boundary or not boundary.get("outer"):
            row["reason"] = "no boundary in the read"
        else:
            found = corridor_width(boundary, cfg["corridor_parallel_tol_deg"],
                                   cfg["corridor_min_overlap_in"] / 12.0)
            if found is None:
                row["reason"] = "no pair of facing boundary segments"
            else:
                row["width_in"] = round(found["width_ft"] * 12.0, 1)
                row["at"] = found["at"]
                row["status"] = "PASS" if row["width_in"] >= min_in else "FAIL"
        rows.append(row)
    return rows


def _unit(v):
    if not v or len(v) < 2:
        return None
    length = math.hypot(v[0], v[1])
    if length < 1e-6:
        return None
    return (v[0] / length, v[1] / length)


# How far from the door point a wall face can be and still count as this door's wall.
# A face farther away means the door point or the boundary does not match the wall.
MAX_WALL_FACE_FT = 3.0


def _ray_room_entry_ft(loc, direction, boundary, max_ft=MAX_WALL_FACE_FT):
    """Distance from loc along direction to where the ray first enters the room, or None.

    The room boundary is the only wall face in the read, so this entry distance is where
    free floor starts on this side of the door. It is 0 when the door point is already in
    the room or on its boundary. None when the ray does not enter within max_ft.
    """
    crossings = []
    for a, b in oriented_segments(boundary):
        ex, ey = b[0] - a[0], b[1] - a[1]
        denom = direction[0] * ey - direction[1] * ex
        if abs(denom) < EPS:
            continue  # parallel to the ray: no single crossing point
        rel = (a[0] - loc[0], a[1] - loc[1])
        d = (rel[0] * ey - rel[1] * ex) / denom
        t = (rel[0] * direction[1] - rel[1] * direction[0]) / denom
        if -EPS <= d <= max_ft and -EPS <= t <= 1.0 + EPS:
            crossings.append(max(0.0, d))
    marks = [0.0]
    for d in sorted(crossings):
        if d - marks[-1] > 1e-6:
            marks.append(d)
    marks.append(max_ft)
    for i in range(len(marks) - 1):
        mid = (marks[i] + marks[i + 1]) / 2.0
        if mid <= marks[i]:
            continue
        probe = (loc[0] + direction[0] * mid, loc[1] + direction[1] * mid)
        if point_in_room(probe, boundary):
            return marks[i]
    return None


def _side_room(loc, direction, offset_ft, candidates):
    """(room, reason, wall_face_ft): the candidate room on this side of the door.

    wall_face_ft is the distance from the door point to the room boundary along this
    side (see _ray_room_entry_ft), or None when no room was found. The room whose face
    is nearest wins. The old probe point stays as a fallback for a boundary the ray
    cannot enter cleanly (for example a boundary segment along the ray).
    """
    missing = False
    best = None
    for room in candidates:
        if not room.get("boundary"):
            missing = True
            continue
        entry = _ray_room_entry_ft(loc, direction, room["boundary"])
        if entry is not None and (best is None or entry < best[1]):
            best = (room, entry)
    if best is not None:
        return best[0], "", best[1]
    probe = (loc[0] + direction[0] * offset_ft, loc[1] + direction[1] * offset_ft)
    for room in candidates:
        if room.get("boundary") and point_in_room(probe, room["boundary"], 0.05):
            return room, "", None
    if missing:
        return None, "room boundary missing in the read", None
    if not candidates:
        return None, "no from or to room", None
    return None, "no from or to room holds the point on this side", None


def _start_overlaps_wall(loc, latch, direction, t0, t1, d0, depth_ft, boundary, tol_ft):
    """True when the start strip of the box lies in a wall, not in free floor.

    A sample on the start edge counts only when it is outside the boundary but the point
    deeper in the box at the same place across the width is inside: a wall jog or a
    mullion beside the opening, even when the box center starts at the face. A box that
    is simply too wide for the room is outside at both depths and does not count.
    """
    deep = d0 + min(1.0, depth_ft / 2.0)
    length = abs(t1 - t0)
    steps = max(2, int(math.ceil(length / 0.5)))
    for k in range(steps + 1):
        t = t0 + (t1 - t0) * k / float(steps)
        near = (loc[0] + latch[0] * t + direction[0] * d0,
                loc[1] + latch[1] * t + direction[1] * d0)
        if point_in_room(near, boundary, tol_ft):
            continue
        far = (loc[0] + latch[0] * t + direction[0] * deep,
               loc[1] + latch[1] * t + direction[1] * deep)
        if point_in_room(far, boundary, tol_ft):
            return True
    return False


def door_clearance(door, rooms_by_id, cfg):
    """Check the pull-side and push-side clear floor rectangles of one door.

    The pull side is the side the door swings toward. The push side is the other side. Each
    rectangle starts at the wall face. Half the host wall thickness is only a first guess
    for that face: it misses a deep curtain-wall mullion and a thick wall whose thickness
    the read does not carry, and the box then starts inside the wall. So the start moves
    out to the room boundary when the boundary is farther from the door point than half
    the host thickness. It never moves in: a boundary inside the wall (for example at the
    wall center line) must not pull the start into the wall. Each side entry records
    start_from_door_in, start_moved_to_wall_face, and overlaps_wall (the start edge still
    lies outside the boundary, for example at a wall jog beside the opening). The
    rectangle is as wide as the door opening plus the latch
    side extension. FacingOrientation and HandOrientation already include the flips, so the
    flip flags are not used again. The convention (swing toward the facing side, latch
    toward the hand side) is set in the config and must be checked on one door in Revit.
    Result: status PASS, FAIL, UNKNOWN or EXCLUDED, and one entry for each side.
    """
    row = {"id": door.get("id"), "mark": door.get("mark"), "level": door.get("level"),
           "status": "UNKNOWN", "reason": "", "pull": None, "push": None}
    if _has_word(_text(door), cfg["never_accessible_door_words"]):
        row["status"] = "EXCLUDED"
        return row
    loc = door.get("location")
    facing = _unit(door.get("facing"))
    hand = _unit(door.get("hand"))
    if not loc or facing is None or hand is None:
        row["reason"] = "door location, facing or hand orientation missing in the read"
        return row
    # keep only the part of the hand vector along the wall
    dot = hand[0] * facing[0] + hand[1] * facing[1]
    along = _unit((hand[0] - dot * facing[0], hand[1] - dot * facing[1]))
    if along is None:
        row["reason"] = "hand and facing orientation point the same way"
        return row
    width = door.get("width_in")
    if width is None:
        row["reason"] = "door width missing in the read"
        return row
    width_ft = width / 12.0
    thick = door.get("host_width_in")
    half_ft = (thick if thick else cfg["default_wall_thickness_in"]) / 24.0
    tol_ft = cfg["clearance_tolerance_in"] / 12.0
    swing = facing if cfg["door_swing_toward_facing"] else (-facing[0], -facing[1])
    latch = along if cfg["door_latch_toward_hand"] else (-along[0], -along[1])
    sides = (("pull", swing, cfg["pull_side_depth_in"], cfg["pull_side_latch_extension_in"]),
             ("push", (-swing[0], -swing[1]), cfg["push_side_depth_in"],
              cfg["push_side_latch_extension_in"]))
    candidates = [rooms_by_id[str(door.get(k))] for k in ("from_room", "to_room")
                  if door.get(k) is not None and str(door.get(k)) in rooms_by_id]
    results = []
    for name, direction, depth, ext in sides:
        room, why, face_ft = _side_room(loc, direction, half_ft + 0.5, candidates)
        entry = {"status": "UNKNOWN", "reason": why, "room": None,
                 "depth_in": depth, "latch_extension_in": ext}
        if room is not None:
            entry["room"] = room.get("number")
            t0, t1 = -width_ft / 2.0, width_ft / 2.0 + ext / 12.0
            d0 = half_ft if face_ft is None else max(half_ft, face_ft)
            d1 = d0 + depth / 12.0
            ok, reason = rect_in_room(loc, latch, direction, t0, t1, d0, d1,
                                      room["boundary"], tol_ft)
            entry["status"] = "PASS" if ok else "FAIL"
            entry["overlaps_wall"] = _start_overlaps_wall(
                loc, latch, direction, t0, t1, d0, depth / 12.0, room["boundary"], tol_ft)
            if entry["overlaps_wall"]:
                note = "the box still overlaps a wall at its start edge"
                reason = "%s; %s" % (reason, note) if reason else note
            entry["reason"] = reason
            entry["start_from_door_in"] = round(d0 * 12.0, 1)
            entry["start_moved_to_wall_face"] = d0 > half_ft + tol_ft
            entry["corners"] = rect_corners(loc, latch, direction, t0, t1, d0, d1)
        row[name] = entry
        results.append(entry["status"])
    if "FAIL" in results:
        row["status"] = "FAIL"
    elif "UNKNOWN" in results:
        row["status"] = "UNKNOWN"
    else:
        row["status"] = "PASS"
    return row


def clearance_scope(door, rooms_by_id, cfg):
    """Does the door belong to the clearance scope set by the room-name patterns?

    Returns "in", "out" or None (no pattern is set, so the scope is not limited).
    The names are those of the From Room and the To Room of the door.
    A door is "out" when any of its rooms matches clearance_exclude_room_regex.
    With clearance_include_room_regex, the door is "in" only when at least one of its rooms
    matches it. A door with no room name on any side (for example to the outside) stays "in",
    because it can be an entrance. Names are matched without regard to case.
    """
    include = cfg.get("clearance_include_room_regex")
    exclude = cfg.get("clearance_exclude_room_regex")
    if include is None and exclude is None:
        return None
    names = []
    for key in ("from_room", "to_room"):
        room = rooms_by_id.get(str(door.get(key))) if door.get(key) is not None else None
        if room is not None:
            names.append(room.get("name") or "")
    if exclude is not None and any(re.search(exclude, n, re.I) for n in names):
        return "out"
    if include is not None and names and not any(re.search(include, n, re.I) for n in names):
        return "out"
    return "in"


def door_clearances(doors, rooms, cfg):
    by_id = _rooms_by_id(rooms)
    rows = [door_clearance(d, by_id, cfg) for d in doors]
    for door, row in zip(doors, rows):
        row["scope"] = clearance_scope(door, by_id, cfg)
    return rows


def _touching(doors):
    """room key -> list of doors that open into or out of the room."""
    index = {}
    for d in doors:
        for side in ("from_room", "to_room"):
            key = d.get(side)
            if key is not None:
                index.setdefault(str(key), []).append(d)
    return index


def _room_matches(room, pattern):
    if pattern is None:
        return True
    return re.search(pattern, room.get("name") or "", re.I) is not None


def rooms_without_accessible_door(rooms, doors, cfg, targets=None):
    """Rooms that have no door with status PASS.

    Reason NO_DOOR: no door touches the room (an open space, or a door is missing).
    Reason ONLY_FAILING: doors touch the room, but none passes. The row lists them.
    """
    index = _touching(doors)
    rows = []
    for room in rooms:
        if not _room_matches(room, targets):
            continue
        touching = index.get(str(room.get("id")), [])
        if not touching:
            rows.append({"room_id": room.get("id"), "number": room.get("number"),
                         "name": room.get("name"), "reason": "NO_DOOR", "doors": []})
            continue
        if any(door_status(d, cfg) == "PASS" for d in touching):
            continue
        rows.append({"room_id": room.get("id"), "number": room.get("number"),
                     "name": room.get("name"), "reason": "ONLY_FAILING",
                     "doors": [{"mark": d.get("mark"), "status": door_status(d, cfg)}
                               for d in touching]})
    return rows


def find_room(rooms, token, what="room"):
    """Match a token to one room: id, number, or "<token>@<level>" to name the level.

    With "@level", the name of the room also matches (case does not matter). Raises
    InputError on no match or many.
    """
    label = str(token).strip()
    token = label
    pool = rooms
    if "@" in token:
        token, level = token.rsplit("@", 1)
        token, level = token.strip(), level.strip()
        pool = [r for r in rooms if r.get("level") == level]
    hits = [r for r in pool if str(r.get("id")) == token]
    if not hits:
        hits = [r for r in pool if str(r.get("number")) == token]
    if not hits and "@" in label:
        hits = [r for r in pool if (r.get("name") or "").strip().lower() == token.lower()]
    if len(hits) != 1:
        raise InputError("%s %r matches %d rooms in the levels you read" % (what, label, len(hits)))
    return hits[0]


def resolve_starts(rooms, tokens):
    """Match each token to one room by id or number. Raise on no match or many."""
    return [str(find_room(rooms, token, "start room")["id"]) for token in tokens]


def _door_label(d):
    return d.get("mark") or ("id %s" % d.get("id"))


# ---------------------------------------------------------------------------
# Lifts and ramps as route edges
# ---------------------------------------------------------------------------

def parse_link(spec):
    """'<room A>@<level A>=<room B>@<level B>' -> (ref A, ref B)."""
    parts = str(spec).split("=")
    if len(parts) != 2 or "@" not in parts[0] or "@" not in parts[1]:
        raise InputError('link %r must look like "<room A>@<level A>=<room B>@<level B>"' % spec)
    return parts[0].strip(), parts[1].strip()


def slope_text(slope):
    if slope is None:
        return "-"
    if slope <= 0:
        return "level"
    return "1:%.1f" % (1.0 / slope)


def ramp_status(slope, cfg):
    """PASS, FAIL or UNKNOWN (no slope) against ramp_max_slope."""
    if slope is None:
        return "PASS" if cfg["unknown_slope_passes"] else "UNKNOWN"
    return "PASS" if slope <= cfg["ramp_max_slope"] + 1e-9 else "FAIL"


def _lift_rooms(rooms, cfg):
    return [r for r in rooms if _room_matches(r, cfg["lift_room_regex"])]


def lift_suggestions(rooms, cfg):
    """Lift rooms with the same number or the same name on different levels.

    Returns one row per pair: a, b (room dicts), level names, and why they match. They are
    suggestions. The route uses them only when auto_link_lifts is true.
    """
    lifts = _lift_rooms(rooms, cfg)
    rows = []
    for i in range(len(lifts)):
        for j in range(i + 1, len(lifts)):
            a, b = lifts[i], lifts[j]
            if a.get("level") == b.get("level"):
                continue
            same_number = bool(a.get("number")) and a.get("number") == b.get("number")
            same_name = bool(a.get("name")) and a.get("name") == b.get("name")
            if not (same_number or same_name):
                continue
            rows.append({"a": a.get("id"), "b": b.get("id"),
                         "label": "lift %s (%s) / %s (%s)" % (a.get("number") or a.get("name"),
                                                             a.get("level"), b.get("number") or b.get("name"),
                                                             b.get("level")),
                         "match": "number" if same_number else "name"})
    return rows


def _end_room(point, rooms, level_names, tol_ft=0.05):
    """The room on one of the named levels that holds the point, or None."""
    if not point:
        return None
    for room in rooms:
        if level_names and room.get("level") not in level_names:
            continue
        if room.get("boundary") and point_in_room((point[0], point[1]), room["boundary"], tol_ft):
            return room
    return None


def ramp_rows(data, rooms, cfg, level=None):
    """One row per ramp read, with the two rooms that hold its ends in plan.

    A ramp joins the room at its low end and the room at its high end. The end rooms come
    from the room boundaries. A ramp of a linked model (source "link") has host levels and host
    coordinates, so it joins host rooms the same way. source is "host" or "link". status is the slope check: PASS, FAIL or UNKNOWN (no slope).
    joined is True when two different rooms were found.
    """
    names = level_set(level)
    rows = []
    for ramp in data.get("ramps") or []:
        levels = [l for l in (ramp.get("low_level"), ramp.get("high_level"), ramp.get("level")) if l]
        if names and not [l for l in levels if l in names]:
            continue
        slope = ramp.get("slope")
        row = {"id": ramp.get("id"), "name": ramp.get("name"),
               "source": ramp.get("source") or "host", "link": ramp.get("link"),
               "low_level": ramp.get("low_level") or ramp.get("level"),
               "high_level": ramp.get("high_level") or ramp.get("low_level") or ramp.get("level"),
               "slope": slope, "max_slope_inv_setting": ramp.get("max_slope_inv"),
               "status": ramp_status(slope, cfg), "joined": False,
               "low_room": None, "high_room": None, "reason": ""}
        ends = ramp.get("ends") or []
        if len(ends) != 2:
            row["reason"] = "no end points in the read"
        else:
            low = _end_room(ends[0], rooms, [row["low_level"]] if row["low_level"] else None)
            high = _end_room(ends[1], rooms, [row["high_level"]] if row["high_level"] else None)
            if low is None or high is None:
                row["reason"] = "no room (with a boundary, on the read levels) holds %s" % (
                    "the low end" if low is None else "the high end")
            elif low is high:
                row["reason"] = "both ends are in the same room"
            else:
                row["joined"] = True
                row["low_room"], row["high_room"] = low.get("number"), high.get("number")
                row["low_room_id"], row["high_room_id"] = low.get("id"), high.get("id")
        rows.append(row)
    return rows


def _ramp_source_text(row):
    """host, or link <tag> for a ramp of a linked model."""
    if row.get("source") == "link":
        return "link %s" % row["link"] if row.get("link") else "link"
    return "host"


def build_links(rooms, ramps, cfg, user_links=None):
    """Lift, ramp and user edges for the route graph.

    Each link: kind (lift, ramp, link), label, a and b (room ids), status (PASS, FAIL or
    UNKNOWN) and source. Returns (links, suggestions). A user link passes. A lift
    that the name match finds is a suggestion; it is a link only with auto_link_lifts.
    A ramp row becomes a link when both end rooms were found.
    """
    links = []
    specs = [(s, None, "link", "command line") for s in (user_links or [])]
    for item in cfg.get("extra_links") or []:
        if isinstance(item, dict) and item.get("from") and item.get("to"):
            specs.append(("%s=%s" % (item["from"], item["to"]), item.get("slope"),
                          item.get("kind") or "link", "config"))
        else:
            raise InputError("each extra_links item needs from and to")
    for spec, slope, kind, source in specs:
        ref_a, ref_b = parse_link(spec)
        a, b = find_room(rooms, ref_a), find_room(rooms, ref_b)
        if kind not in ("lift", "ramp", "link"):
            raise InputError("extra link kind %r must be lift, ramp or link" % kind)
        status = ramp_status(slope, cfg) if kind == "ramp" else "PASS"
        links.append({"kind": kind, "a": str(a["id"]), "b": str(b["id"]), "status": status,
                      "slope": slope, "source": source,
                      "label": "%s %s / %s (%s)" % (kind, a.get("number") or a.get("name"),
                                                    b.get("number") or b.get("name"), source)})
    suggestions = lift_suggestions(rooms, cfg)
    for row in suggestions:
        row["used"] = bool(cfg["auto_link_lifts"])
        if row["used"]:
            links.append({"kind": "lift", "a": str(row["a"]), "b": str(row["b"]), "status": "PASS",
                          "slope": None, "source": "name match", "label": row["label"]})
    for row in ramps:
        if row["joined"]:
            links.append({"kind": "ramp", "a": str(row["low_room_id"]), "b": str(row["high_room_id"]),
                          "status": row["status"], "slope": row["slope"], "source": "model (%s)" % _ramp_source_text(row),
                          "label": "ramp %s (%s to %s, slope %s, %s)" % (
                              row.get("name") or row.get("id"), row["low_level"], row["high_level"],
                              slope_text(row["slope"]), _ramp_source_text(row))})
    return links, suggestions


def _graph(rooms, doors, cfg, strict, links=None):
    """Edges between rooms. strict: only PASS doors and links. Not strict: every
    non-excluded door and every link, with a cost of 1 for one that does not pass and 0 for
    one that passes. Each edge item is {"kind": "door"|"lift"|"ramp"|"link", ...}."""
    known = set(str(r["id"]) for r in rooms)
    edges = {}

    def add(a, b, ok, item):
        if strict and not ok:
            return
        cost = 0 if ok else 1
        edges.setdefault(a, []).append((b, cost, item))
        edges.setdefault(b, []).append((a, cost, item))

    for d in doors:
        a, b = d.get("from_room"), d.get("to_room")
        if a is None or b is None:
            continue
        a, b = str(a), str(b)
        if a not in known or b not in known or a == b:
            continue
        status = door_status(d, cfg)
        if status == "EXCLUDED":
            continue
        add(a, b, status == "PASS", {"kind": "door", "door": d, "label": _door_label(d),
                                     "status": status})
    for link in links or []:
        a, b = link["a"], link["b"]
        if a not in known or b not in known or a == b:
            continue
        add(a, b, link["status"] == "PASS", {"kind": link["kind"], "label": link["label"],
                                             "status": link["status"]})
    return edges


def _search(edges, starts):
    """Cheapest route from the start rooms (Dijkstra). A door or link that does not pass
    costs 1; one that passes costs 0. Ties go to fewer hops, then to the room that was
    found first. Returns room -> (cost, hops, previous room, edge item)."""
    best = {}
    heap = []
    for order, s in enumerate(starts):
        best[s] = (0, 0, None, None)
        heapq.heappush(heap, (0, 0, order, s))
    counter = len(starts)
    while heap:
        cost, hops, _, node = heapq.heappop(heap)
        if best[node][:2] != (cost, hops):
            continue
        for nxt, w, item in edges.get(node, []):
            new = (cost + w, hops + 1)
            if nxt not in best or new < best[nxt][:2]:
                best[nxt] = (new[0], new[1], node, item)
                counter += 1
                heapq.heappush(heap, (new[0], new[1], counter, nxt))
    return best


def _path(best, target):
    rooms, items = [], []
    node = target
    while node is not None:
        rooms.append(node)
        prev, item = best[node][2], best[node][3]
        if item is not None:
            items.append(item)
        node = prev
    rooms.reverse()
    items.reverse()
    return rooms, items


def routes(rooms, doors, cfg, start_keys, targets=None, links=None):
    """Route from the start rooms to each target room.

    status REACHABLE: a route exists through doors and links that pass (path lists room
    numbers; doors lists door marks; links lists each lift or ramp used).
    status BLOCKED: a route exists only through a door or link that does not pass. doors
    and links list those.
    status NO_ROUTE: no chain of doors and links joins the room to a start room.
    """
    by_key = dict((str(r["id"]), r) for r in rooms)
    strict = _search(_graph(rooms, doors, cfg, True, links), start_keys)
    loose = _search(_graph(rooms, doors, cfg, False, links), start_keys)
    rows = []
    for room in rooms:
        key = str(room["id"])
        if key in start_keys or not _room_matches(room, targets):
            continue
        row = {"room_id": room.get("id"), "number": room.get("number"), "name": room.get("name"),
               "level": room.get("level")}
        if key in strict:
            path_rooms, items = _path(strict, key)
            steps = []
            for i, item in enumerate(items):
                steps.append({"kind": item["kind"], "label": item["label"],
                              "door_id": item["door"].get("id") if item["kind"] == "door" else None,
                              "from_room_id": by_key[path_rooms[i]].get("id"),
                              "to_room_id": by_key[path_rooms[i + 1]].get("id")})
            row.update(status="REACHABLE", hops=len(items), steps=steps,
                       path_ids=[by_key[k].get("id") for k in path_rooms],
                       path=[by_key[k].get("number") for k in path_rooms],
                       doors=[i["label"] for i in items if i["kind"] == "door"],
                       links=[i["label"] for i in items if i["kind"] != "door"])
        elif key in loose:
            _, items = _path(loose, key)
            bad = [i for i in items if i["status"] != "PASS"]
            row.update(status="BLOCKED", hops=len(items), path=[],
                       doors=[i["label"] for i in bad if i["kind"] == "door"],
                       links=[i["label"] for i in bad if i["kind"] != "door"])
        else:
            row.update(status="NO_ROUTE", hops=None, path=[], doors=[], links=[])
        rows.append(row)
    return rows


def run_checks(data, cfg, level=None, start_tokens=None, targets=None, user_links=None):
    """All checks. level: one name, a list of names, or None for every level in the read."""
    names = level_set(level)
    rooms = rooms_on_level(data, level)
    doors = doors_on_level(data, level)
    shown = None
    if names:
        shown = level if isinstance(level, str) else ", ".join(sorted(names))
    result = {"level": shown, "levels": sorted(names) if names else None,
              "rooms": len(rooms), "doors": len(doors),
              "door_widths": door_widths(doors, cfg),
              "rooms_without_accessible_door": rooms_without_accessible_door(rooms, doors, cfg, targets),
              "corridors": corridor_widths(rooms, cfg),
              "door_clearances": door_clearances(doors, rooms, cfg),
              "ramps": ramp_rows(data, rooms, cfg, level),
              "links_skipped": data.get("links_skipped")}
    links, suggestions = build_links(rooms, result["ramps"], cfg, user_links)
    result["lift_suggestions"] = suggestions
    result["links"] = [{"kind": l["kind"], "label": l["label"], "status": l["status"],
                        "source": l["source"]} for l in links]
    result["routes"] = None
    result["start"] = None
    if start_tokens:
        start_keys = resolve_starts(rooms, start_tokens)
        result["start"] = start_keys
        result["routes"] = routes(rooms, doors, cfg, start_keys, targets, links)
    return result


def _cell(value):
    return "-" if value is None or value == "" else str(value).replace("|", "/")


def _table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for row in rows:
        lines.append("| " + " | ".join(_cell(c) for c in row) + " |")
    return lines


def format_report(result, cfg):
    out = []
    out.append("# Accessibility checks (not a code review)")
    out.append("")
    if cfg.get("confirmed_by_user"):
        out.append("Thresholds: confirmed by the user. Code basis: %s" % (cfg.get("code_basis") or "(not written)"))
    else:
        out.append("**Thresholds are EXAMPLE VALUES. The user has not confirmed them against the code that applies to the project.**")
    out.append("- Minimum door clear width: %s in. Width deduction: %s in. Double door: active leaf share %s."
               % (cfg["min_door_clear_width_in"], cfg["door_width_deduction_in"], cfg["double_door_active_leaf_share"]))
    out.append("- Corridor minimum width: %s in (rooms named like /%s/). Ramp maximum slope: %s (%s)."
               % (cfg["corridor_min_width_in"], cfg["corridor_name_regex"], cfg["ramp_max_slope"],
                  slope_text(cfg["ramp_max_slope"])))
    out.append("- Door clear floor, pull side: %s in deep, %s in latch side extension. Push side: %s in deep, %s in latch side extension."
               % (cfg["pull_side_depth_in"], cfg["pull_side_latch_extension_in"],
                  cfg["push_side_depth_in"], cfg["push_side_latch_extension_in"]))
    out.append("- Level: %s. Rooms: %d. Doors: %d." % (result["level"] or "all in the read", result["rooms"], result["doors"]))
    out.append("")
    widths = result["door_widths"]
    flagged = [w for w in widths if w["status"] != "PASS"]
    out.append("## 1. Door clear width (%d of %d doors need attention)" % (len(flagged), len(widths)))
    out.append("")
    if flagged:
        out.extend(_table(["Door", "Mark", "Family / type", "Width in", "Clear in", "Status"],
                          [[w["id"], w["mark"], "%s / %s" % (w["family"], w["type"]),
                            w["width_in"], w["clear_in"], w["status"]] for w in flagged]))
    else:
        out.append("All doors pass the example threshold.")
    out.append("")
    nodoor = result["rooms_without_accessible_door"]
    out.append("## 2. Rooms with no accessible door (%d)" % len(nodoor))
    out.append("")
    if nodoor:
        out.extend(_table(["Room", "Name", "Reason", "Doors"],
                          [[r["number"], r["name"], r["reason"],
                            ", ".join("%s %s" % (d["mark"] or "-", d["status"]) for d in r["doors"])]
                           for r in nodoor]))
    else:
        out.append("Every room has at least one door that passes.")
    out.append("")
    if result["routes"] is None:
        out.append("## 3. Route from the entrance")
        out.append("")
        out.append("Skipped: no start room given (--start).")
    else:
        bad = [r for r in result["routes"] if r["status"] != "REACHABLE"]
        out.append("## 3. Route from the entrance (%d of %d rooms not reached)" % (len(bad), len(result["routes"])))
        out.append("")
        out.extend(_table(["Room", "Name", "Level", "Status", "Doors", "Lifts / ramps", "Path (room numbers)"],
                          [[r["number"], r["name"], r.get("level"), r["status"], ", ".join(r["doors"]),
                            "; ".join(r.get("links") or []),
                            " > ".join(str(p) for p in r["path"])] for r in result["routes"]]))
    out.append("")
    corridors = result["corridors"]
    bad = [c for c in corridors if c["status"] != "PASS"]
    out.append("## 4. Corridor width, estimated from the room boundary (%d of %d rooms need attention)"
               % (len(bad), len(corridors)))
    out.append("")
    if corridors:
        out.extend(_table(["Room", "Name", "Level", "Estimated width in", "Minimum in", "Status", "Note"],
                          [[c["number"], c["name"], c.get("level"), c["width_in"], c["min_in"], c["status"],
                            c["reason"]] for c in corridors]))
    else:
        out.append("No room name matches /%s/." % cfg["corridor_name_regex"])
    out.append("")
    out.append("The width is the smallest distance between two facing boundary segments. Furniture, columns that are not in the boundary, and door swings into the corridor are not counted.")
    out.append("")
    clear = result["door_clearances"]
    flagged = [c for c in clear if c["status"] not in ("PASS", "EXCLUDED")]
    out.append("## 5. Door maneuvering clearance (%d of %d doors need attention)" % (len(flagged), len(clear)))
    out.append("")
    if flagged:
        rows = []
        for c in flagged:
            if c.get("pull") is None:
                rows.append([c["mark"] or c["id"], "-", "-", "-", c["status"], c["reason"]])
                continue
            for side in ("pull", "push"):
                s = c[side]
                if s["status"] != "PASS":
                    rows.append([c["mark"] or c["id"], side, s["room"],
                                 "%s x +%s" % (s["depth_in"], s["latch_extension_in"]),
                                 s["status"], s["reason"]])
        out.extend(_table(["Door", "Side", "Room", "Depth x latch ext. in", "Status", "Note"], rows))
    else:
        out.append("Every door has its clear floor rectangles inside the room boundary.")
    out.append("")
    sides = [c[side] for c in clear for side in ("pull", "push") if c.get(side)]
    moved = [s for s in sides if s.get("start_moved_to_wall_face")]
    overlap = [s for s in sides if s.get("overlaps_wall")]
    if moved or overlap:
        out.append("Box starts: %d box(es) start at the room boundary, farther from the door "
                   "than half the host wall thickness (a deep wall or a curtain-wall mullion). "
                   "%d box(es) still overlap a wall at the start edge. Check those boxes in "
                   "the preview and in the dry run." % (len(moved), len(overlap)))
        out.append("")
    out.append("Each box starts at the wall face: at the room boundary when the boundary is farther from the door than half the host wall thickness, and never closer. The boundary is a stand-in for the face. When the boundary itself sits inside a mullion, the check cannot see the overlap. Check one curtain-wall door in the model.")
    out.append("")
    out.append("The check does not see furniture, other door swings, or hardware. Which side a door swings to, and which side is the latch side, come from the config (door_swing_toward_facing, door_latch_toward_hand). Check one door in the model before you trust the table.")
    out.append("")
    out.append("## 6. Lifts and ramps")
    out.append("")
    links = result["links"]
    if links:
        out.extend(_table(["Edge in the route graph", "Source", "Status"],
                          [[l["label"], l["source"], l["status"]] for l in links]))
    else:
        out.append("No lift or ramp edge is in the route graph.")
    out.append("")
    ramps = result["ramps"]
    if ramps:
        out.extend(_table(["Ramp", "Source", "Levels", "Slope", "Status", "Rooms joined", "Note"],
                          [[r["name"] or r["id"], _ramp_source_text(r),
                            "%s > %s" % (r["low_level"], r["high_level"]),
                            slope_text(r["slope"]), r["status"],
                            "%s > %s" % (r["low_room"], r["high_room"]) if r["joined"] else "-", r["reason"]]
                           for r in ramps]))
        out.append("")
    skipped = result.get("links_skipped")
    if skipped and skipped.get("count"):
        out.append("Linked models that are not loaded were skipped (%d): instance ids %s. Their ramps are not in the table. "
                   "Load them and read again, or add the ramp with --link." % (
                       skipped["count"], ", ".join(str(i) for i in skipped.get("ids") or [])))
        out.append("")
    sug = result["lift_suggestions"]
    if sug:
        used = "used in the route" if cfg["auto_link_lifts"] else "NOT used in the route (auto_link_lifts is false)"
        out.append("Suggested lift links, %s:" % used)
        for s in sug:
            out.append("- %s (same %s)" % (s["label"], s["match"]))
        out.append("To use one, add it with --link or in extra_links, or set auto_link_lifts to true.")
        out.append("")
    out.append("Limits: the width is the nominal width minus the example deduction. Furniture, thresholds, door hardware, "
               "lift size, landings, stairs and turning space are not checked. A room with NO_DOOR can be an open space. "
               "A lift or ramp that the model does not show is not in the route unless you add it. "
               "Check each result in the model.")
    out.append("")
    out.append(DISCLAIMER)
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Accessibility checks on a read_accessibility.py result.")
    parser.add_argument("read_json")
    parser.add_argument("--config", default=None)
    parser.add_argument("--level", action="append", default=None,
                        help="level name; repeat for several levels")
    parser.add_argument("--start", default=None, help="entrance room number or id, comma separated")
    parser.add_argument("--targets", default=None, help="regex on room names to check")
    parser.add_argument("--link", action="append", default=None,
                        help="lift or ramp the model cannot show: ROOM_A@LEVEL_A=ROOM_B@LEVEL_B; repeat")
    parser.add_argument("--json", action="store_true", help="print JSON instead of the table")
    args = parser.parse_args(argv)
    try:
        data = load_json(args.read_json)
        if isinstance(data, dict) and isinstance(data.get("payload"), str):
            data = json.loads(data["payload"])  # the run envelope result
        if not isinstance(data, dict) or "doors" not in data or "rooms" not in data:
            raise InputError("the read file needs rooms and doors")
        cfg = load_config(args.config)
        starts = [t for t in (args.start or "").split(",") if t.strip()]
        level = args.level
        if level and len(level) == 1:
            level = level[0]
        result = run_checks(data, cfg, level, starts, args.targets, args.link)
    except (InputError, ValueError, IOError, OSError) as err:
        sys.stderr.write("accessibility_checks: %s\n" % err)
        return 2
    if args.json:
        result["disclaimer"] = DISCLAIMER
        print(json.dumps(result, indent=1))
    else:
        print(format_report(result, cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
