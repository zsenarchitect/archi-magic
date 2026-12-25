# -*- coding: utf-8 -*-
"""am-rhino-area-report: READ-ONLY area report of the open Rhino 8 document, by layer.

Run with the rhino-mcp tool run_python (CPython 3 inside Rhino). Uses __rhino_doc__ only (never
scriptcontext.doc or rhinoscriptsyntax). Prints ONE JSON object to stdout; changes nothing.

What counts as an area:
  - closed planar curves (outlines),
  - planar surfaces: a Brep or Extrusion with ONE planar face (a polysurface is skipped: its total
    surface area is not a floor area),
  - hatches (unless include_hatches is false).
An open or non-planar curve, a polysurface or a non-planar surface is skipped with a reason. Other
object types (blocks, meshes, SubD, text, points, dimensions, lights) are counted in "not_read".

One outline that is drawn more than once on one layer counts once ("duplicates"). An outline inside
another outline in the same plane is reported ("nested", "across_layers"), and so are two outlines
on one place that are not duplicates ("same_outline"). The total then waits for the "nested" input.
Outlines that cross, or that go around a hole of their parent, are in "overlaps". Only "separate"
gives a total then.

Optional inputs: put a line `INPUTS = {...}` before this script.
  group_key        user text key to group by inside each layer, for example "Room" (default: none)
  include_hatches  true/false (default true)
  include_hidden   true/false (default false: hidden objects are skipped)
  layers           list of layer full paths; only these and their sublayers (default: all)
  max_skipped_ids  cap on listed skipped ids (default 50)
  nested           "separate" (add every outline) or "subtract" (an inner outline on the same layer
                   is a hole). No value: not decided, so no total when outlines are nested.

The pure functions at the top have no Rhino imports (tests/test_rhino_area_report.py).
"""
import itertools
import json

INPUTS = globals().get("INPUTS") or {}
# Rhino can print its own lines to stdout (seen live: "Creating meshes... Press Esc to cancel"),
# so the result is the ONE line that starts with this prefix. Parse the JSON after it.
RESULT_PREFIX = "AM_RESULT "

SQFT_PER_SQM = 10.763910416709722
BASIS = "Sum of closed planar outlines, planar faces and hatches. This is not a floor area."
KIND_ORDER = {"curve": 0, "surface": 1, "hatch": 2}


def to_m2(area_doc_units, meters_per_unit):
    """Area in document units squared -> square meters."""
    return area_doc_units * meters_per_unit * meters_per_unit


def m2_to_ft2(m2):
    return m2 * SQFT_PER_SQM


def layer_selected(path, wanted):
    """True when no filter is given, or path is a wanted layer or one of its sublayers."""
    if not wanted:
        return True
    return any(path == w or path.startswith(w + "::") for w in wanted)


def summarize(items, meters_per_unit):
    """items: list of {"layer", "group", "area"} in document units.
    Returns rows sorted by layer then group, plus totals."""
    acc = {}
    for it in items:
        key = (it["layer"], it.get("group") or "")
        a = acc.setdefault(key, {"count": 0, "area": 0.0})
        a["count"] += 1
        a["area"] += it["area"]
    rows = []
    for (layer, group) in sorted(acc):
        a = acc[(layer, group)]
        m2 = to_m2(a["area"], meters_per_unit)
        rows.append({"layer": layer, "group": group, "count": a["count"],
                     "area_doc_units": round(a["area"], 4),
                     "area_m2": round(m2, 3), "area_ft2": round(m2_to_ft2(m2), 2)})
    total_doc = sum(a["area"] for a in acc.values())
    total_m2 = to_m2(total_doc, meters_per_unit)
    totals = {"count": sum(a["count"] for a in acc.values()), "area_doc_units": round(total_doc, 4),
              "area_m2": round(total_m2, 3), "area_ft2": round(m2_to_ft2(total_m2), 2)}
    return rows, totals


def csv_table(rows, unit_label):
    """Header and rows for the CSV the agent writes (it quotes fields itself)."""
    header = ["layer", "group", "count", "area_%s2" % unit_label, "area_m2", "area_ft2"]
    return header, [[r["layer"], r["group"], r["count"], r["area_doc_units"], r["area_m2"], r["area_ft2"]] for r in rows]


def area_slack(bbox, tol):
    """The area change when an outline of this size moves by tol."""
    return tol * 2.0 * sum(bbox[i + 3] - bbox[i] for i in range(3))


