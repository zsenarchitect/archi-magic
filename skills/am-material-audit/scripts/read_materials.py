"""am-material-audit: read-only material list for the pyRevit Agent Runtime.

Submit with the pyrevit MCP tool run_query (or `pyrevit agent run <this file> --mode=query`).
IronPython 2.7 compatible: no f-strings, no type hints, no print kwargs.
The script changes nothing and writes no files. It sets `result` to a JSON-safe dict:

  {prefix, model, revit_year, timestamp, path, matched,
   materials: [{id, name, shading: {r, g, b} or None,
                shading_from_render_appearance: bool, transparency: int,
                surface_foreground: {pattern, pattern_id, color: {r, g, b} or None},
                surface_background: {pattern, pattern_id, color: {r, g, b} or None},
                cut_foreground: {pattern, pattern_id, color} or None,
                cut_background: {pattern, pattern_id, color} or None}],
   used_in_type_structure: [int, ...], used_in_family: [int, ...],
   used_in_segment: [int, ...],
   type_structure_checked: {floor_types, wall_types, roof_types, ceiling_types,
                            family_symbols},
   segments_checked: {"<Class name>": count, ...},
   not_checked: [str, ...]}

Optional inputs (dict): {"prefix": "Floor Finish"} (required, case-insensitive).
The unused check is scoped on purpose: it checks compound-structure layers of
floor, wall, roof and ceiling types first, then material parameters of family
types, then the material of pipe segments (and duct segments, when this Revit
build has the class). A segment holds its material in `Segment.MaterialId`,
not in a parameter. Not verified in Revit. It does NOT scan the full model.
`not_checked` lists what it skipped, so the answer to "which materials are unused" stays honest about its scope.
"""

# Change this when the script changes. The result returns it as `scriptVersion`, so a run of an
# old or retyped copy shows a different value than the file.
SCRIPT_VERSION = "2026-12-12"
import datetime
import sys

from pyrevit.api import DB

try:
    INPUTS = inputs  # noqa: F821  (injected by the agent runtime)
except NameError:
    INPUTS = None
if not isinstance(INPUTS, dict):
    INPUTS = {}

PREFIX = INPUTS.get("prefix", "")
if PREFIX is None:
    PREFIX = ""
PREFIX = PREFIX.strip()

NOT_CHECKED = [
    "materials assigned directly to model elements (element material parameters)",
    "painted faces (Paint tool)",
    "materials in linked models",
    "materials used only inside in-place families",
    "materials used only by appearance or material assets",
    "other references that are not parameters (only pipe and duct segments are read)",
]

# (namespace under Autodesk.Revit.DB, class name). Each class is an element type that
# holds its material in MaterialId. A build without a class skips it.
SEGMENT_CLASSES = (
    ("Plumbing", "PipeSegment"),
    ("Mechanical", "DuctSegment"),
)


def eid(element_id):
    """ElementId -> int. Revit 2024+ has .Value; 2023 and older only .IntegerValue."""
    if hasattr(element_id, "Value"):
        return int(element_id.Value)
    return int(element_id.IntegerValue)


IRONPYTHON = sys.platform == "cli"


