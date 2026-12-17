# -*- coding: utf-8 -*-
"""am-revit2rhino, DWG route: export the active Revit 3D view to one DWG file.

Run with the pyRevit agent tool run_query (read-only). It opens no transaction and changes no
element. Revit's own DWG export writes files only. Revit also writes a plot style file (.pcp)
next to the DWG; this script deletes the .pcp files that this export made, and no other file.

inputs: {"folder": "C:/work/am-revit2rhino",   absolute; the folder must exist
         "name": "view-export",                 file name without extension (made safe)
         "unit": "Millimeters"}                  Rhino unit of the target file (scale once, here)
Options: solids as ACIS solids, coordinates from the internal origin, target unit = "unit".

result = {"status": "ok", "document", "view", "dwg_path", "dwg_bytes", "unit", "export_unit",
          "deleted_pcp": [...], "bbox_ft": {"min": [x, y, z], "max": [x, y, z]}, "bbox_elements": n,
          "section_box": bool,
          "scriptVersion": "<SCRIPT_VERSION>"}
or {"status": "not_3d_view" | "bad_inputs" | "export_failed", "error": "..."}.
bbox_ft is the box of the model elements that the view shows, in Revit feet. Compare it with the
box in Rhino after the import (transfer_units.py check-scale).

The pure helpers at the top have no Revit import, so tests load this file with plain Python.
The Revit part runs only when the run_query globals doc and inputs exist.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import os

# Change this when the script changes. The result returns it as `scriptVersion`, so a run of an
# old or retyped copy shows a different value than the file.
SCRIPT_VERSION = "2026-12-11"

MAX_BBOX_ELEMENTS = 20000

DWG_EXPORT_UNITS = {
    "Millimeters": "Millimeter",
    "Centimeters": "Centimeter",
    "Meters": "Meter",
    "Inches": "Inch",
    "Feet": "Foot",
}


def safe_name(name):
    """A file name with only letters, digits, space, '-' and '_'. Never empty."""
    text = "".join(c if (c.isalnum() or c in "-_ ") else "_" for c in (name or "").strip())
    text = text.strip(" .")
    return text or "view-export"


def is_absolute(path):
    if not path:
        return False
    return os.path.isabs(path) or path[1:3] in (":/", ":\\") or path.startswith("\\\\")


def new_pcp_files(before, after, stem):
    """.pcp files that are in `after` and not in `before`, and whose name starts with stem.

    Revit names the plot style file after the export (for example <stem>.pcp). Only these
    files are deleted. A .pcp file that was there before the export is never touched.
    """
    old = set(n.lower() for n in before)
    out = []
    for n in sorted(after):
        low = n.lower()
        if low.endswith(".pcp") and low not in old and low.startswith(stem.lower()):
            out.append(n)
    return out


def union_box(boxes):
    """Union of boxes given as (min[3], max[3]). Return None when there is no box."""
    lo, hi = None, None
    for bmin, bmax in boxes:
        if lo is None:
            lo, hi = list(bmin), list(bmax)
            continue
        for i in range(3):
            lo[i] = min(lo[i], bmin[i])
            hi[i] = max(hi[i], bmax[i])
    if lo is None:
        return None
    return {"min": lo, "max": hi}


def check_inputs(inp):
    """Return (folder, stem, unit, export_unit) or raise ValueError with a plain message."""
    folder = (inp or {}).get("folder")
    if not is_absolute(folder):
        raise ValueError("inputs.folder must be an absolute folder path (not %TEMP%, not relative).")
    unit = (inp or {}).get("unit")
    if unit not in DWG_EXPORT_UNITS:
        raise ValueError("inputs.unit must be one of %s. Ask the user; do not guess."
                         % ", ".join(sorted(DWG_EXPORT_UNITS)))
    return folder, safe_name(inp.get("name")), unit, DWG_EXPORT_UNITS[unit]


def _run(doc, inp):
    from pyrevit.api import DB
    import System
    from System.Collections.Generic import List

    try:
        folder, stem, unit, export_unit = check_inputs(inp)
    except ValueError as ex:
        return {"status": "bad_inputs", "error": str(ex)}
    if not os.path.isdir(folder):
        return {"status": "bad_inputs", "error": "Folder does not exist: " + folder}

    view = doc.ActiveView
    if view is None or view.ViewType != DB.ViewType.ThreeD or view.IsTemplate:
        return {"status": "not_3d_view",
                "error": "The active view is not a 3D view. Ask the user to open the 3D view to send."}

    # Box of the model elements the view shows, in feet (for the scale check in Rhino).
    boxes = []
    count = 0
    collector = DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType()
    for el in collector:
        cat = el.Category
        if cat is None or cat.CategoryType != DB.CategoryType.Model:
            continue
        bb = el.get_BoundingBox(view)
        if bb is None:
            continue
        boxes.append(([bb.Min.X, bb.Min.Y, bb.Min.Z], [bb.Max.X, bb.Max.Y, bb.Max.Z]))
        count += 1
        if count >= MAX_BBOX_ELEMENTS:
            break
    bbox = union_box(boxes)
    section_box = False
    try:
        section_box = bool(view.IsSectionBoxActive)
    except Exception:
        pass

    opts = DB.DWGExportOptions()
    opts.ExportOfSolids = DB.SolidGeometry.ACIS
    opts.SharedCoords = False  # internal origin: the same frame as the Revit internal coordinates
    opts.TargetUnit = getattr(DB.ExportUnit, export_unit)
    opts.MergedViews = True

    before = os.listdir(folder)
    ids = List[DB.ElementId]()
    ids.Add(view.Id)
    ok = doc.Export(folder, stem, ids, opts)
    after = os.listdir(folder)
    dwg_path = os.path.join(folder, stem + ".dwg")
    deleted = []
    for name in new_pcp_files(before, after, stem):
        try:
            os.remove(os.path.join(folder, name))
            deleted.append(name)
        except Exception:
            pass
    if not ok or not os.path.isfile(dwg_path):
        return {"status": "export_failed", "error": "Revit did not write " + dwg_path,
                "deleted_pcp": deleted}
    return {"status": "ok", "document": doc.Title, "view": view.Name, "dwg_path": dwg_path.replace("\\", "/"),
            "dwg_bytes": int(os.path.getsize(dwg_path)), "unit": unit, "export_unit": export_unit,
            "deleted_pcp": deleted, "bbox_ft": bbox, "bbox_elements": count, "section_box": section_box,
            "scriptVersion": SCRIPT_VERSION}


if "doc" in globals() and "inputs" in globals():
    result = _run(doc, inputs)  # noqa: F821 (run_query globals)
