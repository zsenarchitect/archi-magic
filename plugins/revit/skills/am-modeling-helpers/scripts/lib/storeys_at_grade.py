# -*- coding: utf-8 -*-
"""Find the storeys at grade from outside doors.

A building on a sloped site can have more than one storey at grade. The
level names and the site model do not show this reliably. The outside
doors do, together with a check by the architect in 3D or in a section.

This module decides from a "storeys-read" report; it changes nothing.
Spaces are classified by their door links only. The room name is never
used as the class.

Pure computation. Runs under CPython 3 and IronPython 2.7: no f-strings,
no type annotations, no nonlocal. No Revit imports.
"""
from __future__ import division, print_function

FT_PER_M = 1.0 / 0.3048
SF_PER_M2 = FT_PER_M * FT_PER_M
SAMPLE_OFFSETS_FT = (0.0, 3.3, -3.3, 6.6, -6.6)

AT_GRADE = "at grade (from doors)"
POSSIBLE = "possible at grade: weak door evidence only"
NO_DOOR = "no outside door found"
NO_ROOMS = "not checked: no rooms on this level"
REJECTED = "no outside entrance door (the architect rejected each door)"

SITE_OK = "site reaches this level"
SITE_INCOMPLETE = "site model incomplete at this level"
SITE_NOT_CHECKED = "site check not complete"

DIRECT = "entrance space: opens to an outside entrance directly"
VESTIBULE = "entrance space: opens to an outside entrance through a vestibule"
MAYBE_DIRECT = "possible entrance space: confirm the outside door"
MAYBE_VESTIBULE = "possible entrance space through a vestibule: confirm the outside door"
NEXT_TO = "next to a room that opens outside: confirm"

# evidence class -> (strong, what it is, what is not certain)
EVIDENCE = {
    "exterior_wall_one_room": (
        True, "exterior wall type, room on one side",
        "a balcony or roof door looks the same"),
    "one_room_only": (
        False, "room on one side only, wall type is not exterior",
        "shaft, unplaced room, roof or balcony door"),
    "exterior_wall_no_room": (
        False, "exterior wall type, no room on each side",
        "rooms are not placed, or the wall is not the outside face"),
    "exterior_wall_two_rooms": (
        False, "exterior wall type, room on each side",
        "the wall type can be wrong, or one room is an outside space"),
    "architect": (True, "the architect named it as an entrance", ""),
}


def evidence_of(door):
    """Evidence class of a door, or None when it is not an outside door."""
    if door.get("room_read_failed"):
        sides = None
    else:
        sides = sum(1 for key in ("from_room", "to_room") if door.get(key) is not None)
    if door.get("exterior_wall") is True:
        if sides == 1:
            return "exterior_wall_one_room"
        if sides == 2:
            return "exterior_wall_two_rooms"
        return "exterior_wall_no_room"
    return "one_room_only" if sides == 1 else None


def ground_at(triangles, x, y):
    """Highest site ground at (x, y), or None where the site has no surface."""
    best = None
    for (ax, ay, az), (bx, by, bz), (cx, cy, cz) in triangles:
        det = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(det) < 1e-9:
            continue  # vertical face
        u = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / det
        v = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / det
        w = 1.0 - u - v
        if min(u, v, w) < -1e-6:
            continue
        z = u * az + v * bz + w * cz
        if best is None or z > best:
            best = z
    return best


def ground_near_door(door, triangles):
    """Highest ground at the door and on each side of it, or None."""
    location = door.get("location")
    if location is None:
        return None
    facing = door.get("facing")
    directions = [facing] if facing else [(1.0, 0.0), (0.0, 1.0)]
    heights = []
    for dx, dy in directions:
        for offset in SAMPLE_OFFSETS_FT:
            z = ground_at(triangles, location[0] + dx * offset, location[1] + dy * offset)
            if z is not None:
                heights.append(z)
    return max(heights) if heights else None


