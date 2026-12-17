# -*- coding: utf-8 -*-
"""am-rhino2revit, optional last step: write the new Revit ids back onto the Rhino objects.

This CHANGES the Rhino document. Run with run_python only after the user says yes.
  INPUTS = {"map_path": "C:/work/am-rhino2revit/map.json"}   made by rhino2revit_plan.py verify
It sets user text revit_directshape_id = <Revit element id> on each Rhino object in the map.
It never changes geometry. It is one undo record ("am-rhino2revit tag ids").

Prints ONE line: AM_RESULT {"status", "tagged", "missing": [rhino ids not found]}

The pure helper has no Rhino import, so tests load this file with plain Python.
"""
import io
import json

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "
KEY = "revit_directshape_id"


def pairs(id_map):
    """{rhino_id: revit_id} -> sorted [(rhino_id, "revit_id")]. Refuses a non-integer Revit id."""
    out = []
    for rid, eid in sorted(id_map.items()):
        out.append((str(rid), str(int(eid))))
    return out


def main(doc):
    import System
    with io.open(INPUTS["map_path"], "r", encoding="utf-8") as f:
        id_map = json.loads(f.read())
    serial = doc.BeginUndoRecord("am-rhino2revit tag ids")
    tagged, missing = 0, []
    try:
        for rid, eid in pairs(id_map):
            obj = doc.Objects.FindId(System.Guid(rid))
            if obj is None:
                missing.append(rid)
                continue
            attrs = obj.Attributes.Duplicate()
            attrs.SetUserString(KEY, eid)
            if doc.Objects.ModifyAttributes(obj, attrs, True):
                tagged += 1
            else:
                missing.append(rid)
    finally:
        doc.EndUndoRecord(serial)
    return {"status": "ok", "tagged": tagged, "missing": missing}


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))  # noqa: F821
    except Exception as ex:
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex)}))