def jsonable(value):
    """Make non-ASCII text survive the runtime's json.dumps on IronPython 2.7.

    IronPython's json encoder decodes every non-ASCII str as UTF-8 bytes and fails
    on names like 'Cafe' with an accent (ResultSerializationError). Handing it the
    UTF-8 bytes as latin-1 code points makes that decode return the real text.
    Tested live on Revit 2026 / IronPython 2.7.12. CPython needs no change.
    See am-model-health/scripts/model_health.py for the reason.
    """
    if isinstance(value, dict):
        return dict((jsonable(k), jsonable(v)) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if IRONPYTHON and isinstance(value, basestring):  # noqa: F821
        if any(ord(c) > 127 for c in value):
            return value.encode("utf-8").decode("latin-1")
    return value


def rgb(color):
    """DB.Color -> {"r","g","b"} ints. None stays None."""
    if color is None:
        return None
    try:
        return {"r": int(color.Red), "g": int(color.Green), "b": int(color.Blue)}
    except Exception:
        return None


def pattern_entry(pattern_id, pattern_color):
    """One pattern slot: {"pattern", "pattern_id", "color"}.

    The color is None when the material has no pattern: the stored color of
    an empty slot means nothing. The pattern name comes from the
    FillPatternElement; "<none>" when the id is not valid.
    """
    pid = eid(pattern_id) if pattern_id is not None else -1
    if pid <= 0:
        return {"pattern": "<none>", "pattern_id": -1, "color": None}
    name = "<none>"
    try:
        element = doc.GetElement(pattern_id)  # noqa: F821
        if element is not None:
            name = element.Name
    except Exception:
        pass
    return {"pattern": name, "pattern_id": pid, "color": rgb(pattern_color)}


def cut_entry(pattern_id, pattern_color):
    """One cut-pattern slot, or None when the material has no cut pattern."""
    pid = eid(pattern_id) if pattern_id is not None else -1
    if pid <= 0:
        return None
    return pattern_entry(pattern_id, pattern_color)


def safe_name(element):
    try:
        return element.Name
    except Exception:
        return "(no name)"


def safe_shading(material):
    """Shading color (Graphics color) of a material, or None when unreadable."""
    try:
        return rgb(material.Color)
    except Exception:
        return None


def safe_flag(material, name, default=False):
    try:
        return bool(getattr(material, name))
    except Exception:
        return default


def safe_int(material, name, default=None):
    try:
        return int(getattr(material, name))
    except Exception:
        return default


def collect_materials(prefix):
    """Materials whose name starts with prefix (case-insensitive)."""
    found = []
    needle = prefix.lower()
    for mat in DB.FilteredElementCollector(doc).OfClass(DB.Material):  # noqa: F821
        name = safe_name(mat)
        if not name.lower().startswith(needle):
            continue
        found.append({
            "id": eid(mat.Id),
            "name": name,
            "shading": safe_shading(mat),
            "shading_from_render_appearance": safe_flag(mat, "UseRenderAppearanceForShading"),
            "transparency": safe_int(mat, "Transparency"),
            "surface_foreground": pattern_entry(mat.SurfaceForegroundPatternId,
                                                mat.SurfaceForegroundPatternColor),
            "surface_background": pattern_entry(mat.SurfaceBackgroundPatternId,
                                                mat.SurfaceBackgroundPatternColor),
            "cut_foreground": cut_entry(mat.CutForegroundPatternId,
                                        mat.CutForegroundPatternColor),
            "cut_background": cut_entry(mat.CutBackgroundPatternId,
                                        mat.CutBackgroundPatternColor),
        })
    found.sort(key=lambda m: m["name"].lower())
    return found


def structure_material_ids():
    """Material ids in compound-structure layers of floor/wall/roof/ceiling types.

    Returns (ids, counts). A type without a compound structure adds nothing.
    """
    ids = set()
    counts = {}
    for cls, key in ((DB.FloorType, "floor_types"), (DB.WallType, "wall_types"),
                     (DB.RoofType, "roof_types"), (DB.CeilingType, "ceiling_types")):
        n = 0
        for t in DB.FilteredElementCollector(doc).OfClass(cls):  # noqa: F821
            n += 1
            try:
                cs = t.GetCompoundStructure()
            except Exception:
                cs = None
            if cs is None:
                continue
            try:
                layers = cs.GetLayers()
            except Exception:
                continue
            for layer in layers:
                try:
                    mid = layer.MaterialId
                except Exception:
                    continue
                if mid is not None and eid(mid) > 0:
                    ids.add(eid(mid))
        counts[key] = n
    return ids, counts


def material_spec_types():
    """(new, old): the Material data type for each API generation, None when this Revit build lacks it.

    new = DB.SpecTypeId.Reference.Material (a ForgeTypeId, Revit 2022 and later).
    old = DB.ParameterType.Material (an enum, removed in Revit 2023).
    """
    new = None
    old = None
    try:
        new = DB.SpecTypeId.Reference.Material
    except AttributeError:
        pass
    try:
        old = DB.ParameterType.Material
    except AttributeError:
        pass
    return new, old


def is_material_parameter(definition, new_spec, old_spec):
    """True or False when the parameter data type is read, None when this Revit build cannot tell.

    GetDataType() and SpecTypeId first. ParameterType only on a build without GetDataType.
    """
    getter = getattr(definition, "GetDataType", None)
    if getter is not None and new_spec is not None:
        return getter() == new_spec
    if old_spec is not None and hasattr(definition, "ParameterType"):
        return definition.ParameterType == old_spec
    return None


def family_material_ids():
    """Material ids in material parameters of family types (FamilySymbol).

    Returns (ids, symbol_count, unreadable). A family type parameter of type Material
    holds the material the family uses for that part. `unreadable` counts the parameters
    whose data type this Revit build could not read (neither API worked); they add nothing.
    """
    ids = set()
    n = 0
    unreadable = 0
    new_spec, old_spec = material_spec_types()
    for sym in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).WhereElementIsElementType():  # noqa: F821
        n += 1
        try:
            params = sym.Parameters
        except Exception:
            continue
        for p in params:
            try:
                if p.Definition is None:
                    continue
                kind = is_material_parameter(p.Definition, new_spec, old_spec)
                if kind is None:
                    unreadable += 1
                    continue
                if not kind:
                    continue
                if not p.HasValue:
                    continue
                mid = p.AsElementId()
            except Exception:
                continue
            if mid is not None and eid(mid) > 0:
                ids.add(eid(mid))
    return ids, n, unreadable


