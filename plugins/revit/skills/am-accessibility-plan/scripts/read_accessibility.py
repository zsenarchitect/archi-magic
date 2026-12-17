# -*- coding: utf-8 -*-
"""am-accessibility-plan: READ-ONLY read of levels, rooms, doors and ramps (run with run_query).

Runs on the pyRevit Agent Runtime, IronPython 2.7 (no f-strings) or CPython 3.
It changes nothing in the model.

inputs (all optional):
  level_names     names of the levels in scope, for example ["Level 1"]. Pilot floor first.
  level_ids       the same as element ids. Use one of the two.
  phase_id        phase for From Room and To Room. Default: the last phase.
  include_links   true: also read doors and rooms of loaded Revit links, mapped to the
                  in-scope levels by elevation. Default false.
  read_link_ramps false: do not read the ramps of loaded Revit links. Default true.
  read_boundaries false: skip the room boundary loops (smaller read, but no corridor
                  width and no door clearance check). Default true.
  out_path        absolute path of a UTF-8 JSON file. The full read goes there and the
                  result is a short summary. Choose it yourself (never %TEMP%, never a
                  relative path). Use it for more than about 100 doors.

Without level_names and level_ids the result lists the levels only, with counts, and sets
needs_scope. Ask the user which level to read.

Result (small): {"payload": "<JSON text>"} or, with out_path, {"out_path", "counts", ...}.
The JSON has: kind, document, phase, levels, rooms, doors, notes.
  room: id, number, name, level, area_ft2, boundary (+ "link" for a link room).
        boundary = {"outer": [[x, y], ...], "inner": [[[x, y], ...], ...]}: the room boundary
        loops in plan, in feet (finish face; GetBoundarySegments). The largest loop is the
        outer loop. The inner loops are holes (columns, shafts). null when the room has no
        usable boundary, or has separate regions.
  door: id, mark, level, family, type, width_in (nominal, from the door width
        parameter), from_room, to_room (room ids, null = no room, for example outside),
        location [x, y] in feet (a door with no LocationPoint, for example in a curtain
        panel, uses the instance transform origin, then the bounding box centre),
        location_source ("location_point", "transform_origin", "bounding_box" or null),
        facing [x, y], hand [x, y] (FacingOrientation and
        HandOrientation, which already include the flips), facing_flipped, hand_flipped,
        host_width_in (thickness of the host wall),
        hardware {parameter name: value} for hardware-like parameters, comments.
  ramp: id, name, level (base level), low_level, high_level (from the
        elevation of the lowest and highest sloped point), slope (rise over run, from the
        sloped faces; null when the geometry is not readable), ends [[x, y], [x, y]] (plan
        points at the low and the high end of the sloped faces), max_slope_inv (the ramp type
        setting "Ramp Max Slope (1/x)", a limit and not the built slope), source ("host" or
        "link"). A ramp of a loaded link has an id like "L1:40", "link" (the tag, L1) and
        "link_id" (the id of the link instance). Its points are in host coordinates (the
        instance total transform). Its levels are host levels, found by elevation.
  links_skipped (only when there is one): {"count", "ids"} of the link instances that are
        not loaded. Their rooms, doors and ramps are not read.
Lift rooms are read like every other room. The checks find them by name.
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

MAX_BOUNDARY_POINTS = 600  # per room; a larger boundary is skipped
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


def _signed_area(loop):
    total = 0.0
    for i in range(len(loop)):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % len(loop)]
        total += x1 * y2 - x2 * y1
    return total / 2.0


def _inside(point, loop):
    inside = False
    for i in range(len(loop)):
        x1, y1 = loop[i]
        x2, y2 = loop[(i + 1) % len(loop)]
        if (y1 > point[1]) != (y2 > point[1]):
            if point[0] < x1 + (point[1] - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def room_boundary(room, transform, notes):
    """Boundary loops of a room in plan (feet): {"outer": [...], "inner": [[...], ...]} or None."""
    options_class = getattr(DB, "SpatialElementBoundaryOptions", None)
    if options_class is None:
        return None
    try:
        regions = room.GetBoundarySegments(options_class())
    except Exception:
        return None
    loops = []
    for region in regions or []:
        points = []
        for segment in region:
            try:
                pts = list(segment.GetCurve().Tessellate())
            except Exception:
                return None
            for pt in pts:
                if transform is not None:
                    pt = transform.OfPoint(pt)
                xy = [round(pt.X, 2), round(pt.Y, 2)]
                if not points or points[-1] != xy:
                    points.append(xy)
        if len(points) > 1 and points[0] == points[-1]:
            points.pop()
        if len(points) >= 3:
            loops.append(points)
    if not loops:
        return None
    if sum(len(l) for l in loops) > MAX_BOUNDARY_POINTS:
        notes.append("Room boundary skipped (more than %d points): %s" % (MAX_BOUNDARY_POINTS, id_int(room.Id)))
        return None
    loops.sort(key=lambda l: -abs(_signed_area(l)))
    outer, inner = loops[0], loops[1:]
    for loop in inner:
        if not _inside(loop[0], outer):
            return None  # separate regions: the checks cannot treat them as holes
    return {"outer": outer, "inner": inner}


def room_row(room, level_name, link_tag, boundary=None):
    number = room.get_Parameter(DB.BuiltInParameter.ROOM_NUMBER)
    name = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME)
    key = id_int(room.Id)
    row = {"id": key if link_tag is None else "%s:%d" % (link_tag, key),
           "number": text_of(number), "name": text_of(name), "level": level_name,
           "area_ft2": round(room.Area, 1), "boundary": boundary}
    if link_tag is not None:
        row["link"] = link_tag
    return row


def room_key(room, link_tag):
    if room is None:
        return None
    key = id_int(room.Id)
    return key if link_tag is None else "%s:%d" % (link_tag, key)


def host_width_in(door):
    """Thickness of the wall that hosts the door, in inches, or None."""
    host = getattr(door, "Host", None)
    width = getattr(host, "Width", None) if host is not None else None
    if width is None:
        return None
    try:
        return round(width * 12.0, 2)
    except Exception:
        return None


def door_point(door):
    """(point, source) of a door in its own document coordinates.

    A door in a wall has a LocationPoint. A door in a curtain panel has no location
    (door.Location is None). Then use the origin of the instance transform, which is the
    centre of the opening. If that fails, use the centre of the bounding box. source is
    "location_point", "transform_origin", "bounding_box" or None (no point found).
    """
    loc = getattr(door, "Location", None)
    point = getattr(loc, "Point", None) if loc is not None else None
    if point is not None:
        return point, "location_point"
    try:
        origin = door.GetTransform().Origin
        if origin is not None:
            return origin, "transform_origin"
    except Exception:
        pass
    try:
        box = door.get_BoundingBox(None)
        if box is not None:
            lo, hi = box.Min, box.Max
            return _Pt((lo.X + hi.X) / 2.0, (lo.Y + hi.Y) / 2.0, (lo.Z + hi.Z) / 2.0), "bounding_box"
    except Exception:
        pass
    return None, None


class _Pt(object):
    """A plain point that holds X, Y and Z (bounding-box centre of a door)."""
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


def door_row(door, level_name, phase, link_tag, transform):
    symbol = getattr(door, "Symbol", None)
    family = None
    type_name = None
    if symbol is not None:
        family = symbol.FamilyName
        type_name = DB.Element.Name.GetValue(symbol)
    mark = door.get_Parameter(DB.BuiltInParameter.ALL_MODEL_MARK)
    comments = door.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    point, source = door_point(door)
    if point is not None and transform is not None:
        point = transform.OfPoint(point)
    key = id_int(door.Id)
    return {"id": key if link_tag is None else "%s:%d" % (link_tag, key),
            "mark": text_of(mark), "level": level_name, "family": family, "type": type_name,
            "width_in": door_width_in(door),
            "from_room": room_key(door.get_FromRoom(phase), link_tag),
            "to_room": room_key(door.get_ToRoom(phase), link_tag),
            "location": [round(point.X, 2), round(point.Y, 2)] if point is not None else None,
            "location_source": source,
            "facing": vec2(getattr(door, "FacingOrientation", None)),
            "hand": vec2(getattr(door, "HandOrientation", None)),
            "host_width_in": host_width_in(door),
            "facing_flipped": bool(getattr(door, "FacingFlipped", False)),
            "hand_flipped": bool(getattr(door, "HandFlipped", False)),
            "hardware": hardware_values(door),
            "comments": text_of(comments)}


def _ramp_faces(geometry, out):
    """Collect the planar faces of a ramp (solids, also inside geometry instances)."""
    for obj in geometry:
        faces = getattr(obj, "Faces", None)
        if faces is not None:
            for face in faces:
                if hasattr(face, "FaceNormal"):
                    out.append(face)
            continue
        getter = getattr(obj, "GetInstanceGeometry", None)
        if getter is not None:
            _ramp_faces(getter(), out)


def ramp_shape(ramp, transform=None):
    """(slope, low [x, y, z], high [x, y, z]) from the sloped faces of a ramp, or None.

    A sloped face has a normal that is neither vertical nor horizontal and points up.
    The slope is the steepest of them. The low and high points are the average plan
    position of the vertices at the lowest and at the highest elevation of those faces.
    With a transform (a ramp in a link) the points and the normals go to host coordinates.
    """
    try:
        options = DB.Options()
        faces = []
        _ramp_faces(ramp.get_Geometry(options), faces)
    except Exception:
        return None
    slope, points = None, []
    for face in faces:
        normal = face.FaceNormal
        if transform is not None:
            normal = transform.OfVector(normal)
        nz = normal.Z
        if not (0.001 < nz < 0.9999):
            continue
        rate = (1.0 - nz * nz) ** 0.5 / nz
        slope = rate if slope is None else max(slope, rate)
        for loop in face.EdgeLoops:
            for edge in loop:
                curve = edge.AsCurve()
                for k in (0, 1):
                    pt = curve.GetEndPoint(k)
                    if transform is not None:
                        pt = transform.OfPoint(pt)
                    points.append((pt.X, pt.Y, pt.Z))
    if slope is None or not points:
        return None
    z_low = min(p[2] for p in points)
    z_high = max(p[2] for p in points)
    low = [p for p in points if p[2] <= z_low + 0.05]
    high = [p for p in points if p[2] >= z_high - 0.05]

    def mean(group):
        return [round(sum(p[0] for p in group) / len(group), 2),
                round(sum(p[1] for p in group) / len(group), 2), round(group[0][2], 3)]
    return slope, mean(low), mean(high)


def link_base_level_name(ramp, document, levels, transform):
    """Host level name for the base level of a ramp in a link (by elevation), or None."""
    try:
        base = document.GetElement(ramp.LevelId)
        found = level_for_z(levels, transform.Origin.Z + base.Elevation)
    except Exception:
        return None
    return found.Name if found is not None else None


def ramp_row(ramp, levels, by_id, document, link_tag=None, link_id=None, transform=None):
    if link_tag is None:
        base = by_id.get(id_int(ramp.LevelId)) if ramp.LevelId is not None else None
        base_name = base.Name if base is not None else None
    else:
        base_name = link_base_level_name(ramp, document, levels, transform)
    shape = ramp_shape(ramp, transform)
    name = None
    try:
        name = DB.Element.Name.GetValue(ramp)
    except Exception:
        pass
    inv = None
    type_param = None
    try:
        type_elem = document.GetElement(ramp.GetTypeId())
        type_param = type_elem.get_Parameter(DB.BuiltInParameter.RAMP_ATTR_MIN_INV_SLOPE)
    except Exception:
        pass
    if type_param is not None and type_param.HasValue:
        try:
            inv = round(type_param.AsDouble(), 2)
        except Exception:
            inv = None
    key = id_int(ramp.Id)
    row = {"id": key if link_tag is None else "%s:%d" % (link_tag, key), "name": name,
           "level": base_name, "low_level": None, "high_level": None, "slope": None, "ends": None,
           "max_slope_inv": inv, "source": "host" if link_tag is None else "link"}
    if link_tag is not None:
        row["link"] = link_tag
        row["link_id"] = link_id
    if shape is not None:
        slope, low, high = shape
        low_level = level_for_z(levels, low[2])
        high_level = level_for_z(levels, high[2])
        row.update(slope=round(slope, 4), ends=[low[:2], high[:2]],
                   low_level=low_level.Name if low_level is not None else None,
                   high_level=high_level.Name if high_level is not None else None)
    else:
        row["low_level"] = row["high_level"] = row["level"]
    return row


def collect_ramps(document, levels, scope_ids, ramps, notes, link_tag=None, link_id=None,
                  transform=None):
    """Read the ramps of one document (host, or a link with its tag, id and transform)."""
    by_id = dict((id_int(l.Id), l) for l in levels)
    scope_names = set(l.Name for l in levels if id_int(l.Id) in scope_ids)
    for ramp in DB.FilteredElementCollector(document).OfCategory(
            DB.BuiltInCategory.OST_Ramps).WhereElementIsNotElementType():
        row = ramp_row(ramp, levels, by_id, document, link_tag, link_id, transform)
        if not scope_names.intersection([row["level"], row["low_level"], row["high_level"]]):
            continue
        if row["slope"] is None:
            notes.append("Ramp %s: slope and ends not readable from the geometry." % row["id"])
        ramps.append(row)


def collect(document, host_levels, scope_ids, phase, link_tag, transform, rooms, doors, counts,
            notes, read_boundaries):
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
        boundary = room_boundary(room, transform, notes) if read_boundaries else None
        rooms.append(room_row(room, lvl.Name, link_tag, boundary))
    for door in DB.FilteredElementCollector(document).OfCategory(
            DB.BuiltInCategory.OST_Doors).WhereElementIsNotElementType():
        point = door_point(door)[0]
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
              "rooms": [], "doors": [], "ramps": [], "notes": []}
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
    read_boundaries = inputs.get("read_boundaries") is not False  # noqa: F821
    collect(doc, levels, scope_ids, phase, None, None,  # noqa: F821
            report["rooms"], report["doors"], counts, report["notes"], read_boundaries)
    collect_ramps(doc, levels, scope_ids, report["ramps"], report["notes"])  # noqa: F821
    with_link_rooms = bool(inputs.get("include_links"))  # noqa: F821
    with_link_ramps = inputs.get("read_link_ramps") is not False  # noqa: F821
    if with_link_rooms or with_link_ramps:
        index = 0
        skipped = []
        for link in DB.FilteredElementCollector(doc).OfClass(DB.RevitLinkInstance):  # noqa: F821
            link_doc = link.GetLinkDocument()
            if link_doc is None:
                skipped.append(id_int(link.Id))
                continue
            index += 1
            tag = "L%d" % index
            report["notes"].append("%s = link %s" % (tag, link_doc.Title))
            transform = link.GetTotalTransform()
            if with_link_rooms:
                collect(link_doc, levels, scope_ids, phase, tag, transform,
                        report["rooms"], report["doors"], counts, report["notes"], read_boundaries)
            if with_link_ramps:
                collect_ramps(link_doc, levels, scope_ids, report["ramps"], report["notes"],
                              tag, id_int(link.Id), transform)
        if skipped:
            report["links_skipped"] = {"count": len(skipped), "ids": skipped}
            report["notes"].append("%d link instance(s) are not loaded and were skipped: %s" % (
                len(skipped), ", ".join(str(i) for i in skipped)))
    if counts.get("rooms_truncated") or counts.get("doors_truncated"):
        report["notes"].append("Read stopped at %d rooms or %d doors. Narrow the scope." % (MAX_ROOMS, MAX_DOORS))
        report["truncated"] = True
    report["notes"].append("Room boundaries are the finish faces. Lifts and ramps that the model does not show (also in unloaded links) must be added in the checks.")
    report["notes"].append("Width is the nominal door width. Door swing comes from the facing and hand flags: check it in the view.")
    return report


def finish(report):
    if "error" in report or report.get("needs_scope"):
        return {"payload": json.dumps(report, ensure_ascii=True)}
    text = json.dumps(report, ensure_ascii=True)
    summary = {"rooms": len(report["rooms"]), "doors": len(report["doors"]),
               "ramps": len(report["ramps"]),
               "link_ramps": len([r for r in report["ramps"] if r.get("source") == "link"]),
               "levels_in_scope": [l["name"] for l in report["levels"] if l["in_scope"]]}
    if report.get("links_skipped"):
        summary["links_skipped"] = report["links_skipped"]["count"]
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
