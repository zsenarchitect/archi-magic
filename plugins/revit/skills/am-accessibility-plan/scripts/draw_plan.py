# -*- coding: utf-8 -*-
"""am-accessibility-plan: plan, preview and verify the accessibility drawing step.

Pure Python 3, standard library only. No Revit needed. This is NOT a code review.
Every line style, symbol, text type and size comes from the user's choices file.

Commands:
  plan    read.json + checks.json + choices.json -> draw plan JSON and a table of counts
  svg     draw plan + read.json -> an SVG picture of the plan, to look at before Revit changes
  verify  draw plan + run records -> compares the dry run, the real run and a fresh read-back
          with the plan (every key drawn once, counts match, nothing else changed)

Usage:
  python draw_plan.py plan --read read.json --checks checks.json --choices choices.json --out plan.json
  python draw_plan.py svg --plan plan.json --read read.json --out plan.svg
  python draw_plan.py verify --plan plan.json --dry-run dry.json --run run.json --fresh fresh.json
        [--decision committed|discarded]

checks.json is the output of: accessibility_checks.py read.json ... --start <room> --json

choices.json (every name must exist in the model; this skill never creates one):
  plan_view_id            id of the plan view of the pilot level
  level                   level name of that plan view
  parts                   any of "route", "clearance", "symbols", "legend"
  route_line_style        line style name for route lines        (part route)
  clearance_line_style    line style name for clearance boxes    (part clearance)
  draw_fail_boxes         optional, default false. false: only boxes that fit (PASS) are drawn. A box
                          that does not fit (FAIL) is not drawn; it goes into "skipped" (the report
                          lists it). true: FAIL boxes are drawn too, in their own line style
  clearance_fail_line_style  line style for FAIL boxes. Needed when draw_fail_boxes is true, and it
                          must differ from clearance_line_style
  clearance_sides         optional, default ["pull", "push"]
  clearance_doors         optional, "route" (default: doors on a drawn route and the
                          entrance doors), "all" (every door with a PASS or FAIL box) or
                          "rooms" (doors that the checks marked scope "in" by the room-name
                          patterns clearance_include_room_regex and clearance_exclude_room_regex
                          of the thresholds copy)
  entrance_doors          optional list of door ids or marks that the user confirmed as the
                          accessible entrances. [] means "confirmed: no entrance". Each door must
                          exist on the level, touch a start room and pass the width check. A door
                          that is not an automatic candidate gets a warning in the plan. Without
                          this choice the plan holds the candidates for the preview, has
                          "entrance_confirmed": false, and the apply script refuses to draw
  symbol_family, symbol_type   the annotation symbol                (part symbols)
  symbol_room_regex       optional; also put a symbol in each reachable room whose name matches
  legend_view_id          id of an existing legend or drafting view   (part legend)
  legend_text_type        text note type name for the legend       (part legend)
  legend_text             optional {"route", "clear", "clear_pass", "clear_fail", "symbol"}
  legend_row_height_in, legend_sample_length_in, legend_gap_in, legend_box_height_in
                          optional, in paper inches (the apply script scales them by the
                          legend view scale). Defaults 0.5, 1.0, 0.25, 0.3

Items: every item has a stable key and a style name.
  route:<room a>-<room b>:1    route_line      polyline, room point - door - room point
  route:entry:<door id>:1      route_line      entrance door to the start room (confirmed list)
  clear:<door id>:pull|push    clearance_box   four corners from accessibility_checks
  symbol:door:<id>             symbol          at an entrance door that passes
  symbol:room:<id>             symbol          in a reachable room that matches the regex
  legend:<kind>                legend_entry    a sample (line, box or symbol) and a text note
The plan also holds "entrance_candidates" (id, mark, inside room, width status), "entrance_doors"
(the doors used), "entrance_confirmed" (true only when choices has entrance_doors) and "warnings".
A clearance box starts at the wall face (the checks move the start out to the room boundary
when half the host wall thickness falls inside a deep wall or a curtain-wall mullion). The
plan warns how many drawn boxes moved that way, and names each drawn box that still overlaps
a wall at its start edge ("overlaps_wall" on the item). Report those boxes in the dry run.
verify returns them again as "wall_overlap_boxes".
Geometry is in model feet (x, y). The apply script adds the z of the plan view.
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import accessibility_checks as chk  # noqa: E402

PARTS = ("route", "clearance", "symbols", "legend")
DEFAULT_LEGEND_TEXT = {
    "route": "Accessible route",
    "clear": "Clear floor space at door",
    "clear_pass": "Clear floor space at door",
    "clear_fail": "Clear floor space at door (does not fit)",
    "symbol": "Accessible entrance or room",
}
LAYOUT_DEFAULTS = {"legend_row_height_in": 0.5, "legend_sample_length_in": 1.0,
                   "legend_gap_in": 0.25, "legend_box_height_in": 0.3}
TOL_FT = 0.005
MIN_SEGMENT_FT = 0.02


class DrawError(ValueError):
    pass


# ---------------------------------------------------------------------------
# Input
# ---------------------------------------------------------------------------

def load_json(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if isinstance(data, dict) and isinstance(data.get("payload"), str):
        data = json.loads(data["payload"])
    return data


def _need(choices, key, why):
    value = choices.get(key)
    if value in (None, "", []):
        raise DrawError("choices: %s is needed (%s)" % (key, why))
    return value


def normalize_choices(raw):
    if not isinstance(raw, dict):
        raise DrawError("choices must be a JSON object")
    c = dict(raw)
    view_id = _need(c, "plan_view_id", "the plan view of the pilot level")
    try:
        c["plan_view_id"] = int(view_id)
    except (TypeError, ValueError):
        raise DrawError("choices: plan_view_id must be a number")
    _need(c, "level", "the level name of that plan view")
    parts = c.get("parts")
    if not isinstance(parts, list) or not parts:
        raise DrawError("choices: parts must list at least one of %s" % ", ".join(PARTS))
    for p in parts:
        if p not in PARTS:
            raise DrawError("choices: unknown part %r" % (p,))
    c["parts"] = [p for p in PARTS if p in parts]
    if "route" in parts:
        _need(c, "route_line_style", "line style for route lines")
    if "clearance" in parts:
        _need(c, "clearance_line_style", "line style for clearance boxes")
    if "symbols" in parts:
        _need(c, "symbol_family", "annotation symbol family")
        _need(c, "symbol_type", "annotation symbol type")
    if "legend" in parts:
        c["legend_view_id"] = int(_need(c, "legend_view_id", "an existing legend or drafting view"))
        _need(c, "legend_text_type", "text note type name")
    if c.get("draw_fail_boxes") not in (None, True, False):
        raise DrawError("choices: draw_fail_boxes is true or false")
    c["draw_fail_boxes"] = c.get("draw_fail_boxes") is True
    if "clearance" in parts and c["draw_fail_boxes"]:
        fail_style = _need(c, "clearance_fail_line_style",
                           "draw_fail_boxes is true, so FAIL boxes need their own line style")
        if fail_style == c["clearance_line_style"]:
            raise DrawError("choices: clearance_fail_line_style must differ from clearance_line_style, "
                            "so that a box that does not fit is not mistaken for one that fits")
    doors_raw = c.get("entrance_doors")
    if doors_raw is not None:
        if not isinstance(doors_raw, list) or any(
                isinstance(t, bool) or not isinstance(t, (str, int)) or str(t).strip() == "" for t in doors_raw):
            raise DrawError("choices: entrance_doors is a list of door ids or marks ([] means no entrance)")
        c["entrance_doors"] = [str(t).strip() for t in doors_raw]
    c["clearance_sides"] = c.get("clearance_sides") or ["pull", "push"]
    for s in c["clearance_sides"]:
        if s not in ("pull", "push"):
            raise DrawError("choices: clearance_sides holds pull or push, not %r" % (s,))
    c["clearance_doors"] = c.get("clearance_doors") or "route"
    if c["clearance_doors"] not in ("route", "all", "rooms"):
        raise DrawError("choices: clearance_doors is route, all or rooms")
    for key, default in LAYOUT_DEFAULTS.items():
        value = c.get(key, default)
        if not isinstance(value, (int, float)) or value <= 0:
            raise DrawError("choices: %s must be a positive number (paper inches)" % key)
        c[key] = float(value)
    return c


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def _centroid(loop):
    area, cx, cy = 0.0, 0.0, 0.0
    for i in range(len(loop)):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % len(loop)]
        cross = x1 * y2 - x2 * y1
        area += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(area) < 1e-9:
        return None
    return (cx / (3.0 * area), cy / (3.0 * area))


def room_point(room):
    """A point inside the room for the route and the symbol, or None without a boundary.

    The centroid when it lies in the room. Otherwise the grid point inside the room that is
    closest to the centroid."""
    boundary = room.get("boundary")
    outer, _ = chk._loops(boundary)
    if outer is None:
        return None
    center = _centroid(outer)
    if center is not None and chk.point_in_room(center, boundary):
        return [round(center[0], 3), round(center[1], 3)]
    xs = [p[0] for p in outer]
    ys = [p[1] for p in outer]
    best, best_d = None, None
    steps = 40
    for i in range(steps + 1):
        for j in range(steps + 1):
            p = (min(xs) + (max(xs) - min(xs)) * i / float(steps),
                 min(ys) + (max(ys) - min(ys)) * j / float(steps))
            if chk.point_in_room(p, boundary):
                ref = center or p
                d = (p[0] - ref[0]) ** 2 + (p[1] - ref[1]) ** 2
                if best is None or d < best_d:
                    best, best_d = p, d
    return None if best is None else [round(best[0], 3), round(best[1], 3)]


def _dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _clean_points(points):
    out = []
    for p in points:
        if p is None:
            continue
        if out and _dist(out[-1], p) < MIN_SEGMENT_FT:
            continue
        out.append([float(p[0]), float(p[1])])
    return out


# ---------------------------------------------------------------------------
# The plan
# ---------------------------------------------------------------------------

def expected_elements(item):
    """How many Revit elements one item makes."""
    kind = item["kind"]
    if kind == "route_line":
        return len(item["points"]) - 1
    if kind == "clearance_box":
        return 4
    if kind == "symbol":
        return 1
    sample = item["sample"]["type"]
    return (4 if sample == "box" else 1) + 1


def plan_digest(plan):
    body = dict((k, v) for k, v in plan.items() if k != "plan_sha256")
    text = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _route_items(rooms, doors, checks, choices, entrances, skipped):
    """Route lines. Returns (items, ids of doors on a drawn route)."""
    routes = checks.get("routes")
    if routes is None:
        raise DrawError("checks.json has no routes. Run accessibility_checks.py with --start and --json.")
    points = {}

    def rp(room_key):
        if room_key not in points:
            points[room_key] = room_point(rooms[room_key])
        return points[room_key]

    hops, order, door_ids = {}, [], set()
    for row in routes:
        if row.get("status") != "REACHABLE" or str(row.get("room_id")) not in rooms:
            continue
        steps = row.get("steps")
        if steps is None:
            raise DrawError("checks.json has no route steps. Run the current accessibility_checks.py again.")
        label = "route to room %s" % row.get("number")
        bad = None
        pending = []
        for step in steps:
            a, b = str(step["from_room_id"]), str(step["to_room_id"])
            if step.get("kind") != "door":
                bad = "uses a %s" % step.get("kind")
            elif a not in rooms or b not in rooms:
                bad = "leaves the pilot level"
            elif str(step.get("door_id")) not in doors or not doors[str(step["door_id"])].get("location"):
                bad = "has a door with no location in the read"
            if bad:
                break
            pending.append((a, b, str(step["door_id"])))
        if bad:
            skipped.append({"what": label, "reason": "the route %s" % bad})
            continue
        for a, b, door_id in pending:
            key = "route:%s-%s:1" % tuple(sorted((a, b), key=str))
            if key not in hops:
                hops[key] = (a, b, door_id)
                order.append(key)
            door_ids.add(door_id)
    items = []
    for key in order:
        a, b, door_id = hops[key]
        pts = _clean_points([rp(a), doors[door_id]["location"], rp(b)])
        if len(pts) < 2:
            skipped.append({"what": key, "reason": "fewer than two usable points"})
            continue
        items.append({"key": key, "kind": "route_line", "part": "route", "style": choices["route_line_style"],
                      "points": pts, "door_id": door_id})
    # the entrance doors: from the outside into the start room
    for door_id, inside in entrances["doors"]:
        door = doors[door_id]
        pts = _clean_points([door.get("location"), rp(inside) if inside in rooms else None])
        door_ids.add(door_id)
        if len(pts) < 2:
            skipped.append({"what": "route:entry:%s:1" % door_id, "reason": "no start room point or door location"})
            continue
        items.append({"key": "route:entry:%s:1" % door_id, "kind": "route_line", "part": "route",
                      "style": choices["route_line_style"], "points": pts, "door_id": door_id})
    return items, door_ids


def _entrance_doors(doors, checks):
    """Ids of doors that join a start room to the outside (no room on the other side) and pass."""
    start = set(str(k) for k in checks.get("start") or [])
    passing = set(str(r.get("id")) for r in checks.get("door_widths") or [] if r.get("status") == "PASS")
    found = []
    for door_id, door in doors.items():
        a, b = door.get("from_room"), door.get("to_room")
        if (a is None) == (b is None):
            continue
        inside = str(b if a is None else a)
        if inside in start and door_id in passing and door.get("location"):
            found.append(door_id)
    return found


def _inside_room(door, start):
    """The start room that a door touches (the side that is in the start list), or None."""
    for key in (door.get("from_room"), door.get("to_room")):
        if key is not None and str(key) in start:
            return str(key)
    return None


def _entrance_plan(rooms, doors, checks, choices):
    """The entrance candidates, the doors to draw, and whether the user confirmed them.

    Candidates are the doors that join a start room to the outside and pass the width check.
    Without choices["entrance_doors"] the candidates are used for the preview only (unconfirmed)."""
    start = [str(k) for k in checks.get("start") or []]
    widths = dict((str(r.get("id")), r.get("status")) for r in checks.get("door_widths") or [])
    found = sorted(_entrance_doors(doors, checks), key=str)

    def label(door_id):
        return doors[door_id].get("mark") or door_id

    def candidate_row(door_id, inside):
        room = rooms.get(inside) or {}
        return {"id": door_id, "mark": doors[door_id].get("mark"), "inside_room_id": inside,
                "inside_room": ("%s %s" % (room.get("number") or "", room.get("name") or "")).strip(),
                "width_status": widths.get(door_id)}
    candidates = [candidate_row(d, _inside_room(doors[d], start)) for d in found]
    wanted = choices.get("entrance_doors")
    if wanted is None:
        return {"candidates": candidates, "doors": [(c["id"], c["inside_room_id"]) for c in candidates],
                "confirmed": False, "warnings": []}
    chosen, warnings = [], []
    for token in wanted:
        if token in doors:
            door_id = token
        else:
            hits = [k for k, d in doors.items() if str(d.get("mark")) == token]
            if len(hits) > 1:
                raise DrawError("entrance_doors: the mark %s matches %d doors (%s). Use door ids."
                                % (token, len(hits), ", ".join(sorted(hits))))
            if not hits:
                raise DrawError("entrance_doors: no door with id or mark %s on level %r"
                                % (token, choices["level"]))
            door_id = hits[0]
        if door_id in [c[0] for c in chosen]:
            continue
        door = doors[door_id]
        inside = _inside_room(door, start)
        if inside is None:
            raise DrawError("entrance_doors: door %s (%s) does not touch a start room" % (door_id, label(door_id)))
        if widths.get(door_id) != "PASS":
            raise DrawError("entrance_doors: door %s (%s) does not pass the width check (%s), so it cannot "
                            "be an accessible entrance" % (door_id, label(door_id), widths.get(door_id) or "no result"))
        if not door.get("location"):
            raise DrawError("entrance_doors: door %s (%s) has no location in the read" % (door_id, label(door_id)))
        if door_id not in found:
            warnings.append("Door %s (%s) is not an automatic entrance candidate (it does not join a start "
                            "room to the outside). It is drawn because the user confirmed it."
                            % (door_id, label(door_id)))
        chosen.append((door_id, inside))
    return {"candidates": candidates, "doors": sorted(chosen, key=lambda c: c[0]), "confirmed": True,
            "warnings": warnings}


def _clearance_items(doors, checks, choices, route_door_ids, skipped, warnings):
    rows = checks.get("door_clearances")
    if rows is None:
        raise DrawError("checks.json has no door_clearances.")
    items = []
    moved = 0
    for row in rows:
        door_id = str(row.get("id"))
        if door_id not in doors:
            continue
        if choices["clearance_doors"] == "route" and door_id not in route_door_ids:
            continue
        if choices["clearance_doors"] == "rooms" and row.get("scope") != "in":
            if row.get("scope") is None:
                raise DrawError("clearance_doors is rooms, but the checks have no room-name scope. "
                                "Set clearance_include_room_regex or clearance_exclude_room_regex "
                                "in the thresholds copy and run the checks again.")
            continue
        for side in choices["clearance_sides"]:
            entry = row.get(side)
            key = "clear:%s:%s" % (door_id, side)
            if not entry or not entry.get("corners") or entry.get("status") not in ("PASS", "FAIL"):
                why = row.get("reason") or (entry or {}).get("reason") or row.get("status") or "no box"
                skipped.append({"what": key, "reason": "no box to draw: %s" % why})
                continue
            fail = entry["status"] == "FAIL"
            style = choices["clearance_line_style"]
            if fail and not choices["draw_fail_boxes"]:
                reason = "FAIL; draw_fail_boxes is false (the report lists it)"
                if entry.get("overlaps_wall"):
                    reason += "; the box still overlaps a wall at its start edge"
                skipped.append({"what": key, "reason": reason})
                continue
            if fail:
                style = choices["clearance_fail_line_style"]
            if entry.get("start_moved_to_wall_face"):
                moved += 1
            item = {"key": key, "kind": "clearance_box", "part": "clearance", "style": style,
                    "door_id": door_id, "door_mark": row.get("mark"), "side": side,
                    "status": entry["status"], "loop": [list(p) for p in entry["corners"]]}
            if entry.get("overlaps_wall"):
                item["overlaps_wall"] = True
                warnings.append("Box %s (door %s, %s side) still overlaps a wall at its start "
                                "edge. Check it in the preview. Report it in the dry run."
                                % (key, row.get("mark") or door_id, side))
            items.append(item)
    if moved:
        warnings.append("%d clearance box(es) start at the room boundary, farther from the "
                        "door than half the host wall thickness (a deep wall or a curtain-wall "
                        "mullion). Half the host thickness alone would start them inside the "
                        "wall. Check one such box in the preview." % moved)
    return items


def _symbol_items(rooms, doors, checks, choices, entrances, skipped):
    items = []
    base = {"kind": "symbol", "part": "symbols", "family": choices["symbol_family"],
            "type": choices["symbol_type"]}
    for door_id, _inside in entrances["doors"]:
        item = dict(base, key="symbol:door:%s" % door_id, host="door", host_id=door_id,
                    at=[float(v) for v in doors[door_id]["location"]],
                    style="%s : %s" % (choices["symbol_family"], choices["symbol_type"]))
        items.append(item)
    pattern = choices.get("symbol_room_regex")
    if pattern:
        for row in checks.get("routes") or []:
            room = rooms.get(str(row.get("room_id")))
            if room is None or row.get("status") != "REACHABLE":
                continue
            if not re.search(pattern, room.get("name") or "", re.I):
                continue
            pt = room_point(room)
            key = "symbol:room:%s" % room.get("id")
            if pt is None:
                skipped.append({"what": key, "reason": "room has no boundary in the read"})
                continue
            items.append(dict(base, key=key, host="room", host_id=str(room.get("id")), at=pt,
                              style="%s : %s" % (choices["symbol_family"], choices["symbol_type"])))
    return items


def _legend_items(drawn, choices):
    texts = dict(DEFAULT_LEGEND_TEXT)
    texts.update(choices.get("legend_text") or {})
    entries = []
    if any(i["kind"] == "route_line" for i in drawn):
        entries.append(("route", {"type": "line", "style": choices["route_line_style"]}))
    boxes = [i for i in drawn if i["kind"] == "clearance_box"]
    if boxes:
        pass_style = choices["clearance_line_style"]
        if any(b["status"] == "FAIL" for b in boxes):
            if any(b["status"] == "PASS" for b in boxes):
                entries.append(("clear_pass", {"type": "box", "style": pass_style}))
            entries.append(("clear_fail", {"type": "box", "style": choices["clearance_fail_line_style"]}))
        else:
            entries.append(("clear", {"type": "box", "style": pass_style}))
    if any(i["kind"] == "symbol" for i in drawn):
        entries.append(("symbol", {"type": "symbol", "family": choices["symbol_family"],
                                   "symbol_type": choices["symbol_type"]}))
    items = []
    row_h, length = choices["legend_row_height_in"], choices["legend_sample_length_in"]
    for index, (kind, sample) in enumerate(entries):
        y = -index * row_h
        items.append({"key": "legend:%s" % kind, "kind": "legend_entry", "part": "legend",
                      "style": sample.get("style") or "%s : %s" % (sample["family"], sample["symbol_type"]),
                      "sample": sample, "text": texts[kind], "text_type": choices["legend_text_type"],
                      "row": index, "view_id": choices["legend_view_id"],
                      "sample_from_in": [0.0, y], "sample_to_in": [length, y],
                      "box_height_in": choices["legend_box_height_in"],
                      "text_at_in": [length + choices["legend_gap_in"], y]})
    return items


def build_plan(read, checks, choices):
    """The draw plan: items with stable keys, geometry in model feet, and style names."""
    choices = normalize_choices(choices)
    level = choices["level"]
    levels = checks.get("levels") or ([checks["level"]] if checks.get("level") else None)
    if levels and level not in levels:
        raise DrawError("the checks ran on %s, not on level %r" % (", ".join(levels), level))
    rooms = dict((str(r.get("id")), r) for r in read.get("rooms") or [] if r.get("level") == level)
    doors = dict((str(d.get("id")), d) for d in read.get("doors") or [] if d.get("level") == level)
    if not rooms:
        raise DrawError("the read has no rooms on level %r" % level)
    skipped, items, route_doors, warnings = [], [], set(), []
    entrances = _entrance_plan(rooms, doors, checks, choices)
    parts = choices["parts"]
    if "route" in parts or "clearance" in parts or "symbols" in parts:
        routes, route_doors = ([], set())
        if "route" in parts or choices["clearance_doors"] == "route" and "clearance" in parts:
            routes, route_doors = _route_items(rooms, doors, checks, choices, entrances, skipped)
        if "route" in parts:
            items.extend(routes)
    if "clearance" in parts:
        items.extend(_clearance_items(doors, checks, choices, route_doors, skipped, warnings))
    if "symbols" in parts:
        items.extend(_symbol_items(rooms, doors, checks, choices, entrances, skipped))
    if "legend" in parts:
        legend = _legend_items(items, choices)
        if not legend:
            skipped.append({"what": "legend", "reason": "no other part is drawn, so there is nothing to explain"})
        items.extend(legend)
    keys = [i["key"] for i in items]
    if len(keys) != len(set(keys)):
        raise DrawError("two items share a key")
    plan = {"kind": "accessibility-draw-plan", "version": 1, "document": read.get("document"),
            "level": level, "view": {"id": choices["plan_view_id"], "level": level},
            "legend_view": {"id": choices["legend_view_id"]} if "legend" in parts else None,
            "styles": {"route_line": choices.get("route_line_style"),
                       "clearance_line": choices.get("clearance_line_style"),
                       "clearance_fail_line": (choices.get("clearance_fail_line_style")
                                               if choices["draw_fail_boxes"] else None),
                       "symbol_family": choices.get("symbol_family"),
                       "symbol_type": choices.get("symbol_type"),
                       "legend_text_type": choices.get("legend_text_type")},
            "parts": parts, "draw_fail_boxes": choices["draw_fail_boxes"], "items": items, "skipped": skipped,
            "entrance_candidates": [dict((k, v) for k, v in c.items() if k != "inside_room_id")
                                    for c in entrances["candidates"]],
            "entrance_doors": [d for d, _ in entrances["doors"]] if entrances["confirmed"] else None,
            "entrance_confirmed": entrances["confirmed"],
            "warnings": entrances["warnings"] + warnings,
            "counts": counts(items), "disclaimer": chk.DISCLAIMER}
    plan["plan_sha256"] = plan_digest(plan)
    return plan


def counts(items):
    out = {}
    for i in items:
        row = out.setdefault(i["kind"], {"items": 0, "elements": 0})
        row["items"] += 1
        row["elements"] += expected_elements(i)
    return out


def format_counts(plan):
    lines = ["| Kind | Items | Revit elements |", "|---|---|---|"]
    total_i = total_e = 0
    for kind in sorted(plan["counts"]):
        row = plan["counts"][kind]
        lines.append("| %s | %d | %d |" % (kind, row["items"], row["elements"]))
        total_i += row["items"]
        total_e += row["elements"]
    lines.append("| total | %d | %d |" % (total_i, total_e))
    for s in plan["skipped"]:
        lines.append("Skipped: %s - %s" % (s["what"], s["reason"]))
    for w in plan.get("warnings") or []:
        lines.append("Warning: %s" % w)
    note = entrance_message(plan)
    if note:
        lines.append(note)
    return "\n".join(lines)


def entrance_message(plan):
    """Text that asks the user to confirm the entrance doors, or None when nothing is needed."""
    if plan.get("entrance_confirmed") or not (set(plan.get("parts") or []) & {"route", "symbols"}):
        return None
    rows = plan.get("entrance_candidates") or []
    out = ["ENTRANCE DOORS ARE NOT CONFIRMED. The apply script will not draw until the user confirms them."]
    if rows:
        out.append("The plan shows these candidates (doors from the outside into a start room):")
        for r in rows:
            out.append("  - door %s (mark %s), inside room %s, width %s"
                       % (r["id"], r.get("mark"), r.get("inside_room"), r.get("width_status")))
    else:
        out.append("The plan found no entrance candidate.")
    out.append('To confirm, write "entrance_doors" in choices.json: a list of door ids or marks, for example '
               '["%s"]. Use [] for no entrance. Then run the plan again.' % (rows[0]["id"] if rows else "<door id>"))
    return "\n".join(out)


# ---------------------------------------------------------------------------
# SVG preview
# ---------------------------------------------------------------------------

def _esc(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _nice_length(span):
    target = span / 5.0
    for step in (1, 2, 5, 10, 20, 50, 100, 200, 500):
        if step >= target:
            return float(step)
    return 1000.0


def render_svg(plan, read, width_px=900):
    """An SVG picture of the plan. Room boundaries gray; route lines, clearance boxes (PASS solid,
    FAIL dashed red), symbol points and a scale bar. y is flipped so that north is up."""
    level = plan["level"]
    rooms = [r for r in read.get("rooms") or [] if r.get("level") == level]
    pts = []
    for r in rooms:
        outer, _ = chk._loops(r.get("boundary"))
        if outer:
            pts.extend(outer)
    for it in plan["items"]:
        for key in ("points", "loop"):
            pts.extend(it.get(key) or [])
        if it.get("at"):
            pts.append(it["at"])
    if not pts:
        raise DrawError("nothing to draw: no room boundary and no item")
    minx, maxx = min(p[0] for p in pts), max(p[0] for p in pts)
    miny, maxy = min(p[1] for p in pts), max(p[1] for p in pts)
    pad = max(maxx - minx, maxy - miny) * 0.05 + 1.0
    minx, miny, maxx, maxy = minx - pad, miny - pad, maxx + pad, maxy + pad
    span = max(maxx - minx, 1.0)
    scale = width_px / span
    height_px = (maxy - miny) * scale
    legend_w = 260
    total_w = width_px + legend_w

    def X(x):
        return round((x - minx) * scale, 2)

    def Y(y):
        return round((maxy - y) * scale, 2)

    def poly(points, closed):
        text = " ".join("%s,%s" % (X(p[0]), Y(p[1])) for p in points)
        return ("polygon" if closed else "polyline"), text

    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" '
           'font-family="sans-serif" font-size="11">' % (total_w, height_px + 40, total_w, height_px + 40),
           '<rect width="100%" height="100%" fill="white"/>',
           '<g id="rooms">']
    for r in rooms:
        outer, holes = chk._loops(r.get("boundary"))
        if not outer:
            continue
        for loop in [outer] + holes:
            tag, text = poly(loop, True)
            out.append('<%s points="%s" fill="none" stroke="#9a9a9a" stroke-width="1.5" '
                       'data-room="%s"/>' % (tag, text, _esc(r.get("number"))))
        c = _centroid(outer)
        if c:
            out.append('<text x="%s" y="%s" fill="#9a9a9a" text-anchor="middle">%s</text>'
                       % (X(c[0]), Y(c[1]) - 4, _esc(r.get("number"))))
    out.append("</g>")
    out.append('<g id="clearance">')
    for it in plan["items"]:
        if it["kind"] != "clearance_box":
            continue
        tag, text = poly(it["loop"], True)
        if it["status"] == "FAIL":
            style = 'stroke="#c0392b" stroke-width="2" stroke-dasharray="6,3"'
        else:
            style = 'stroke="#1e8449" stroke-width="1.5"'
        out.append('<%s points="%s" fill="none" %s data-key="%s" data-status="%s"/>'
                   % (tag, text, style, _esc(it["key"]), it["status"]))
    out.append("</g>")
    out.append('<g id="routes">')
    for it in plan["items"]:
        if it["kind"] != "route_line":
            continue
        tag, text = poly(it["points"], False)
        out.append('<%s points="%s" fill="none" stroke="#1f4e9c" stroke-width="3" '
                   'stroke-dasharray="10,4" data-key="%s"/>' % (tag, text, _esc(it["key"])))
    out.append("</g>")
    out.append('<g id="symbols">')
    for it in plan["items"]:
        if it["kind"] != "symbol":
            continue
        x, y = X(it["at"][0]), Y(it["at"][1])
        out.append('<circle cx="%s" cy="%s" r="7" fill="#fff" stroke="#1f4e9c" stroke-width="2" '
                   'data-key="%s"/><text x="%s" y="%s" text-anchor="middle" fill="#1f4e9c">A</text>'
                   % (x, y, _esc(it["key"]), x, y + 4))
    out.append("</g>")
    bar = _nice_length(span)
    bx, by = 10, height_px + 25
    out.append('<g id="scalebar"><line x1="%s" y1="%s" x2="%s" y2="%s" stroke="black" stroke-width="3"/>'
               '<text x="%s" y="%s">%g ft</text></g>' % (bx, by, bx + bar * scale, by, bx + bar * scale + 6,
                                                         by + 4, bar))
    lx, ly = width_px + 15, 25
    out.append('<g id="legend"><text x="%d" y="%d" font-weight="bold">%s</text>' % (lx, ly, _esc(
        "Level %s - preview (not a code review)" % level)[:44]))
    shown = set(i["kind"] for i in plan["items"])
    status = set(i.get("status") for i in plan["items"] if i["kind"] == "clearance_box")
    rows = [r for r in (("#1f4e9c", "route", "Route line"), ("#1e8449", "pass", "Clear floor space (fits)"),
                        ("#c0392b", "fail", "Clear floor space (does not fit)"), ("#9a9a9a", "room", "Room boundary"))
            if (r[1] != "route" or "route_line" in shown) and (r[1] != "pass" or "PASS" in status)
            and (r[1] != "fail" or "FAIL" in status)]
    for n, (color, _, label) in enumerate(rows):
        yy = ly + 25 + n * 20
        dash = ' stroke-dasharray="6,3"' if color in ("#c0392b",) else ""
        out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="%s" stroke-width="2"%s/><text x="%d" y="%d">%s</text>'
                   % (lx, yy, lx + 30, yy, color, dash, lx + 38, yy + 4, label))
    out.append('<text x="%d" y="%d">A = symbol point</text>' % (lx, ly + 25 + len(rows) * 20 + 4))
    for n, kind in enumerate(sorted(plan["counts"])):
        out.append('<text x="%d" y="%d">%s: %d</text>' % (lx, ly + 140 + n * 16, kind,
                                                          plan["counts"][kind]["items"]))
    out.append("</g></svg>")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# Verify (the run-record checks follow am-safe-change sheet_creation_preview.checked_run)
# ---------------------------------------------------------------------------

MAX_BYTES = 4 * 1024 * 1024


def checked_run(record, outcome, mode):
    """Check a full get_run record (not the run_modify response, issue #387)."""
    expected = "rejected" if outcome == "discarded" else "ok"
    exit_code = record.get("exit_code")
    if (record.get("decision") != outcome or record.get("status") != expected
            or record.get("mode") != mode or record.get("result_truncated") is not False
            or type(exit_code) is not int or exit_code != 0
            or (mode != "modify" and record.get("approval") is not None)
            or (outcome == "discarded" and record.get("approval") != "user")
            or (outcome == "committed" and record.get("approval") not in ("user", "auto"))
            or any(record.get(f) for f in ("error", "failures", "dialogs", "blocked", "warnings",
                                          "unclosed_documents"))):
        raise DrawError("the full pyRevit record does not establish the required outcome (%s, %s)"
                        % (outcome, mode))
    changes = record.get("changes")
    if not isinstance(changes, dict) or changes.get("other_documents") or any(
            type(changes.get(k)) is not int for k in ("added_count", "modified_count", "deleted_count")):
        raise DrawError("the runtime change scope could not be verified")
    return changes


def read_payload(record, field):
    result = record.get("result")
    if not isinstance(result, dict) or result.get("status") != "ok":
        raise DrawError("Revit did not return a successful result")
    payload = result.get(field)
    if not isinstance(payload, str) or len(payload) > MAX_BYTES:
        raise DrawError("the result has no %s text, or it is too large" % field)
    return json.loads(payload)


def _ids(values):
    return sorted(str(v) for v in values)


def check_receipt(plan, receipt):
    """Every plan key drawn once, nothing else, counts match. Returns {key: [ids]}."""
    if receipt.get("kind") != "accessibility-draw-receipt":
        raise DrawError("not a draw receipt")
    if receipt.get("plan_sha256") != plan.get("plan_sha256") or receipt.get("document") != plan.get("document"):
        raise DrawError("the receipt does not belong to this plan")
    rows = receipt.get("created")
    if not isinstance(rows, list):
        raise DrawError("the receipt has no created list")
    by_key, seen_ids = {}, set()
    for row in rows:
        key = row.get("key")
        if key in by_key:
            raise DrawError("the receipt draws key %s twice" % key)
        by_key[key] = row
        for i in row.get("ids") or []:
            if str(i) in seen_ids:
                raise DrawError("element %s is listed twice in the receipt" % i)
            seen_ids.add(str(i))
    planned = dict((i["key"], i) for i in plan["items"])
    missing = sorted(set(planned) - set(by_key))
    extra = sorted(set(by_key) - set(planned))
    if missing:
        raise DrawError("the receipt misses key(s): %s" % ", ".join(missing))
    if extra:
        raise DrawError("the receipt has key(s) that are not in the plan: %s" % ", ".join(extra))
    for key, item in planned.items():
        if len(by_key[key].get("ids") or []) != expected_elements(item):
            raise DrawError("key %s: %d element(s) drawn, the plan expects %d"
                            % (key, len(by_key[key].get("ids") or []), expected_elements(item)))
    return dict((k, [str(i) for i in v["ids"]]) for k, v in by_key.items())


def _expected_rows(item, plan, legend_scale):
    """The elements one item must make: class, view, style, geometry (frame xy or uv)."""
    view = plan["view"]["id"]
    rows = []
    if item["kind"] == "route_line":
        for a, b in zip(item["points"], item["points"][1:]):
            rows.append({"class": "DetailCurve", "view_id": view, "style": item["style"],
                         "frame": "xy", "pts": [a, b]})
    elif item["kind"] == "clearance_box":
        loop = item["loop"]
        for i in range(4):
            rows.append({"class": "DetailCurve", "view_id": view, "style": item["style"],
                         "frame": "xy", "pts": [loop[i], loop[(i + 1) % 4]]})
    elif item["kind"] == "symbol":
        rows.append({"class": "FamilyInstance", "view_id": view, "style": item["style"],
                     "frame": "xy", "pts": [item["at"]]})
    else:
        view_id = item["view_id"]
        k = legend_scale / 12.0

        def uv(p):
            return [p[0] * k, p[1] * k]
        a, b, s = item["sample_from_in"], item["sample_to_in"], item["sample"]
        if s["type"] == "line":
            rows.append({"class": "DetailCurve", "view_id": view_id, "style": s["style"],
                         "frame": "uv", "pts": [uv(a), uv(b)]})
        elif s["type"] == "box":
            h = item["box_height_in"] / 2.0
            c = [[a[0], a[1] + h], [b[0], b[1] + h], [b[0], b[1] - h], [a[0], a[1] - h]]
            for i in range(4):
                rows.append({"class": "DetailCurve", "view_id": view_id, "style": s["style"],
                             "frame": "uv", "pts": [uv(c[i]), uv(c[(i + 1) % 4])]})
        else:
            mid = [(a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0]
            rows.append({"class": "FamilyInstance", "view_id": view_id, "style": item["style"],
                         "frame": "uv", "pts": [uv(mid)]})
        rows.append({"class": "TextNote", "view_id": view_id, "style": item["text_type"], "frame": "uv",
                     "pts": [uv(item["text_at_in"])], "text": item["text"]})
    return rows


def _close(a, b):
    return abs(a[0] - b[0]) <= TOL_FT and abs(a[1] - b[1]) <= TOL_FT


def _match(expected, actual):
    if expected["class"] != actual.get("class") or str(expected["view_id"]) != str(actual.get("view_id")):
        return False
    if expected["style"] != actual.get("style"):
        return False
    if expected.get("text") is not None and expected["text"] != actual.get("text"):
        return False
    got = actual.get("xy") if expected["frame"] == "xy" else actual.get("uv")
    if not got or len(got) != len(expected["pts"]):
        return False
    if len(got) == 2:  # a line: the order of the end points does not matter
        e0, e1 = expected["pts"]
        return ((_close(e0, got[0]) and _close(e1, got[1])) or (_close(e0, got[1]) and _close(e1, got[0])))
    return all(_close(e, g) for e, g in zip(expected["pts"], got))


def check_readback(plan, ids_by_key, readback, outcome, legend_scale):
    """Compare a fresh read-back with the plan. For a discard, nothing may remain."""
    if readback.get("kind") != "accessibility-draw-readback":
        raise DrawError("not a read-back file")
    rows = dict((str(r.get("id")), r) for r in readback.get("rows") or [])
    if outcome == "discarded":
        left = [i for i, r in rows.items() if r.get("exists")]
        if left:
            raise DrawError("after Discard, %d drawn element(s) still exist: %s"
                            % (len(left), ", ".join(sorted(left)[:5])))
        return 0
    checked = 0
    for item in plan["items"]:
        ids = ids_by_key[item["key"]]
        actual = []
        for i in ids:
            row = rows.get(i)
            if row is None or not row.get("exists"):
                raise DrawError("key %s: element %s is not in the model" % (item["key"], i))
            if row.get("key") not in (None, item["key"]):
                raise DrawError("key %s: element %s carries the key %s" % (item["key"], i, row.get("key")))
            actual.append(row)
        wanted = _expected_rows(item, plan, legend_scale)
        for exp in wanted:
            hit = next((a for a in actual if _match(exp, a)), None)
            if hit is None:
                raise DrawError("key %s: no drawn element matches the plan (%s, style %s)"
                                % (item["key"], exp["class"], exp["style"]))
            actual.remove(hit)
            checked += 1
        if actual:
            raise DrawError("key %s: %d drawn element(s) are not in the plan" % (item["key"], len(actual)))
    return checked


def verify_outcome(plan, dry, run, fresh, outcome="committed"):
    """Dry run (rolled back), real run (committed or discarded) and a fresh read-back vs the plan."""
    if outcome not in ("committed", "discarded"):
        raise DrawError("decision must be committed or discarded")
    if plan.get("kind") != "accessibility-draw-plan" or not plan.get("items"):
        raise DrawError("not a draw plan with items")
    if plan.get("plan_sha256") != plan_digest(plan):
        raise DrawError("the plan changed after it was written (digest differs)")
    run_ids = [str(r.get("run_id")) for r in (dry, run, fresh)]
    if len(set(run_ids)) != 3 or "None" in run_ids:
        raise DrawError("use three distinct Revit runs: dry run, real run, fresh read")
    dry_changes = checked_run(dry, "rolled_back", "dry_run")
    real_changes = checked_run(run, outcome, "modify")
    checked_run(fresh, "rolled_back", "query")
    dry_receipt = read_payload(dry, "receipt_json")
    receipt = read_payload(run, "receipt_json")
    dry_ids = check_receipt(plan, dry_receipt)
    ids_by_key = check_receipt(plan, receipt)
    if dict((k, len(v)) for k, v in dry_ids.items()) != dict((k, len(v)) for k, v in ids_by_key.items()):
        raise DrawError("the dry run and the real run drew different element counts")
    all_ids = [i for v in ids_by_key.values() for i in v]
    all_dry_ids = [i for v in dry_ids.values() for i in v]
    activated = _ids(receipt.get("activated") or [])
    # Live finding (Revit 2026): a rolled-back run uses up element ids, so the real run gets other
    # ids than the dry run. Each run is compared with its own receipt. Revit also lists the view
    # that owns new detail lines as "modified": the plan view and the legend view are allowed.
    view_ids = set([str(plan["view"]["id"])] + [str(i["view_id"]) for i in plan["items"] if i.get("view_id")])
    for name, changes, expected_ids in (("dry run", dry_changes, all_dry_ids), ("real run", real_changes, all_ids)):
        added = [str(r["id"]) if isinstance(r, dict) else str(r) for r in changes.get("added") or []]
        legacy = changes.get("added_ids")
        if legacy is not None:
            added = [str(x) for x in legacy]
        if changes["added_count"] != len(added) or _ids(added) != _ids(expected_ids):
            raise DrawError("%s: the added elements differ from the receipt (%d added, %d in the receipt)"
                            % (name, changes["added_count"], len(expected_ids)))
        modified = changes.get("modified_ids")
        if modified is None:
            modified = [str(r["id"]) if isinstance(r, dict) else str(r) for r in changes.get("modified") or []]
        modified = [str(m) for m in modified]
        others = [m for m in modified if m not in view_ids]
        if changes["modified_count"] != len(modified) or _ids(others) != activated:
            raise DrawError("%s: an existing element was modified (%d modified, %d expected)"
                            % (name, len(others), len(activated)))
        if changes["deleted_count"] or changes.get("deleted") or changes.get("deleted_ids"):
            raise DrawError("%s: an element was deleted" % name)
    fresh_data = read_payload(fresh, "verification_json")
    checked = check_readback(plan, ids_by_key, fresh_data, outcome, float(receipt.get("legend_scale") or 0))
    return {"keys": len(ids_by_key), "elements": len(all_ids), "checked": checked,
            "outcome": outcome, "plan_sha256": plan["plan_sha256"],
            "wall_overlap_boxes": [i["key"] for i in plan["items"] if i.get("overlaps_wall")]}


# ---------------------------------------------------------------------------
# Match existing hand-drawn clearance boxes (pure part; the line read needs Revit)
# ---------------------------------------------------------------------------

def boxes_from_segments(segments, tol_ft=0.02):
    """Group straight line segments into closed 4-sided boxes.

    segments: [[[x1, y1], [x2, y2]], ...] in feet (the detail lines of one line style).
    Returns a list of boxes, each a list of 4 corner points. Groups that do not form a
    closed four-corner loop are ignored.
    """
    pts, parent = [], []

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def node(p):
        for i, q in enumerate(pts):
            if _dist(p, q) <= tol_ft:
                return i
        pts.append([float(p[0]), float(p[1])])
        parent.append(len(pts) - 1)
        return len(pts) - 1

    edges = []
    for a, b in segments:
        i, j = node(a), node(b)
        if i != j:
            edges.append((i, j))
            parent[find(i)] = find(j)
    groups = {}
    for i, j in edges:
        groups.setdefault(find(i), []).append((i, j))
    boxes = []
    for edge_list in groups.values():
        nodes = set(n for e in edge_list for n in e)
        degree = dict((n, 0) for n in nodes)
        for i, j in edge_list:
            degree[i] += 1
            degree[j] += 1
        if len(edge_list) != 4 or len(nodes) != 4 or any(d != 2 for d in degree.values()):
            continue
        order = [edge_list[0][0], edge_list[0][1]]
        rest = list(edge_list[1:])
        while rest and len(order) < 4:
            for e in rest:
                if order[-1] in e:
                    order.append(e[1] if e[0] == order[-1] else e[0])
                    rest.remove(e)
                    break
            else:
                break
        if len(order) != 4:
            continue
        corners = [pts[n] for n in order]
        right = True
        for k in range(4):
            a, b, c = corners[k], corners[(k + 1) % 4], corners[(k + 2) % 4]
            dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1])
            if abs(dot) > 0.02 * _dist(a, b) * _dist(b, c):
                right = False
        if right:
            boxes.append(corners)
    return boxes


