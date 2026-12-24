# -*- coding: utf-8 -*-
"""am-revit2rhino, DWG route: import the DWG from Revit into Rhino 8. This CHANGES a document.

Run with the rhino-mcp tool run_python (the user approves the call). Put the inputs first:
  INPUTS = {"dwg_path": "C:/work/am-revit2rhino/view-export.dwg",
            "unit": "Millimeters",          the unit the DWG was written in (Revit TargetUnit)
            "target_path": None}             None: the open document. A full .3dm path: write
                                             into that file (headless; it must not be open).
The script refuses when the document unit is not "unit": it never scales a second time.
In the open document the import is one undo record ("am-revit2rhino import"), so one Undo
removes it. For target_path it opens the file headless (or makes a new file), imports, writes
the file with render meshes and reads it back.

Prints ONE line: AM_RESULT {json}
  {"status": "ok", "document", "unit", "added", "by_type": {...}, "bbox": {"min", "max"},
   "diagonal", "written": path or None, "readback_objects": n or None}
  or {"status": "units_differ" | "locked" | "bad_inputs" | "import_failed" | "error", ...}
Compare "diagonal" with the Revit box: transfer_units.py check-scale.

The pure helpers have no Rhino import, so tests load this file with plain Python.
The Rhino part runs only when __rhino_doc__ exists.
"""
import json
import os

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "
UNDO_NAME = "am-revit2rhino import"


def plain_unit(value):
    """'UnitSystem.Millimeters' or Millimeters -> 'Millimeters'."""
    text = str(value)
    return text.split(".")[-1]


def check_inputs(inp):
    """Return (dwg_path, unit, target_path) or raise ValueError."""
    dwg = (inp or {}).get("dwg_path")
    if not dwg or not dwg.lower().endswith(".dwg"):
        raise ValueError("INPUTS.dwg_path must be the full path of the .dwg file.")
    unit = (inp or {}).get("unit")
    if not unit:
        raise ValueError("INPUTS.unit is missing. Use the unit of the Revit export. Do not guess.")
    target = (inp or {}).get("target_path")
    if target is not None and not str(target).lower().endswith(".3dm"):
        raise ValueError("INPUTS.target_path must be a .3dm path or None.")
    return dwg, unit, target


def diagonal(box):
    if not box:
        return 0.0
    return sum((b - a) ** 2 for a, b in zip(box["min"], box["max"])) ** 0.5


def _box(geoms):
    import Rhino
    bb = Rhino.Geometry.BoundingBox.Empty
    for g in geoms:
        bb.Union(g.GetBoundingBox(True))
    if not bb.IsValid:
        return None
    return {"min": [bb.Min.X, bb.Min.Y, bb.Min.Z], "max": [bb.Max.X, bb.Max.Y, bb.Max.Z]}


def _all_objects(doc):
    """All objects, also hidden and locked ones. "for o in doc.Objects" skips hidden objects."""
    import Rhino
    settings = Rhino.DocObjects.ObjectEnumeratorSettings()
    settings.HiddenObjects = True
    settings.LockedObjects = True
    return list(doc.Objects.GetObjectList(settings))


def _import_into(doc, dwg):
    """Import the DWG into doc. Return the new objects."""
    import Rhino
    before = set(o.Id for o in _all_objects(doc))
    # Without options, an import into the open document waits for input at the command line.
    # The import does not convert units (seen on Rhino 8.30), so main() refuses a different unit.
    ok = doc.Import(dwg, Rhino.FileIO.FileDwgReadOptions().ToDictionary())
    new = [o for o in _all_objects(doc) if o.Id not in before]
    return ok, new


def _summary(new):
    by_type = {}
    for o in new:
        k = plain_unit(o.ObjectType)
        by_type[k] = by_type.get(k, 0) + 1
    box = _box([o.Geometry for o in new])
    return by_type, box


def main(doc):
    import Rhino
    try:
        dwg, unit, target = check_inputs(INPUTS)
    except ValueError as ex:
        return {"status": "bad_inputs", "error": str(ex)}
    if not os.path.isfile(dwg):
        return {"status": "bad_inputs", "error": "DWG not found: " + dwg}

    if target is None:
        doc_unit = plain_unit(doc.ModelUnitSystem)
        if doc_unit != unit:
            return {"status": "units_differ", "document_unit": doc_unit, "dwg_unit": unit,
                    "error": "The document is in %s and the DWG in %s. Nothing was imported." % (doc_unit, unit)}
        serial = doc.BeginUndoRecord(UNDO_NAME)
        try:
            ok, new = _import_into(doc, dwg)
        finally:
            doc.EndUndoRecord(serial)
        doc.Views.Redraw()
        if not ok and not new:
            return {"status": "import_failed", "error": "Rhino did not import " + dwg}
        by_type, box = _summary(new)
        return {"status": "ok", "document": doc.Name or "(unsaved)", "unit": doc_unit, "added": len(new),
                "by_type": by_type, "bbox": box, "diagonal": diagonal(box), "written": None,
                "readback_objects": None, "undo": UNDO_NAME}

    # Write into a file (headless). Never into an open file.
    if os.path.exists(target + ".rhl"):
        return {"status": "locked", "error": "The target file is open in Rhino (%s.rhl exists). Nothing was written." % target}
    if os.path.exists(target):
        hdoc = Rhino.RhinoDoc.OpenHeadless(target)
    else:
        hdoc = Rhino.RhinoDoc.CreateHeadless(None)
        hdoc.AdjustModelUnitSystem(getattr(Rhino.UnitSystem, unit), False)
    try:
        doc_unit = plain_unit(hdoc.ModelUnitSystem)
        if doc_unit != unit:
            return {"status": "units_differ", "document_unit": doc_unit, "dwg_unit": unit,
                    "error": "The target file is in %s and the DWG in %s. Nothing was written." % (doc_unit, unit)}
        ok, new = _import_into(hdoc, dwg)
        if not ok and not new:
            return {"status": "import_failed", "error": "Rhino did not import " + dwg}
        mp = hdoc.GetMeshingParameters(hdoc.MeshingParameterStyle)
        for o in new:
            o.CreateMeshes(Rhino.Geometry.MeshType.Render, mp, False)
        by_type, box = _summary(new)
        opts = Rhino.FileIO.FileWriteOptions()
        opts.IncludeRenderMeshes = True
        opts.SuppressDialogBoxes = True
        written = hdoc.Write3dmFile(target, opts)
    finally:
        hdoc.Dispose()
    back = Rhino.FileIO.File3dm.Read(target)
    count = len(back.Objects) if back is not None else None
    back_unit = plain_unit(back.Settings.ModelUnitSystem) if back is not None else None
    if back is not None:
        back.Dispose()
    return {"status": "ok" if written else "import_failed", "document": os.path.basename(target), "unit": back_unit,
            "added": len(new), "by_type": by_type, "bbox": box, "diagonal": diagonal(box),
            "written": target if written else None, "readback_objects": count}


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))  # noqa: F821
    except Exception as ex:
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex)}))
