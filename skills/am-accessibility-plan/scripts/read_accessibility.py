# -*- coding: utf-8 -*-
"""am-accessibility-plan: READ-ONLY read of levels, rooms and doors (run with run_query).

Runs on the pyRevit Agent Runtime, IronPython 2.7 (no f-strings) or CPython 3.
It changes nothing in the model.

inputs (all optional):
  level_names     names of the levels in scope, for example ["Level 1"]. Pilot floor first.
  level_ids       the same as element ids. Use one of the two.
  phase_id        phase for From Room and To Room. Default: the last phase.
  include_links   true: also read doors and rooms of loaded Revit links, mapped to the
                  in-scope levels by elevation. Default false.
  out_path        absolute path of a UTF-8 JSON file. The full read goes there and the
                  result is a short summary. Choose it yourself (never %TEMP%, never a
                  relative path). Use it for more than about 100 doors.

Without level_names and level_ids the result lists the levels only, with counts, and sets
needs_scope. Ask the user which level to read.

Result (small): {"payload": "<JSON text>"} or, with out_path, {"out_path", "counts", ...}.
The JSON has: kind, document, phase, levels, rooms, doors, notes.
  room: id, number, name, level, area_ft2 (+ "link" for a link room).
  door: id, mark, level, family, type, width_in (nominal, from the door width
        parameter), from_room, to_room (room ids, null = no room, for example outside),
        location [x, y] in feet, facing [x, y], facing_flipped, hand_flipped,
        hardware {parameter name: value} for hardware-like parameters, comments.
Width is the nominal width. The clear width comes from the checks and the user's
thresholds, not from this read.
"""
import io
import json
import re

from pyrevit.api import DB

try:
    inputs
except NameError:
    inputs = {}
inputs = inputs or {}

MAX_ROOMS = 3000
MAX_DOORS = 3000
INLINE_LIMIT = 20000  # characters; see "Result size" in am-revit-api-docs
HARDWARE_RX = re.compile(
    r"hardware|operator|closer|actuator|push|automatic|\bauto\b|\bada\b|access|latch|lock|panic|power",
    re.I)
MAX_HARDWARE = 8


def id_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def text_of(param):
    if param is None:
        return None
    try:
        if param.StorageType == DB.StorageType.String:
            return param.AsString()
    except Exception:
        pass
    try:
        return param.AsValueString()
    except Exception:
        return None


def rounded(value, digits):
    if value is None:
        return None
    return round(value, digits)


def level_rows(levels, room_counts, door_counts, scope_ids):
    rows = []
    for lvl in levels:
        lid = id_int(lvl.Id)
        rows.append({"id": lid, "name": lvl.Name, "elevation_ft": rounded(lvl.Elevation, 3),
                     "rooms": room_counts.get(lid, 0), "doors": door_counts.get(lid, 0),
                     "in_scope": lid in scope_ids})
    return rows


def level_for_z(sorted_levels, z_ft):
    """Highest level whose elevation is at or below z (0.1 ft tolerance)."""
    found = None
    for lvl in sorted_levels:
        if lvl.Elevation <= z_ft + 0.1:
            found = lvl
    return found


def pick_phase(phase_id):
    phases = list(doc.Phases)  # noqa: F821
    if phase_id is not None:
        for phase in phases:
            if id_int(phase.Id) == int(phase_id):
                return phase
        return None
    return phases[-1] if phases else None


def door_width_in(door):
    """Nominal width in inches from the door width parameter (instance, then type)."""
    param = door.get_Parameter(DB.BuiltInParameter.DOOR_WIDTH)
    if param is None or not param.HasValue:
        symbol = getattr(door, "Symbol", None)
        param = symbol.get_Parameter(DB.BuiltInParameter.DOOR_WIDTH) if symbol is not None else None
    if param is None or not param.HasValue:
        return None
    try:
        return round(param.AsDouble() * 12.0, 2)
    except Exception:
        return None