def level_of(door, levels):
    """Level id of the door. A door with no level gets the level below its point."""
    ids = [level["id"] for level in levels]
    if door.get("level_id") in ids:
        return door["level_id"]
    location = door.get("location")
    if location is None:
        return None
    below = [level for level in levels if level["elevation_ft"] <= location[2] + 0.5]
    return below[-1]["id"] if below else None


def site_status(level, doors, site, tol_ft):
    """(status, reason) for the entrance doors of one level."""
    floor = level["elevation_ft"]
    if any(d["ground_ft"] is not None and d["ground_ft"] >= floor - tol_ft for d in doors):
        return SITE_OK, ""
    if not site.get("elements"):
        return SITE_INCOMPLETE, "no topography or toposolid was read"
    if site.get("z_max_ft") is None or site["z_max_ft"] < floor - tol_ft:
        return SITE_INCOMPLETE, "the site ground stops below this level"
    if site.get("truncated") or site.get("read_failed"):
        return SITE_NOT_CHECKED, "the site read is not complete"
    if all(d["ground_ft"] is None for d in doors):
        return SITE_INCOMPLETE, "no site ground near the outside door"
    return SITE_INCOMPLETE, ("ground near the door is below the level "
                             "(a balcony or roof door gives the same result)")


def classify_spaces(rooms, doors, max_neighbours, max_area_sf):
    """Classify rooms by their door links. Returns {room id: (class, via id)}.

    A vestibule is a small room with an outside door and few neighbour
    rooms. Its name does not matter.
    """
    by_id = dict((room["id"], room) for room in rooms)
    links = {}
    sure, maybe = set(), set()
    for door in doors:
        sides = [door.get(k) for k in ("from_room", "to_room") if door.get(k) in by_id]
        if len(sides) == 2 and sides[0] != sides[1]:
            links.setdefault(sides[0], set()).add(sides[1])
            links.setdefault(sides[1], set()).add(sides[0])
        if door.get("entrance"):
            sure.update(sides)
        elif door.get("possible"):
            maybe.update(sides)
    spaces = {}
    for room_id in sure:
        spaces[room_id] = (DIRECT, None)
    for room_id in maybe - sure:
        spaces[room_id] = (MAYBE_DIRECT, None)
    rank = {VESTIBULE: 0, MAYBE_VESTIBULE: 1, NEXT_TO: 2}
    for first in sorted(spaces):
        neighbours = links.get(first, set())
        small = (by_id[first].get("area_sf") or 0.0) <= max_area_sf
        if small and len(neighbours) <= max_neighbours:
            kind = VESTIBULE if first in sure else MAYBE_VESTIBULE
        else:
            kind = NEXT_TO
        for other in sorted(neighbours):
            current = spaces.get(other)
            if current is None or rank.get(current[0], -1) > rank[kind]:
                spaces[other] = (kind, first)
    return spaces