def _duplicate(one, two, tol):
    return (one["layer"] == two["layer"]
            and abs(one["area"] - two["area"]) <= area_slack(one["bbox"], tol)
            and all(abs(p - q) <= tol for p, q in zip(one["centroid"], two["centroid"]))
            and all(abs(p - q) <= tol for p, q in zip(one["bbox"], two["bbox"])))


def drop_duplicates(items, tol):
    """One outline on one layer counts once. Keeps the curve, else the surface, else the hatch."""
    found = []
    for it in items:
        for members in found:
            if _duplicate(members[0], it, tol):
                members.append(it)
                break
        else:
            found.append([it])
    kept, duplicates = {}, []
    for members in found:
        keep = min(members, key=lambda m: KIND_ORDER[m["kind"]])
        others = [m for m in members if m is not keep]
        if others:
            groups = [m["group"] for m in others if m["group"]]
            if not keep["group"] and groups:
                keep = dict(keep, group=groups[0])
            duplicates.append({"kept": keep["id"], "left_out": [m["id"] for m in others]})
        kept[keep["id"]] = keep
    return [kept[it["id"]] for it in items if it["id"] in kept], duplicates


def find_nested(items):
    """Direct children of each outline, inside one layer."""
    layer = dict((it["id"], it["layer"]) for it in items)
    same = dict((it["id"], [p for p in it["inside"] if layer.get(p) == it["layer"]]) for it in items)
    children = {}
    for it in items:
        containers = same[it["id"]]
        direct = [p for p in containers if not any(p in same[q] for q in containers)]
        if direct:
            children.setdefault(direct[0], []).append(it["id"])
    return [{"outer": it["id"], "inner": children[it["id"]]} for it in items if it["id"] in children]


def apply_nested(items, nested, mode):
    """"subtract": an outline at an odd depth is a hole (no row). An outline at an even depth gives
    its area less the area of its direct children. Any other mode keeps the items as they are."""
    if mode != "subtract":
        return list(items)
    area = dict((it["id"], it["area"]) for it in items)
    children = dict((n["outer"], n["inner"]) for n in nested)
    parent = dict((c, n["outer"]) for n in nested for c in n["inner"])
    out = []
    for it in items:
        depth, node = 0, it["id"]
        while node in parent:
            depth, node = depth + 1, parent[node]
        if depth % 2 == 0:
            out.append(dict(it, area=it["area"] - sum(area[c] for c in children.get(it["id"], []))))
    return out


def across_layers(items):
    """Count the outlines that are inside an outline on another layer."""
    layer = dict((it["id"], it["layer"]) for it in items)
    pairs = {}
    for it in items:
        for outer in it["inside"]:
            if layer[outer] != it["layer"]:
                key = (layer[outer], it["layer"])
                pairs[key] = pairs.get(key, 0) + 1
    return [{"outer_layer": o, "inner_layer": i, "count": pairs[(o, i)]} for (o, i) in sorted(pairs)]


def total_status(mode, nested, across, same_outline, overlaps=()):
    """"ask_nested" when the sum depends on a choice that the user did not make, or cannot make
    with "subtract" (outlines on two layers, two outlines on one place, or overlaps)."""
    if mode == "separate":
        return "ok"
    if mode == "subtract":
        return "ask_nested" if across or same_outline or overlaps else "ok"
    return "ask_nested" if nested or across or same_outline or overlaps else "ok"


