#! python 3
# -*- coding: utf-8 -*-
"""Live Rhino harness fixture (issue #381). Builds known geometry in the harness document.

run_live.py copies this file to a work folder and replaces the OUT_BASE line.
Rhino runs it after the probe and the template job (both need the empty document)
and before the skill scripts.
The cases in transfer_cases.py also use these objects. It writes <OUT_BASE>.json with what it built.
It only changes the new, unsaved document that the harness started. It never
opens or saves a file, and it never touches a Rhino that the user opened.

The fixture, in meters:
  layers   AMLive, AMLive::Areas, AMLive::Empty, AMLive::Dup-A, AMLive::Dup_A
           (plus the Default layer of the new document; current layer AMLive::Areas).
           The other layers of a new document (Layer 01 to Layer 05) are removed.
  objects  a closed 10 x 5 rectangle curve on AMLive::Areas (area 50),
           a planar 4 x 3 surface on AMLive::Areas (area 12),
           one point on Default.
run_live.py holds the expected values (EXPECTED) and checks the skill results
against them. Keep the two in step: change one, change the other.
"""
import io
import json
import traceback

OUT_BASE = r"C:\temp\am-rhino-live-fixture"


def _text(value):
    if isinstance(value, bytes) and not isinstance(value, type(u"")):
        return value.decode("utf-8")
    return value


def write_result(payload, path):
    text = json.dumps(payload, indent=2, sort_keys=True, default=str)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(_text(text))


def add_layer(doc, name, parent_id=None):
    import Rhino
    layer = Rhino.DocObjects.Layer()
    layer.Name = name
    if parent_id is not None:
        layer.ParentLayerId = parent_id
    index = doc.Layers.Add(layer)
    if index < 0:
        raise RuntimeError("could not add layer %s" % name)
    return doc.Layers[index]


def remove_start_layers(doc):
    """Remove the empty layers that Rhino puts in a new document. Default stays."""
    if doc.Path or doc.Objects.Count:
        raise RuntimeError("the document is not the empty harness document")
    default_index = doc.Layers.FindByFullPath("Default", -1)
    if default_index < 0:
        raise RuntimeError("the new document has no Default layer")
    doc.Layers.SetCurrentLayerIndex(default_index, True)
    extra = [(l.Index, l.FullPath) for l in doc.Layers
             if not l.IsDeleted and l.Index != default_index]
    for index, path in extra:
        if not doc.Layers.Delete(index, True):
            raise RuntimeError("could not remove the start layer %s" % path)
    return default_index


def build(doc):
    import Rhino
    G = Rhino.Geometry
    # Units first, before any geometry exists, so nothing is scaled.
    doc.ModelUnitSystem = Rhino.UnitSystem.Meters
    default_index = remove_start_layers(doc)

    parent = add_layer(doc, "AMLive")
    areas = add_layer(doc, "Areas", parent.Id)
    add_layer(doc, "Empty", parent.Id)
    add_layer(doc, "Dup-A", parent.Id)
    add_layer(doc, "Dup_A", parent.Id)
    doc.Layers.SetCurrentLayerIndex(areas.Index, True)

    def attrs(layer_index):
        a = Rhino.DocObjects.ObjectAttributes()
        a.LayerIndex = layer_index
        return a

    rect = G.Rectangle3d(G.Plane.WorldXY, G.Point3d(0, 0, 0), G.Point3d(10, 5, 0))
    curve_id = doc.Objects.AddCurve(rect.ToNurbsCurve(), attrs(areas.Index))
    plane = G.Plane(G.Point3d(20, 0, 0), G.Vector3d.ZAxis)
    surface = G.PlaneSurface(plane, G.Interval(0, 4), G.Interval(0, 3))
    surface_id = doc.Objects.AddSurface(surface, attrs(areas.Index))
    point_id = doc.Objects.AddPoint(G.Point3d(0, 0, 1), attrs(default_index))
    for label, oid in (("rectangle curve", curve_id), ("planar surface", surface_id),
                       ("point", point_id)):
        if not oid or str(oid) == "00000000-0000-0000-0000-000000000000":
            raise RuntimeError("could not add the %s" % label)

    return {
        "ok": True,
        "units": str(doc.ModelUnitSystem),
        "objects": doc.Objects.Count,
        "layers": sorted(l.FullPath for l in doc.Layers if not l.IsDeleted),
        "current_layer": doc.Layers.CurrentLayer.FullPath,
    }


try:
    import Rhino
except ImportError:
    Rhino = None

if Rhino is not None:
    try:
        _payload = build(Rhino.RhinoDoc.ActiveDoc)
    except Exception:
        _payload = {"ok": False, "error": traceback.format_exc()}
    write_result(_payload, OUT_BASE + ".json")
