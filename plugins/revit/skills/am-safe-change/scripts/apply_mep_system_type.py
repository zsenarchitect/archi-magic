# -*- coding: utf-8 -*-
"""EXECUTE step for the MEP system assignment recipe (issue #186). run_modify: dry run, then real.

inputs: {"preview_path": "C:/.../system.preview.json"}  or  {"preview": {...}}
workspace: the scripts folder of this skill.

One guarded transaction calls Duct.SetSystemType or Pipe.SetSystemType on each
reviewed run. It changes nothing when a run differs from the preview, is now
connected, is in a group, or is borrowed. It rolls all runs back when Revit
adds an element that is not a duct or piping system, adds more systems than
runs, or deletes anything but the previous system of a reviewed run.

result = {"rows": [[id, "category", system_type_id], ...], "steps_applied": n}
Runs under IronPython 2.7 and CPython 3 (no f-strings). NOT verified in live Revit.
"""
import io
import json

from pyrevit.api import DB

import apply_guard as guard
import read_mep_system_types as reader

TITLE = "Assign MEP system type"
SYSTEM_CATEGORY = {"Ducts": "OST_DuctSystem", "Pipes": "OST_PipingSystem"}


def load_preview(request):
    if request.get("preview"):
        return request["preview"]
    path = request.get("preview_path")
    if not path:
        raise ValueError("inputs needs preview_path or preview")
    with io.open(path, "r", encoding="utf-8-sig") as stream:
        return json.loads(stream.read())


def apply_preview(document, preview):
    if preview.get("kind") != "change-preview" or preview.get("recipe") != "mep-system-assign":
        raise ValueError("Not an MEP system assignment preview.")
    if preview.get("blocked") or not preview.get("steps"):
        raise ValueError("The preview is BLOCKED or has no steps.")
    steps = preview["steps"]
    if len(steps) > reader.MAX_RUNS or len(set(step["id"] for step in steps)) != len(steps):
        raise ValueError("The preview steps must name distinct runs, at most %d." % reader.MAX_RUNS)
    type_id = preview["params"]["system_type"]
    domain = preview["params"]["domain"]
    ids = [step["id"] for step in steps]
    recorder = guard.EffectRecorder(document)

    def recheck():
        state = reader.read(document, ids)
        if not any(t["id"] == type_id and t["domain"] == domain for t in state["system_types"]):
            return ["The system type is gone from the model."]
        problems = []
        for step, row in zip(steps, state["elements"]):
            if (row["category"] != domain or row["system_type"] != step["before_type"]
                    or row["system"] != step["before_system"] or row["connected"] is not False
                    or row["in_group"] or row["status"] == "OwnedByOtherUser"):
                problems.append("Model changed since the preview. Element %s differs." % step["id"])
        return problems

    def apply():
        recorder.attach()
        for number in ids:
            document.GetElement(reader.eid(number)).SetSystemType(reader.eid(type_id))

    def verify(_applied):
        problems = []
        for row in reader.read(document, ids)["elements"]:
            if row["system_type"] != type_id or row["system"] is None or row["connected"] is not False:
                problems.append("Element %s did not take the system type." % row["id"])
                continue
            system = document.GetElement(reader.eid(row["system"]))
            if system.GetTypeId().Value != type_id:
                problems.append("Element %s is in a system of another type." % row["id"])
        effects = recorder.committed()
        if effects is None:
            return problems + ["Revit did not report exactly one committed transaction."]
        wanted = int(getattr(DB.BuiltInCategory, SYSTEM_CATEGORY[domain]))
        added = [document.GetElement(reader.eid(number)) for number in effects["added"]]
        if len(added) > len(ids) or any(
                item is None or item.Category is None or item.Category.Id.Value != wanted for item in added):
            problems.append("Revit added elements other than one %s system for each run." % domain.lower())
        previous = set(str(step["before_system"]) for step in steps if step["before_system"] is not None)
        if effects["deleted"] - previous:
            problems.append("Revit deleted elements other than the previous systems.")
        return problems + recorder.faults

    try:
        guard.raise_unless_applied(guard.run_group(document, DB, TITLE, recheck, apply, verify))
    finally:
        recorder.detach()
    rows = [[row["id"], row["category"], row["system_type"]] for row in reader.read(document, ids)["elements"]]
    return {"rows": rows, "steps_applied": len(rows)}


if "inputs" in globals():
    result = apply_preview(doc, load_preview(inputs))  # noqa: F821