def fill_inside(G, items, shapes, tol):
    """Fill item["inside"] for outlines in one plane. shapes[id] is (outer loop, inner loops).
    Returns (pairs with the same outer loop, pairs that "subtract" cannot count)."""
    def area_of(curve):
        amp = G.AreaMassProperties.Compute(curve)
        return amp.Area if amp else 0.0

    def inner_point(curve, plane):
        """A point inside the outline, or None. The centre of an L can be outside the L."""
        def is_inside(point):
            return curve.Contains(point, plane, tol) == G.PointContainment.Inside

        amp = G.AreaMassProperties.Compute(curve)
        if amp and is_inside(amp.Centroid):
            return amp.Centroid
        box = curve.GetBoundingBox(True)
        axes = [[lo + (hi - lo) * (k + 0.5) / 16 for k in range(16)] if hi - lo > tol else [lo]
                for lo, hi in zip((box.Min.X, box.Min.Y, box.Min.Z), (box.Max.X, box.Max.Y, box.Max.Z))]
        for xyz in itertools.product(*axes):
            point = plane.ClosestPoint(G.Point3d(*xyz))
            if is_inside(point):
                return point
        return None

    def relate(one, two, plane, slack):
        """(relation, common area). The relation is "same", "first_in" (one is inside two),
        "second_in", "cross", "unclear" or None."""
        rel = G.Curve.PlanarClosedCurveRelationship(one, two, plane, tol)
        if rel == G.RegionContainment.Disjoint:
            return None, None
        area_one, area_two = area_of(one), area_of(two)
        if rel == G.RegionContainment.AInsideB:
            shared = area_one
        elif rel == G.RegionContainment.BInsideA:
            shared = area_two
        else:  # the loops touch or cross: measure the common region
            common = list(G.Curve.CreateBooleanIntersection(one, two, tol) or [])
            if not common:
                # The loops only touch, or Rhino could not make the region. Test a point of one.
                small, large = (one, two) if area_one <= area_two else (two, one)
                point = inner_point(small, plane)
                inside = point is not None and large.Contains(point, plane, tol) == G.PointContainment.Inside
                return ("unclear" if inside else None), None
            shared = sum(area_of(c) for c in common)
        first = abs(shared - area_one) <= slack
        second = abs(shared - area_two) <= slack
        if first and second:
            return "same", shared
        if first or second:
            return ("first_in" if first else "second_in"), shared
        return ("cross" if shared > slack else None), shared

    def boxes_meet(a, b):
        # flat outlines have no depth on one axis, so ask for more than tol on two axes
        extents = [min(a[i + 3], b[i + 3]) - max(a[i], b[i]) for i in range(3)]
        return min(extents) >= -tol and len([e for e in extents if e > tol]) >= 2

    def pair(one, two, kind, shared):
        return {"ids": [one["id"], two["id"]], "layers": [one["layer"], two["layer"]], "kind": kind,
                "shared_area_doc_units": None if shared is None else round(shared, 4)}

    planes = dict((it["id"], shapes[it["id"]][0].TryGetPlane(tol)) for it in items)
    same, overlaps = [], []
    for index, one in enumerate(items):
        for two in items[index + 1:]:
            if not boxes_meet(one["bbox"], two["bbox"]):
                continue
            (ok_one, plane), (ok_two, other) = planes[one["id"]], planes[two["id"]]
            if not (ok_one and ok_two and plane.Normal.IsParallelTo(other.Normal) != 0
                    and abs(plane.DistanceTo(other.Origin)) <= tol):
                continue
            slack = min(area_slack(one["bbox"], tol), area_slack(two["bbox"], tol))
            rel, shared = relate(shapes[one["id"]][0], shapes[two["id"]][0], plane, slack)
            if rel == "same":
                same.append({"ids": [one["id"], two["id"]], "layers": [one["layer"], two["layer"]]})
            elif rel in ("cross", "unclear"):
                overlaps.append(pair(one, two, rel, shared))
            elif rel:
                child, parent = (one, two) if rel == "first_in" else (two, one)
                # an outline in a hole of the parent is not in the area of the parent
                loop = shapes[child["id"]][0]
                holes = [(hole, relate(loop, hole, plane, slack)) for hole in shapes[parent["id"]][1]]
                if any(r in ("same", "first_in") for _, (r, _) in holes):
                    continue
                child["inside"].append(parent["id"])
                # A parent hole that a hole of the child also covers is not taken twice.
                twice = [found for hole, found in holes
                         if not any(relate(hole, cut, plane, slack)[0] in ("same", "first_in")
                                    for cut in shapes[child["id"]][1])]
                areas = [area for r, area in twice if r in ("second_in", "cross")]
                if areas:  # "subtract" takes this hole area twice
                    overlaps.append(pair(parent, child, "around_hole", sum(areas)))
                elif any(r == "unclear" for r, _ in twice):
                    overlaps.append(pair(parent, child, "unclear", None))
    return same, overlaps


UNIT_LABELS = {"Millimeters": "mm", "Centimeters": "cm", "Meters": "m", "Inches": "in", "Feet": "ft"}