def _round_half(value):
    return round(value * 2.0) / 2.0


def _mode(values):
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if counts else None


def derive_box_sizes(boxes, doors, cfg=None, max_door_dist_ft=10.0):
    """Derive the clearance box sizes from boxes that were drawn by hand.

    boxes: corner lists from boxes_from_segments. doors: door rows of the read (location,
    facing, hand, width_in, host_width_in). Each box goes to the nearest door within
    max_door_dist_ft. Its depth is measured along the door facing, its width along the hand
    direction. Latch extension = box width minus door width. The deeper box of a door is the
    pull side. A door with only one box counts as pull when its box is 54 in deep or more
    (the midpoint of 60 and 48), else as push. Doors whose family or type name holds a word of
    double_door_name_words (cfg) are left out, because they have no latch extension.
    Returns {"pull_side_depth_in", "pull_side_latch_extension_in", "push_side_depth_in",
    "push_side_latch_extension_in", "boxes_used", "boxes_unmatched", "doors_used"}; a value is
    None when no box gave it. Values are rounded to 0.5 in; the most common value wins.
    """
    words = [w.lower() for w in ((cfg or {}).get("double_door_name_words") or [])]
    usable = []
    for d in doors:
        if not d.get("location") or chk._unit(d.get("facing")) is None or d.get("width_in") is None:
            continue
        text = chk._text(d)
        if words and any(w in text for w in words):
            continue
        usable.append(d)
    per_door, unmatched = {}, 0
    for box in boxes:
        cx = sum(p[0] for p in box) / 4.0
        cy = sum(p[1] for p in box) / 4.0
        best, best_d = None, None
        for d in usable:
            dist = _dist((cx, cy), d["location"])
            if dist <= max_door_dist_ft and (best is None or dist < best_d):
                best, best_d = d, dist
        if best is None:
            unmatched += 1
            continue
        facing = chk._unit(best["facing"])
        hand = chk._unit(best.get("hand"))
        if hand is None:
            unmatched += 1
            continue
        dot = hand[0] * facing[0] + hand[1] * facing[1]
        along = chk._unit((hand[0] - dot * facing[0], hand[1] - dot * facing[1]))
        if along is None:
            unmatched += 1
            continue
        loc = best["location"]
        depth_ax = [(p[0] - loc[0]) * facing[0] + (p[1] - loc[1]) * facing[1] for p in box]
        width_ax = [(p[0] - loc[0]) * along[0] + (p[1] - loc[1]) * along[1] for p in box]
        depth_in = (max(depth_ax) - min(depth_ax)) * 12.0
        width_in = (max(width_ax) - min(width_ax)) * 12.0
        per_door.setdefault(str(best.get("id")), []).append(
            {"depth": depth_in, "ext": width_in - float(best["width_in"]), "side": 1 if sum(depth_ax) > 0 else -1})
    pulls, pushes, pull_ext, push_ext, used = [], [], [], [], 0
    for entries in per_door.values():
        entries.sort(key=lambda e: -e["depth"])
        if len(entries) == 1:
            kinds_ = [("pull" if entries[0]["depth"] >= 54.0 else "push")]
        else:
            kinds_ = ["pull"] + ["push"] * (len(entries) - 1)
        for e, kind in zip(entries, kinds_):
            used += 1
            ext = max(0.0, _round_half(e["ext"]))
            (pulls if kind == "pull" else pushes).append(_round_half(e["depth"]))
            (pull_ext if kind == "pull" else push_ext).append(ext)
    return {"pull_side_depth_in": _mode(pulls), "pull_side_latch_extension_in": _mode(pull_ext),
            "push_side_depth_in": _mode(pushes), "push_side_latch_extension_in": _mode(push_ext),
            "boxes_used": used, "boxes_unmatched": unmatched, "doors_used": len(per_door)}


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def _write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("plan")
    p.add_argument("--read", required=True)
    p.add_argument("--checks", required=True)
    p.add_argument("--choices", required=True)
    p.add_argument("--out", required=True)
    s = sub.add_parser("svg")
    s.add_argument("--plan", required=True)
    s.add_argument("--read", required=True)
    s.add_argument("--out", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--plan", required=True)
    v.add_argument("--dry-run", required=True)
    v.add_argument("--run", required=True)
    v.add_argument("--fresh", required=True)
    v.add_argument("--decision", default="committed", choices=("committed", "discarded"))
    m = sub.add_parser("match", help="derive box sizes from existing hand-drawn boxes")
    m.add_argument("--lines", required=True, help="JSON: list of [[x1, y1], [x2, y2]] in feet")
    m.add_argument("--read", required=True)
    m.add_argument("--level", default=None, help="only the doors of this level")
    m.add_argument("--config", default=None, help="thresholds copy (double door words)")
    m.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == "match":
            read = load_json(args.read)
            doors = [d for d in read.get("doors") or [] if args.level is None or d.get("level") == args.level]
            segments = load_json(args.lines)
            boxes = boxes_from_segments(segments)
            sizes = derive_box_sizes(boxes, doors, chk.load_config(args.config) if args.config else None)
            sizes["boxes_found"] = len(boxes)
            _write(args.out, json.dumps(sizes, indent=1))
            print("%d boxes found, %d matched to a door, %d with no door near. Sizes written to %s."
                  % (len(boxes), sizes["boxes_used"], sizes["boxes_unmatched"], args.out))
            print("Copy the four size values into your thresholds copy after you check them.")
        elif args.cmd == "plan":
            plan = build_plan(load_json(args.read), load_json(args.checks), load_json(args.choices))
            _write(args.out, json.dumps(plan, indent=1))
            print(format_counts(plan))
            print("Plan written to %s (sha256 %s)" % (args.out, plan["plan_sha256"]))
        elif args.cmd == "svg":
            _write(args.out, render_svg(load_json(args.plan), load_json(args.read)))
            print("SVG written to %s" % args.out)
        elif args.cmd == "verify":
            result = verify_outcome(load_json(args.plan), load_json(args.dry_run), load_json(args.run),
                                    load_json(args.fresh), args.decision)
            print("Verified: %(keys)d keys, %(elements)d elements, %(checked)d matched the plan (%(outcome)s)."
                  % result)
            if result["wall_overlap_boxes"]:
                print("Boxes that still overlap a wall at the start edge: %s. Report them in "
                      "the summary." % ", ".join(result["wall_overlap_boxes"]))
        else:
            parser.print_help()
            return 2
    except (DrawError, chk.InputError, ValueError, OSError, KeyError, TypeError) as err:
        sys.stderr.write("draw_plan: %s\n" % err)
        return 2 if args.cmd != "verify" else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
