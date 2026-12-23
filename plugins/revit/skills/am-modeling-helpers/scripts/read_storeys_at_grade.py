# -*- coding: utf-8 -*-
"""am-modeling-helpers: read levels, doors, rooms and site ground (read only).

Submit the full text with run_query. IronPython 2.7 and CPython 3 (no
f-strings). The script opens no transaction and changes nothing.

Inputs (all optional):
  phase_id   the phase for From Room and To Room. Default: the last phase.

Result: {"payload": "<JSON text>"} with kind "storeys-read":
  {kind, phase {id, name},
   levels [{id, name, elevation_ft}]              (Level.ProjectElevation)
   doors  [{id, mark, level_id, location [x, y, z], facing [x, y],
            host "wall" | "curtain_wall" | "other", exterior_wall
            true | false | null, from_room, to_room, room_read_failed}]
   rooms  [{id, number, name, level_id, area_sf}] (placed, in the phase)
   site   {elements, z_max_ft, triangles [[[x, y, z] x 3]], truncated,
           links_not_loaded}
   skipped {doors_not_in_phase, doors_read_failed, rooms_not_in_phase,
           rooms_phase_unknown}, loaded_links, complete}
Site ground is Topography and Toposolid, of the model and of loaded links.
Only the triangles near a possible outside door are returned.
Doors and rooms of linked models are not read.
Coordinates are Revit internal feet. Pass the file to storeys_report.py.
"""
import json

from pyrevit.api import DB

try:
    INPUTS = inputs  # noqa: F821  (injected by the agent runtime)
except NameError:
    INPUTS = None
if not isinstance(INPUTS, dict):
    INPUTS = {}

MAX_DOORS = 5000
MAX_ROOMS = 5000
MAX_TRIANGLES = 20000
NEAR_DOOR_FT = 10.0


def eid(element_id):
    """ElementId -> int. Revit 2024+ has .Value; older years only .IntegerValue."""
    if element_id is None:
        return None
    if hasattr(element_id, "Value"):
        return int(element_id.Value)
    return int(element_id.IntegerValue)


def room_phase_id(room):
    """The phase of a room. Room.CreatedPhaseId is always -1 in Revit, so read the parameter."""
    try:
        return eid(room.get_Parameter(DB.BuiltInParameter.ROOM_PHASE).AsElementId())
    except Exception:
        return None


def text_of(element, bip):
    try:
        p = element.get_Parameter(bip)
        if p is None:
            return None
        return p.AsString() or p.AsValueString()
    except Exception:
        return None


def pick_phase(document, phase_id):
    phases = list(document.Phases)
    if phase_id is not None:
        for phase in phases:
            if eid(phase.Id) == int(phase_id):
                return phase
        return None
    return phases[-1] if phases else None


def elements_of(document, category):
    return (DB.FilteredElementCollector(document).OfCategory(category)
            .WhereElementIsNotElementType())


def door_point(door):
    point = getattr(getattr(door, "Location", None), "Point", None)
    if point is not None:
        return [float(point.X), float(point.Y), float(point.Z)]
    try:
        box = door.get_BoundingBox(None)
        return [(box.Min.X + box.Max.X) / 2.0, (box.Min.Y + box.Max.Y) / 2.0, float(box.Min.Z)]
    except Exception:
        return None


def host_facts(door):
    """(host kind, exterior_wall). exterior_wall is None when it is not readable."""
    host = getattr(door, "Host", None)
    wall_type = getattr(host, "WallType", None) if host is not None else None
    if wall_type is None:
        return "other", None
    kind = "wall"
    try:
        if str(wall_type.Kind) == "Curtain":
            kind = "curtain_wall"
        return kind, str(wall_type.Function) == "Exterior"
    except Exception:
        return kind, None


def door_row(door, phase):
    mark = text_of(door, DB.BuiltInParameter.ALL_MODEL_MARK)
    host, exterior = host_facts(door)
    facing = getattr(door, "FacingOrientation", None)
    row = {"id": eid(door.Id), "mark": mark, "level_id": eid(door.LevelId),
           "location": door_point(door),
           "facing": [float(facing.X), float(facing.Y)] if facing is not None else None,
           "host": host, "exterior_wall": exterior,
           "from_room": None, "to_room": None, "room_read_failed": False}
    # Doors depend on phase: always use the phase form.
    try:
        from_room = door.get_FromRoom(phase)
        to_room = door.get_ToRoom(phase)
        row["from_room"] = eid(from_room.Id) if from_room is not None else None
        row["to_room"] = eid(to_room.Id) if to_room is not None else None
    except Exception:
        row["room_read_failed"] = True
    return row


def mesh_triangles(geometry):
    """Yield the triangles of meshes, solid faces and geometry instances."""
    for item in geometry:
        if hasattr(item, "NumTriangles"):
            for index in range(item.NumTriangles):
                triangle = item.get_Triangle(index)
                yield [triangle.get_Vertex(0), triangle.get_Vertex(1), triangle.get_Vertex(2)]
        elif hasattr(item, "Faces"):
            for face in item.Faces:
                for triangle in mesh_triangles([face.Triangulate()]):
                    yield triangle
        elif hasattr(item, "GetInstanceGeometry"):
            for triangle in mesh_triangles(item.GetInstanceGeometry()):
                yield triangle


