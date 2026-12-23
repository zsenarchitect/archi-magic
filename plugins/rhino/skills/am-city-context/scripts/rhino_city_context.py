"""Build Rhino city context from an am-city-context spec JSON.

Run inside Rhino through the rhino-mcp `run_python` tool, the same way
as am-rhino-surface-pattern: set INPUTS, then exec this file. The one
output line starts with `AM_RESULT ` and holds JSON.

INPUTS:
  {"mode": "preview", "spec_path": "<path to context.json>"}
  {"mode": "apply",   "spec_path": "...", "expect_buildings": <n>}

Preview changes nothing. Apply adds solids and flat shapes on new
`context/...` layers in one Undo step. It never changes existing
objects. Building color shows the height source: solid for measured
(tag, lidar), pale for estimated (levels, vlm_floors, ms_prior,
default). Each building keeps OSM id and height source as user text.

NOT verified in live Rhino yet. See references/desktop-acceptance.md.
"""
import json

try:
    import Rhino
    import scriptcontext as sc
    from Rhino.Geometry import (Brep, Curve, Extrusion, Plane, Point3d,
                                PolylineCurve, Vector3d)
    from Rhino.DocObjects import ObjectAttributes
    from System.Drawing import Color
    IN_RHINO = True
except Exception:  # syntax check and unit tests outside Rhino
    IN_RHINO = False

COLORS = {
    "tag": (120, 130, 140), "lidar": (110, 140, 160),
    "levels": (190, 200, 210), "vlm_floors": (200, 205, 190),
    "ms_prior": (215, 205, 180), "default": (230, 220, 200),
}


def load_spec(path):
    with open(path, encoding="utf-8") as f:
        spec = json.load(f)
    if spec.get("meta", {}).get("kind") != "am-city-context":
        raise ValueError("not an am-city-context spec: %s" % path)
    return spec


def preview(spec):
    m = spec["meta"]
    return {"status": "ok", "mode": "preview",
            "counts": m["counts"], "height_sources": m["height_sources"],
            "estimated_share": m["estimated_share"],
            "attribution": m["attribution"], "hint": m.get("hint")}


def _layer(doc, path):
    idx = doc.Layers.FindByFullPath(path, -1)
    if idx >= 0:
        return idx
    parent, _, name = path.rpartition("/")
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    if parent:
        layer.ParentLayerId = doc.Layers[_layer(doc, parent)].Id
    return doc.Layers.Add(layer)


def _curve(ring, z):
    pts = [Point3d(x, y, z) for x, y in ring]
    return PolylineCurve(pts)


def _attrs(doc, layer_path, color=None, user_text=None):
    a = ObjectAttributes()
    a.LayerIndex = _layer(doc, layer_path)
    if color:
        a.ObjectColor = Color.FromArgb(*color)
        a.ColorSource = Rhino.DocObjects.ObjectColorSource.ColorFromObject
    for k, v in (user_text or {}).items():
        if v is not None:
            a.SetUserString(k, str(v))
    return a


def apply(spec, expect_buildings=None):
    doc = sc.doc
    if expect_buildings is not None and \
            expect_buildings != len(spec["buildings"]):
        return {"status": "changed",
                "problems": ["Spec changed after preview. Preview again."]}
    added = {"buildings": 0, "roads": 0, "water": 0, "green": 0, "trees": 0}
    failed = 0
    undo = doc.BeginUndoRecord("am-city-context")
    try:
        for b in spec["buildings"]:
            try:
                curves = [_curve(r, b.get("base_m", 0.0)) for r in b["rings"]]
                curves += [_curve(h, b.get("base_m", 0.0))
                           for h in b.get("holes", [])]
                faces = Brep.CreatePlanarBreps(curves, doc.ModelAbsoluteTolerance)
                if not faces:
                    failed += 1
                    continue
                height = b["height_m"] - b.get("base_m", 0.0)
                attrs = _attrs(
                    doc, b["layer"], COLORS.get(b["height_source"]),
                    {"osm_id": b["id"], "height_source": b["height_source"],
                     "height_m": b["height_m"],
                     "height_range_m": "%s-%s" % (b["height_low_m"],
                                                  b["height_high_m"])})
                for face in faces:
                    solid = face.Faces[0].CreateExtrusion(
                        Curve.CreateControlPointCurve(
                            [Point3d(0, 0, 0), Point3d(0, 0, height)]), True)
                    if solid and doc.Objects.AddBrep(solid, attrs):
                        added["buildings"] += 1
                    else:
                        failed += 1
            except Exception:
                failed += 1
        for group, key in (("roads", "roads"), ("water", "water"),
                           ("green", "green")):
            for item in spec.get(group, []):
                pts = item.get("ring") or item.get("points") or []
                if len(pts) < 2:
                    continue
                curve = _curve(pts, 0.0)
                attrs = _attrs(doc, item["layer"], None,
                               {"osm_id": item["id"]})
                if doc.Objects.AddCurve(curve, attrs):
                    added[key] += 1
        for t in spec.get("trees", []):
            attrs = _attrs(doc, "context/trees", (90, 140, 90),
                           {"osm_id": t["id"]})
            if doc.Objects.AddPoint(
                    Point3d(t["point"][0], t["point"][1], 0.0), attrs):
                added["trees"] += 1
        meta = spec["meta"]
        _layer(doc, "context/_meta")
        doc.Strings.SetString(
            "am-city-context",
            "origin %s,%s radius %sm query %s %s" % (
                meta["origin"]["lat"], meta["origin"]["lon"],
                meta["radius_m"], meta["query_date"], meta["attribution"]))
    finally:
        doc.EndUndoRecord(undo)
    doc.Views.Redraw()
    return {"status": "ok" if failed == 0 else "partial",
            "mode": "apply", "added": added, "failed": failed,
            "note": "One Undo removes all of it. Save the file to keep it."}


def run(inputs):
    if not IN_RHINO:
        return {"status": "stopped",
                "problems": ["Run this script inside Rhino (run_python)."]}
    spec = load_spec(inputs["spec_path"])
    if inputs.get("mode") == "apply":
        return apply(spec, inputs.get("expect_buildings"))
    return preview(spec)


if "INPUTS" in globals():
    print("AM_RESULT " + json.dumps(run(INPUTS)))  # noqa: F821
