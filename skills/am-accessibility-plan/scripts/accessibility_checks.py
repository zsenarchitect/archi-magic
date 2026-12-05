# -*- coding: utf-8 -*-
"""am-accessibility-plan: pure checks on the JSON from read_accessibility.py.

No Revit needed. This is NOT a code review. The thresholds are example values from a
config file. The user must check them against the code that applies to the project.

Checks:
  1. door clear width below a threshold (door_widths)
  2. rooms with no accessible door (rooms_without_accessible_door)
  3. a simple room-graph route from the entrance room(s) to each target room, through
     doors that pass (routes)

Usage:
  python accessibility_checks.py read.json [--config thresholds.json] [--level NAME]
         [--start ROOM[,ROOM...]] [--targets REGEX] [--json]

--start gives the entrance room(s) as room number or room id. Without --start, the route
check is skipped. Run one level at a time. The graph has no lifts or stairs.
"""
import argparse
import json
import os
import re
import sys
from collections import deque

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


def doors_on_level(data, level):
    doors = data.get("doors") or []
    if level:
        doors = [d for d in doors if d.get("level") == level]
    return doors


def rooms_on_level(data, level):
    rooms = data.get("rooms") or []
    if level:
        rooms = [r for r in rooms if r.get("level") == level]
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


def resolve_starts(rooms, tokens):
    """Match each token to one room by id or number. Raise on no match or many."""
    keys = []
    for token in tokens:
        token = str(token).strip()
        hits = [r for r in rooms if str(r.get("id")) == token]
        if not hits:
            hits = [r for r in rooms if str(r.get("number")) == token]
        if len(hits) != 1:
            raise InputError("start room %r matches %d rooms on this level" % (token, len(hits)))
        keys.append(str(hits[0]["id"]))
    return keys


def _door_label(d):
    return d.get("mark") or ("id %s" % d.get("id"))


def _graph(rooms, doors, cfg, strict):
    """Edges between rooms. strict: only PASS doors. Not strict: every non-excluded door,
    with a cost of 1 for a door that does not pass and 0 for one that passes."""
    known = set(str(r["id"]) for r in rooms)
    edges = {}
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
        ok = status == "PASS"
        if strict and not ok:
            continue
        cost = 0 if ok else 1
        edges.setdefault(a, []).append((b, cost, d))
        edges.setdefault(b, []).append((a, cost, d))
    return edges


def _search(edges, starts):
    """0-1 BFS from the start rooms. Returns room -> (cost, previous room, door)."""
    best = {}
    queue = deque()
    for s in starts:
        best[s] = (0, None, None)
        queue.append(s)
    while queue:
        node = queue.popleft()
        cost = best[node][0]
        for nxt, w, door in edges.get(node, []):
            new_cost = cost + w
            if nxt not in best or new_cost < best[nxt][0]:
                best[nxt] = (new_cost, node, door)
                if w == 0:
                    queue.appendleft(nxt)
                else:
                    queue.append(nxt)
    return best


def _path(best, target):
    rooms, doors = [], []
    node = target
    while node is not None:
        rooms.append(node)
        _, prev, door = best[node]
        if door is not None:
            doors.append(door)
        node = prev
    rooms.reverse()
    doors.reverse()
    return rooms, doors


def routes(rooms, doors, cfg, start_keys, targets=None):
    """Route from the start rooms to each target room.

    status REACHABLE: a route exists through doors that pass (path lists room numbers and
    door marks).
    status BLOCKED: a route exists only through doors that do not pass. The row lists
    those doors.
    status NO_ROUTE: no chain of doors links the room to a start room.
    """
    by_key = dict((str(r["id"]), r) for r in rooms)
    strict = _search(_graph(rooms, doors, cfg, True), start_keys)
    loose = _search(_graph(rooms, doors, cfg, False), start_keys)
    rows = []
    for room in rooms:
        key = str(room["id"])
        if key in start_keys or not _room_matches(room, targets):
            continue
        row = {"room_id": room.get("id"), "number": room.get("number"), "name": room.get("name")}
        if key in strict:
            path_rooms, path_doors = _path(strict, key)
            row.update(status="REACHABLE", hops=len(path_doors),
                       path=[by_key[k].get("number") for k in path_rooms],
                       doors=[_door_label(d) for d in path_doors])
        elif key in loose:
            _, path_doors = _path(loose, key)
            row.update(status="BLOCKED", hops=len(path_doors), path=[],
                       doors=[_door_label(d) for d in path_doors
                              if door_status(d, cfg) != "PASS"])
        else:
            row.update(status="NO_ROUTE", hops=None, path=[], doors=[])
        rows.append(row)
    return rows


def run_checks(data, cfg, level=None, start_tokens=None, targets=None):
    rooms = rooms_on_level(data, level)
    doors = doors_on_level(data, level)
    result = {"level": level, "rooms": len(rooms), "doors": len(doors),
              "door_widths": door_widths(doors, cfg),
              "rooms_without_accessible_door": rooms_without_accessible_door(rooms, doors, cfg, targets),
              "routes": None, "start": None}
    if start_tokens:
        start_keys = resolve_starts(rooms, start_tokens)
        result["start"] = start_keys
        result["routes"] = routes(rooms, doors, cfg, start_keys, targets)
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
        out.extend(_table(["Room", "Name", "Status", "Doors", "Path (room numbers)"],
                          [[r["number"], r["name"], r["status"], ", ".join(r["doors"]),
                            " > ".join(str(p) for p in r["path"])] for r in result["routes"]]))
    out.append("")
    out.append("Limits: the width is the nominal width minus the example deduction. Furniture, thresholds, door hardware, "
               "ramps, lifts and corridor width are not checked. A room with NO_DOOR can be an open space. "
               "Check each result in the model.")
    out.append("")
    out.append(DISCLAIMER)
    return "\n".join(out)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Accessibility checks on a read_accessibility.py result.")
    parser.add_argument("read_json")
    parser.add_argument("--config", default=None)
    parser.add_argument("--level", default=None)
    parser.add_argument("--start", default=None, help="entrance room number or id, comma separated")
    parser.add_argument("--targets", default=None, help="regex on room names to check")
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
        result = run_checks(data, cfg, args.level, starts, args.targets)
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
