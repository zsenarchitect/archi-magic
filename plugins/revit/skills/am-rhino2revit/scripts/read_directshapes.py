# -*- coding: utf-8 -*-
"""am-rhino2revit: list the DirectShape elements that this skill made. READ-ONLY (run_query).

inputs: {"application_id": "archi-magic-rhino2revit",   (optional; this is the default)
         "out_path": "C:/work/am-rhino2revit/read.json"} (optional, absolute; full list goes here)
A DirectShape is a Revit element that holds imported geometry. This skill stamps each one with
ApplicationId = application_id and ApplicationDataId = the Rhino object id.

result = {"document", "count", "items": [{"id", "data_id", "category", "name"}],
          "short_curve_tolerance": ft, "items_in_result": n, "out_path": path or None}
With out_path, the full list is written there and the result holds at most 50 items.
Use it twice: before the plan (the baseline and the "already sent" check) and after the run
(the verify step). Runs under IronPython 2.7 and CPython 3 (no f-strings).

The pure helper has no Revit import, so tests load this file with plain Python.
"""
import io
import json
import os

DEFAULT_APPLICATION_ID = "archi-magic-rhino2revit"
RESULT_ITEMS = 50


def is_absolute(path):
    return bool(path) and (os.path.isabs(path) or path[1:3] in (":/", ":\\") or path.startswith("\\\\"))


def summarize(document, items, tolerance, out_path):
    keep = items if not out_path else items[:RESULT_ITEMS]
    return {"document": document, "count": len(items), "items": keep, "items_in_result": len(keep),
            "short_curve_tolerance": tolerance, "out_path": out_path}


def _run(doc, inp):
    from pyrevit.api import DB
    app_id = (inp or {}).get("application_id") or DEFAULT_APPLICATION_ID
    out_path = (inp or {}).get("out_path")
    if out_path and not is_absolute(out_path):
        return {"status": "bad_inputs", "error": "out_path must be absolute (not %TEMP%, not relative)."}
    items = []
    for ds in DB.FilteredElementCollector(doc).OfClass(DB.DirectShape):
        if ds.ApplicationId != app_id:
            continue
        try:
            eid = int(ds.Id.Value)
        except AttributeError:
            eid = int(ds.Id.IntegerValue)
        items.append({"id": eid, "data_id": ds.ApplicationDataId,
                      "category": ds.Category.Name if ds.Category is not None else "",
                      "name": ds.Name or ""})
    tolerance = float(doc.Application.ShortCurveTolerance)
    full = summarize(doc.Title, items, tolerance, None)
    if out_path:
        text = json.dumps(full, indent=1)
        if not isinstance(text, type(u"")):
            text = text.decode("ascii")
        with io.open(out_path, "w", encoding="utf-8") as f:
            f.write(text)
    return summarize(doc.Title, items, tolerance, out_path)


if "doc" in globals() and "inputs" in globals():
    result = _run(doc, inputs)  # noqa: F821 (run_query globals)
