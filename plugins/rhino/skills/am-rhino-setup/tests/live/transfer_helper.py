#! python 3
# -*- coding: utf-8 -*-
"""Live Rhino harness: helper steps for the am-revit2rhino and am-rhino2revit cases (issue #381).

transfer_cases.py copies this file to a work folder and replaces the three lines below.
It runs only in the Rhino that run_live.py started. It writes <OUT_BASE>.json.
  STEP "id_map":      make data-map.json for the tag script from the objects that
                      rhino_read_for_revit.py wrote. Adds one Rhino id that does not exist.
  STEP "doc_check":   read back the tags, count the open document and the mesh target file.
  STEP "dwg_fixture": write data-source.dwg (meters, two lines) from a headless document.
"""
import io
import json
import os
import traceback

OUT_BASE = r"C:\temp\am-rhino-live-helper"
STEP = "id_map"
WORK = r"C:\temp"

MISSING_ID = "00000000-0000-0000-0000-000000000001"
FIRST_REVIT_ID = 700001  # synthetic
TAG_KEY = "revit_directshape_id"
# Two lines: the box is 3 x 4 x 12, so its diagonal is 13.
DWG_LINES = [((30, 0, 0), (33, 4, 0)), ((33, 4, 0), (33, 4, 12))]


def make_id_map(objects):
    """{rhino_id: synthetic Revit id} for the read objects, plus one missing id."""
    ids = sorted(o["rhino_id"] for o in objects) + [MISSING_ID]
    return dict((rid, FIRST_REVIT_ID + n) for n, rid in enumerate(ids))


def _read(path):
    with io.open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def _write(path, value):
    text = json.dumps(value, indent=2, sort_keys=True, default=str)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


def id_map(doc):
    objects = _read(os.path.join(WORK, "data-read-meshes.json"))["objects"]
    mapping = make_id_map(objects)
    _write(os.path.join(WORK, "data-map.json"), mapping)
    return {"mapped": len(mapping)}


def doc_check(doc):
    import Rhino
    import System
    settings = Rhino.DocObjects.ObjectEnumeratorSettings()
    settings.HiddenObjects = True
    settings.LockedObjects = True
    wrong = []
    tagged = 0
    for rid, eid in sorted(_read(os.path.join(WORK, "data-map.json")).items()):
        if rid == MISSING_ID:
            continue
        obj = doc.Objects.FindId(System.Guid(rid))
        value = None if obj is None else obj.Attributes.GetUserString(TAG_KEY)
        if value == str(eid):
            tagged += 1
        else:
            wrong.append(rid)
    target = Rhino.FileIO.File3dm.Read(os.path.join(WORK, "data-mesh-target.3dm"))
    result = {"tagged": tagged, "wrong_tags": wrong,
              "objects": len(list(doc.Objects.GetObjectList(settings))),
              "target_objects": None, "target_unit": None}
    if target is not None:
        result["target_objects"] = len(target.Objects)
        result["target_unit"] = str(target.Settings.ModelUnitSystem).split(".")[-1]
        target.Dispose()
    return result


def dwg_fixture(doc):
    import Rhino
    G = Rhino.Geometry
    path = os.path.join(WORK, "data-source.dwg")
    hdoc = Rhino.RhinoDoc.CreateHeadless(None)
    try:
        hdoc.AdjustModelUnitSystem(Rhino.UnitSystem.Meters, False)
        for a, b in DWG_LINES:
            hdoc.Objects.AddLine(G.Point3d(*a), G.Point3d(*b))
        written = hdoc.Export(path)
    finally:
        hdoc.Dispose()
    if not written or not os.path.isfile(path):
        raise RuntimeError("Rhino did not write the DWG fixture")
    return {"dwg": path}


STEPS = {"id_map": id_map, "doc_check": doc_check, "dwg_fixture": dwg_fixture}

try:
    import Rhino
except ImportError:
    Rhino = None

if Rhino is not None:
    try:
        _payload = {"ok": True, "result": STEPS[STEP](Rhino.RhinoDoc.ActiveDoc)}
    except Exception:
        _payload = {"ok": False, "error": traceback.format_exc()}
    _write(OUT_BASE + ".json", _payload)