def analyze(read, entrance_ids=(), rejected_ids=(), confirmed_levels=(), tol_m=0.5,
            max_neighbours=2, max_area_m2=25.0):
    levels = sorted(read["levels"], key=lambda level: level["elevation_ft"])
    site = read.get("site") or {}
    triangles = site.get("triangles") or []
    known = set(door["id"] for door in read["doors"])
    unknown = sorted((set(entrance_ids) | set(rejected_ids)) - known)
    if unknown:
        raise ValueError("Door ids not in the read: %s" % ", ".join(str(i) for i in unknown))
    names = set(level["name"] for level in levels)
    unknown = sorted(set(confirmed_levels) - names)
    if unknown:
        raise ValueError("Level names not in the read: %s" % ", ".join(unknown))

    outside = []
    for door in read["doors"]:
        evidence = evidence_of(door)
        if door["id"] in entrance_ids:
            evidence = "architect"
        if evidence is None:
            continue
        strong, what, doubt = EVIDENCE[evidence]
        rejected = door["id"] in rejected_ids
        row = dict(door)
        row.update({"level_id": level_of(door, levels), "evidence": evidence,
                    "evidence_text": what, "uncertain": doubt, "rejected": rejected,
                    "entrance": strong and not rejected,
                    "possible": not strong and not rejected,
                    "ground_ft": ground_near_door(door, triangles)})
        outside.append(row)

    level_rows = []
    for level in levels:
        doors = [d for d in outside if d["level_id"] == level["id"]]
        strong = [d for d in doors if d["entrance"]]
        possible = [d for d in doors if d["possible"]]
        has_rooms = any(room["level_id"] == level["id"] for room in read["rooms"])
        has_doors = any(level_of(d, levels) == level["id"] for d in read["doors"])
        if strong:
            status = AT_GRADE
        elif possible:
            status = POSSIBLE
        elif doors:
            status = REJECTED
        elif has_doors and not has_rooms:
            status = NO_ROOMS
        else:
            status = NO_DOOR
        row = {"id": level["id"], "name": level["name"], "elevation_ft": level["elevation_ft"],
               "outside_doors": len(doors), "entrance_doors": len(strong),
               "possible_doors": len(possible), "status": status,
               "site": "", "site_reason": "", "confirmed": level["name"] in confirmed_levels}
        if strong or possible:
            row["site"], row["site_reason"] = site_status(level, strong or possible, site,
                                                          tol_m * FT_PER_M)
        level_rows.append(row)

    # The links between rooms need the inner doors too, not only the outside doors.
    flagged = dict((d["id"], d) for d in outside)
    spaces = classify_spaces(read["rooms"], [flagged.get(d["id"], d) for d in read["doors"]],
                             max_neighbours, max_area_m2 * SF_PER_M2)
    rooms = dict((room["id"], room) for room in read["rooms"])
    space_rows = [{"id": i, "number": rooms[i].get("number"), "name": rooms[i].get("name"),
                   "level_id": rooms[i]["level_id"], "class": kind, "via": via}
                  for i, (kind, via) in sorted(spaces.items())]

    to_confirm = [row["name"] for row in level_rows
                  if row["status"] != NO_DOOR and not row["confirmed"]]
    notes = []
    at_grade = [row["name"] for row in level_rows if row["status"] == AT_GRADE]
    if len(at_grade) > 1:
        notes.append("More than one storey is at grade: %s." % ", ".join(at_grade))
    for row in level_rows:
        if row["site"] in (SITE_INCOMPLETE, SITE_NOT_CHECKED):
            notes.append("%s: %s (%s). Keep this storey in the at-grade check."
                         % (row["name"], row["site"], row["site_reason"]))
    if to_confirm:
        notes.append("Not confirmed. The architect checks these levels in a 3D view or a "
                     "section before the result drives a decision: %s." % ", ".join(to_confirm))
    skipped = read.get("skipped") or {}
    if skipped.get("rooms_phase_unknown"):
        notes.append("%d room(s) are missing: their phase could not be read." % skipped["rooms_phase_unknown"])
    if skipped.get("doors_read_failed"):
        notes.append("%d door(s) could not be read." % skipped["doors_read_failed"])
    failed = sum(1 for d in read["doors"] if d.get("room_read_failed"))
    if failed:
        notes.append("From Room and To Room could not be read for %d door(s)." % failed)
    if read.get("loaded_links"):
        notes.append("Doors and rooms of linked models are not read.")
    if site.get("links_not_loaded"):
        notes.append("%d link(s) are not loaded. Their site ground is not read."
                     % site["links_not_loaded"])
    if not read.get("complete", True):
        notes.append("The read is not complete: the model has too many doors or rooms.")
    return {"kind": "storeys-at-grade", "phase": (read.get("phase") or {}).get("name"),
            "levels": level_rows, "doors": outside, "spaces": space_rows,
            "at_grade": at_grade, "to_confirm": to_confirm,
            "decision_ready": bool(level_rows) and not to_confirm and read.get("complete", True),
            "notes": notes}