def hardware_values(door):
    out = {}
    symbol = getattr(door, "Symbol", None)
    sources = [door] + ([symbol] if symbol is not None else [])
    for source in sources:
        try:
            params = list(source.Parameters)
        except Exception:
            continue
        for param in params:
            try:
                name = param.Definition.Name
            except Exception:
                continue
            if not HARDWARE_RX.search(name or "") or name in out:
                continue
            value = text_of(param)
            if value:
                out[name] = value
            if len(out) >= MAX_HARDWARE:
                return out
    return out


def vec2(vector):
    if vector is None:
        return None
    return [round(vector.X, 2), round(vector.Y, 2)]


def room_row(room, level_name, link_tag):
    number = room.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
    name = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
    key = id_int(room.Id)
    row = {"id": key if link_tag is None else "%s:%d" % (link_tag, key),
           "number": text_of(number), "name": text_of(name), "level": level_name,
           "area_ft2": round(room.Area, 1)}
    if link_tag is not None:
        row["link"] = link_tag
    return row


def room_key(room, link_tag):
    if room is None:
        return None
    key = id_int(room.Id)
    return key if link_tag is None else "%s:%d" % (link_tag, key)


def door_row(door, level_name, phase, link_tag, transform):
    symbol = getattr(door, "Symbol", None)
    family = None
    type_name = None
    if symbol is not None:
        family = symbol.FamilyName
        type_name = DB.Element.Name.GetValue(symbol)
    mark = door.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
    comments = door.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    loc = door.Location
    point = loc.Point if loc is not None and hasattr(loc, "Point") else None
    if point is not None and transform is not None:
        point = transform.OfPoint(point)
    key = id_int(door.Id)
    return {"id": key if link_tag is None else "%s:%d" % (link_tag, key),
            "mark": text_of(mark), "level": level_name, "family": family, "type": type_name,
            "width_in": door_width_in(door),
            "from_room": room_key(door.get_FromRoom(phase), link_tag),
            "to_room": room_key(door.get_ToRoom(phase), link_tag),
            "location": [round(point.X, 2), round(point.Y, 2)] if point is not None else None,
            "facing": vec2(getattr(door, "FacingOrientation", None)),
            "facing_flipped": bool(getattr(door, "FacingFlipped", False)),
            "hand_flipped": bool(getattr(door, "HandFlipped", False)),
            "hardware": hardware_values(door),
            "comments": text_of(comments)}