def main(doc):
    import Rhino
    D = Rhino.DocObjects
    G = Rhino.Geometry
    group_key = INPUTS.get("group_key") or ""
    include_hatches = INPUTS.get("include_hatches", True) is not False
    include_hidden = bool(INPUTS.get("include_hidden", False))
    wanted = list(INPUTS.get("layers") or [])
    max_ids = int(INPUTS.get("max_skipped_ids") or 50)
    mode = INPUTS.get("nested")
    mode = mode if mode in ("separate", "subtract") else None

    unit_name = str(doc.ModelUnitSystem)
    mpu = Rhino.RhinoMath.UnitScale(doc.ModelUnitSystem, Rhino.UnitSystem.Meters)
    tol = doc.ModelAbsoluteTolerance

    settings = D.ObjectEnumeratorSettings()
    settings.HiddenObjects = include_hidden
    settings.LockedObjects = True
    settings.IncludeLights = True  # off by default; lights belong in "not_read"
    items, skipped, shapes, not_read = [], {}, {}, {}

    def skip(reason, obj):
        s = skipped.setdefault(reason, [])
        s.append(str(obj.Id))

    for o in doc.Objects.GetObjectList(settings):
        layer = doc.Layers[o.Attributes.LayerIndex].FullPath
        if not layer_selected(layer, wanted):
            continue
        g = o.Geometry
        amp, outer, holes, kind = None, None, [], ""
        if isinstance(g, G.Curve):
            if not g.IsClosed:
                skip("open curve", o); continue
            if not g.IsPlanar(tol):
                skip("closed curve not planar", o); continue
            amp = G.AreaMassProperties.Compute(g)
            outer, kind = g, "curve"
        elif isinstance(g, (G.Brep, G.Extrusion)):
            b = g.ToBrep() if isinstance(g, G.Extrusion) else g
            if b is None or b.Faces.Count != 1:
                skip("polysurface (use one planar surface or a closed curve)", o); continue
            if not b.Faces[0].IsPlanar(tol):
                skip("surface not planar", o); continue
            amp = G.AreaMassProperties.Compute(b)
            face = b.Faces[0]
            outer, kind = face.OuterLoop.To3dCurve(), "surface"
            holes = [lp.To3dCurve() for lp in face.Loops if lp.LoopType == G.BrepLoopType.Inner]
        elif isinstance(g, G.Hatch):
            if not include_hatches:
                skip("hatch (include_hatches is false)", o); continue
            amp = G.AreaMassProperties.Compute(g)
            loops = list(g.Get3dCurves(True) or [])
            outer, kind = (loops[0] if loops else None), "hatch"
            holes = list(g.Get3dCurves(False) or [])
        else:
            name = str(o.ObjectType)
            not_read[name] = not_read.get(name, 0) + 1
            continue
        if not amp:
            skip("area could not be computed", o); continue
        if outer is None:
            skip("outline could not be read", o); continue
        box, c = outer.GetBoundingBox(True), amp.Centroid
        group = o.Attributes.GetUserString(group_key) if group_key else ""
        ident = str(o.Id)
        shapes[ident] = (outer, holes)
        items.append({"id": ident, "layer": layer, "group": group or "", "area": amp.Area, "kind": kind,
                      "centroid": (c.X, c.Y, c.Z), "inside": [],
                      "bbox": (box.Min.X, box.Min.Y, box.Min.Z, box.Max.X, box.Max.Y, box.Max.Z)})

    items, duplicates = drop_duplicates(items, tol)
    if group_key:
        for it in items:
            it["group"] = it["group"] or "(no %s)" % group_key
    same_outline, overlaps = fill_inside(G, items, shapes, tol)
    nested = find_nested(items)
    across = across_layers(items)
    status = total_status(mode, nested, across, same_outline, overlaps)
    counted = apply_nested(items, nested, mode)
    # A negative area shows an overlap that Rhino did not report.
    negative = any(it["area"] < -area_slack(it["bbox"], tol) for it in counted)
    if negative:
        status = "ask_nested"

    label = UNIT_LABELS.get(unit_name, unit_name)
    rows, totals = summarize(counted, mpu)
    header, csv_rows = csv_table(rows, label)
    if status == "ask_nested":
        totals = None
        # With "subtract", the rows of each layer stay correct unless one layer has a pair in doubt.
        if mode != "subtract" or negative or any(
                p["layers"][0] == p["layers"][1] for p in same_outline + overlaps):
            rows, csv_rows = None, None
    return {
        "status": "ok", "document": doc.Name or "(unsaved)", "units": unit_name, "unit_label": label,
        "group_key": group_key, "basis": BASIS, "rows": rows, "totals": totals,
        "total_status": status, "duplicates": duplicates, "nested": nested,
        "across_layers": across, "same_outline": same_outline, "overlaps": overlaps,
        "not_read": not_read,
        "skipped": dict((k, {"count": len(v), "ids": v[:max_ids]}) for k, v in skipped.items()),
        "header": header, "csv_rows": csv_rows,
    }


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))
    except Exception as ex:  # report, never crash silently
        import traceback
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex),
                          "traceback": traceback.format_exc()}))