def segment_material_ids(segments):
    """Material ids that pipe or duct segment types use (Segment.MaterialId).

    Returns (ids, count). A segment that cannot be read adds nothing.
    """
    ids = set()
    n = 0
    for seg in segments:
        n += 1
        try:
            mid = seg.MaterialId
        except Exception:
            continue
        if mid is not None and eid(mid) > 0:
            ids.add(eid(mid))
    return ids, n


def segment_class_list():
    """[(label, class)] for the segment classes this Revit build has."""
    found = []
    for ns, name in SEGMENT_CLASSES:
        try:
            # pythonnet (CPython 3) needs the sub-namespace imported before getattr.
            __import__("Autodesk.Revit.DB." + ns)
            cls = getattr(getattr(DB, ns), name)
        except Exception:
            continue
        found.append((name, cls))
    return found


def read_segment_materials():
    """Material ids of all segment types, and a count per class that was read.

    A class that the build lacks, or that the collector refuses, is left out of
    the counts and named in the second return value.
    """
    ids = set()
    counts = {}
    skipped = []
    labels = [name for ns, name in SEGMENT_CLASSES]
    found = dict(segment_class_list())
    for name in labels:
        cls = found.get(name)
        if cls is None:
            skipped.append(name)
            continue
        try:
            items = list(DB.FilteredElementCollector(doc).OfClass(cls))  # noqa: F821
        except Exception:
            skipped.append(name)
            continue
        got, n = segment_material_ids(items)
        ids |= got
        counts[name] = n
    return ids, counts, skipped


if doc is None or doc.IsFamilyDocument:  # noqa: F821
    result = {"error": "no_project_document",
              "message": "Open a Revit project (.rvt), not a family, then run again."}
elif not PREFIX:
    result = {"error": "no_prefix",
              "message": "Give a name prefix, for example \"Floor Finish\"."}
else:
    materials = collect_materials(PREFIX)
    used_type, checked = structure_material_ids()
    used_family, symbol_count, family_unreadable = family_material_ids()
    checked["family_symbols"] = symbol_count
    used_segment, segment_counts, segment_skipped = read_segment_materials()
    not_checked = list(NOT_CHECKED)
    if family_unreadable:
        not_checked.append("family Material parameters: %d parameters could not be read (neither GetDataType nor ParameterType worked in this Revit build)" % family_unreadable)
    for name in segment_skipped:
        not_checked.append("segment class %s could not be loaded in this Revit session (not read)" % name)
    result = {
        "prefix": PREFIX,
        "model": doc.Title,  # noqa: F821
        "revit_year": str(app.VersionNumber),  # noqa: F821
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "path": doc.PathName or "",  # noqa: F821
        "matched": len(materials),
        "materials": materials,
        "used_in_type_structure": sorted(used_type),
        "used_in_family": sorted(used_family),
        "used_in_segment": sorted(used_segment),
        "type_structure_checked": checked,
        "segments_checked": segment_counts,
        "not_checked": not_checked,
    }
    result = jsonable(result)
    unused = len([m for m in materials
                  if m["id"] not in used_type and m["id"] not in used_family
                  and m["id"] not in used_segment])
    print("am-material-audit: %d materials starting with %r, %d unused (scoped check)" % (
        len(materials), PREFIX, unused))


# Stamp the version on the result (a dict in every normal path).
if isinstance(globals().get("result"), dict):
    result["scriptVersion"] = SCRIPT_VERSION