def collect(document, host_levels, scope_ids, phase, link_tag, transform, rooms, doors, counts):
    """Read the rooms and doors of one document (host or link) into rooms and doors."""
    by_id = dict((id_int(l.Id), l) for l in host_levels)

    def scoped_level(element, z_ft):
        if link_tag is None:
            lid = id_int(element.LevelId) if element.LevelId is not None else None
            return by_id.get(lid)
        return level_for_z(host_levels, z_ft)

    for room in DB.FilteredElementCollector(document).OfCategory(
            DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
        if room.Area <= 0:
            continue
        if link_tag is None:
            lvl = scoped_level(room, 0.0)
        else:
            point = room.Location.Point if room.Location is not None and hasattr(room.Location, "Point") else None
            lvl = level_for_z(host_levels, transform.OfPoint(point).Z) if point is not None else None
        if lvl is None or id_int(lvl.Id) not in scope_ids:
            continue
        if len(rooms) >= MAX_ROOMS:
            counts["rooms_truncated"] = True
            break
        rooms.append(room_row(room, lvl.Name, link_tag))
    for door in DB.FilteredElementCollector(document).OfCategory(
            DB.BuiltInCategory.OST_Doors).WhereElementIsNotElementType():
        loc = door.Location
        point = loc.Point if loc is not None and hasattr(loc, "Point") else None
        if link_tag is None:
            lvl = scoped_level(door, 0.0)
        else:
            lvl = level_for_z(host_levels, transform.OfPoint(point).Z) if point is not None else None
        if lvl is None or id_int(lvl.Id) not in scope_ids:
            continue
        if len(doors) >= MAX_DOORS:
            counts["doors_truncated"] = True
            break
        doors.append(door_row(door, lvl.Name, phase, link_tag, transform))


def main():
    if doc is None or doc.IsFamilyDocument:  # noqa: F821
        return {"error": "no_project_document", "message": "Open a project model."}
    levels = sorted(DB.FilteredElementCollector(doc).OfClass(DB.Level),  # noqa: F821
                    key=lambda l: l.Elevation)
    wanted_names = inputs.get("level_names") or []  # noqa: F821
    wanted_ids = [int(i) for i in (inputs.get("level_ids") or [])]  # noqa: F821
    scope_ids = set()
    for lvl in levels:
        if lvl.Name in wanted_names or id_int(lvl.Id) in wanted_ids:
            scope_ids.add(id_int(lvl.Id))
    unknown = [n for n in wanted_names if n not in [l.Name for l in levels]]
    room_counts, door_counts = {}, {}
    for room in DB.FilteredElementCollector(doc).OfCategory(  # noqa: F821
            DB.BuiltInCategory.OST_Rooms).WhereElementIsNotElementType():
        if room.Area > 0 and room.LevelId is not None:
            lid = id_int(room.LevelId)
            room_counts[lid] = room_counts.get(lid, 0) + 1
    for door in DB.FilteredElementCollector(doc).OfCategory(  # noqa: F821
            DB.BuiltInCategory.OST_Doors).WhereElementIsNotElementType():
        if door.LevelId is not None:
            lid = id_int(door.LevelId)
            door_counts[lid] = door_counts.get(lid, 0) + 1
    report = {"kind": "accessibility-read", "document": doc.Title,  # noqa: F821
              "levels": level_rows(levels, room_counts, door_counts, scope_ids),
              "rooms": [], "doors": [], "notes": []}
    if unknown:
        report["notes"].append("Level names not found: %s" % ", ".join(unknown))
    if not scope_ids:
        report["needs_scope"] = True
        report["notes"].append("No level in scope. Ask the user which level to read first.")
        return report
    phase = pick_phase(inputs.get("phase_id"))  # noqa: F821
    if phase is None:
        return {"error": "bad_inputs", "message": "The phase was not found."}
    report["phase"] = {"id": id_int(phase.Id), "name": phase.Name}
    counts = {}
    collect(doc, levels, scope_ids, phase, None, None,  # noqa: F821
            report["rooms"], report["doors"], counts)
    if inputs.get("include_links"):  # noqa: F821
        index = 0
        for link in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):  # noqa: F821
            link_doc = link.GetLinkDocument()
            if link_doc is None:
                continue
            index += 1
            tag = "L%d" % index
            report["notes"].append("%s = link %s" % (tag, link_doc.Title))
            collect(link_doc, levels, scope_ids, phase, tag, link.GetTotalTransform(),
                    report["rooms"], report["doors"], counts)
    if counts.get("rooms_truncated") or counts.get("doors_truncated"):
        report["notes"].append("Read stopped at %d rooms or %d doors. Narrow the scope." % (MAX_ROOMS, MAX_DOORS))
        report["truncated"] = True
    report["notes"].append("Width is the nominal door width. Door swing comes from the facing and hand flags: check it in the view.")
    return report


def finish(report):
    if "error" in report or report.get("needs_scope"):
        return {"payload": json.dumps(report, ensure_ascii=True)}
    text = json.dumps(report, ensure_ascii=True)
    summary = {"rooms": len(report["rooms"]), "doors": len(report["doors"]),
               "levels_in_scope": [l["name"] for l in report["levels"] if l["in_scope"]]}
    out_path = inputs.get("out_path")  # noqa: F821
    if out_path:
        if not (out_path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", out_path)):
            return {"error": "bad_inputs", "message": "out_path must be an absolute path."}
        if not isinstance(text, type(u"")):
            text = text.decode("ascii")
        with io.open(out_path, "w", encoding="utf-8") as handle:
            handle.write(text)
        summary["out_path"] = out_path
        return summary
    if len(text) <= INLINE_LIMIT:
        return {"payload": text}
    summary["too_large"] = True
    summary["message"] = "The read has %d characters. Run again with out_path (an absolute file path)." % len(text)
    return summary


result = finish(main())