def ground_categories():
    found = []
    for name in ("OST_Topography", "OST_Toposolid"):
        category = getattr(DB.BuiltInCategory, name, None)  # Toposolid: Revit 2024+
        if category is not None:
            found.append(category)
    return found


def site_sources(document):
    """([(document, transform or None)], loaded link count, not loaded count)."""
    sources, loaded, missing = [(document, None)], 0, 0
    for link in DB.FilteredElementCollector(document).OfClass(DB.RevitLinkInstance):
        linked = link.GetLinkDocument()
        if linked is None:
            missing += 1
        else:
            loaded += 1
            sources.append((linked, link.GetTotalTransform()))
    return sources, loaded, missing


def near(triangle, points):
    xs = [p[0] for p in triangle]
    ys = [p[1] for p in triangle]
    for x, y in points:
        if (min(xs) <= x + NEAR_DOOR_FT and max(xs) >= x - NEAR_DOOR_FT
                and min(ys) <= y + NEAR_DOOR_FT and max(ys) >= y - NEAR_DOOR_FT):
            return True
    return False


def read_site(document, points):
    sources, loaded, missing = site_sources(document)
    options = DB.Options()
    site = {"elements": 0, "z_max_ft": None, "triangles": [], "truncated": False,
            "links_not_loaded": missing, "read_failed": 0}
    for source, transform in sources:
        for category in ground_categories():
            for element in elements_of(source, category):
                try:
                    for triangle in mesh_triangles(element.get_Geometry(options)):
                        if transform is not None:
                            triangle = [transform.OfPoint(v) for v in triangle]
                        row = [[round(float(v.X), 3), round(float(v.Y), 3), round(float(v.Z), 3)]
                               for v in triangle]
                        top = max(v[2] for v in row)
                        if site["z_max_ft"] is None or top > site["z_max_ft"]:
                            site["z_max_ft"] = top
                        if near(row, points):
                            if len(site["triangles"]) < MAX_TRIANGLES:
                                site["triangles"].append(row)
                            else:
                                site["truncated"] = True
                    site["elements"] += 1
                except Exception:
                    site["read_failed"] += 1
    return site, loaded


def read_storeys(document, phase):
    levels = [{"id": eid(level.Id), "name": level.Name,
               "elevation_ft": round(float(level.ProjectElevation), 3)}
              for level in DB.FilteredElementCollector(document).OfClass(DB.Level)]
    levels.sort(key=lambda row: row["elevation_ft"])
    complete = True
    skipped = {"doors_not_in_phase": 0, "doors_read_failed": 0,
               "rooms_not_in_phase": 0, "rooms_phase_unknown": 0}
    rooms = []
    for room in elements_of(document, DB.BuiltInCategory.OST_Rooms):
        if room.Area <= 0:
            continue
        room_phase = room_phase_id(room)
        if room_phase is None or room_phase < 0:
            skipped["rooms_phase_unknown"] += 1
            continue
        if room_phase != eid(phase.Id):
            skipped["rooms_not_in_phase"] += 1
            continue
        if len(rooms) >= MAX_ROOMS:
            complete = False
            break
        rooms.append({"id": eid(room.Id),
                      "number": text_of(room, DB.BuiltInParameter.ROOM_NUMBER),
                      "name": text_of(room, DB.BuiltInParameter.ROOM_NAME),
                      "level_id": eid(room.LevelId), "area_sf": round(float(room.Area), 1)})
    doors, points = [], []
    for door in elements_of(document, DB.BuiltInCategory.OST_Doors):
        if len(doors) >= MAX_DOORS:
            complete = False
            break
        try:
            if str(door.GetPhaseStatus(phase.Id)) not in ("Existing", "New"):
                skipped["doors_not_in_phase"] += 1
                continue
            row = door_row(door, phase)
        except Exception:
            skipped["doors_read_failed"] += 1
            continue
        doors.append(row)
        one_side = (row["from_room"] is None) != (row["to_room"] is None)
        if row["location"] is not None and (one_side or row["exterior_wall"]):
            points.append(row["location"][:2])
    # The architect can name any door as an entrance, but site ground is only
    # kept near the doors that the two outside-door tests find.
    site, loaded = read_site(document, points)
    return {"kind": "storeys-read", "phase": {"id": eid(phase.Id), "name": phase.Name},
            "levels": levels, "doors": doors, "rooms": rooms, "site": site,
            "skipped": skipped, "loaded_links": loaded, "complete": complete}


if doc is None or doc.IsFamilyDocument:  # noqa: F821
    result = {"error": "no_project_document", "message": "Open a Revit project, not a family."}
else:
    chosen = pick_phase(doc, INPUTS.get("phase_id"))  # noqa: F821
    if chosen is None:
        result = {"error": "bad_inputs", "message": "The phase was not found."}
    else:
        result = {"payload": json.dumps(read_storeys(doc, chosen), ensure_ascii=True)}  # noqa: F821
