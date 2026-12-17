# -*- coding: utf-8 -*-
"""EXECUTE step for the purge-unused-types recipe (run_modify). Not run in Revit.

inputs: {"preview_path": "C:/.../purge.preview.json"}   (forward slashes are fine)
    or  {"preview": {...preview dict from purge_preview.py...}}

Run it with dry_run true first, then with the same inputs for the real run.
Before it deletes anything it reads the model again with read_type_usage.py
and stops with no change when:
  - the preview is blocked,
  - an element is gone or has another name,
  - a planned type has placed instances now,
  - a planned material is used by a type outside the plan now.
It deletes in one transaction, types first, then materials. If Revit would delete
an element that is not in the preview, it stops and rolls back, and the message
lists the extra IDs. Keep/Discard in Revit stays all-or-nothing.

result = {"deleted": [{"order", "kind", "id", "name"}], "deleted_ids": [id, ...], "count": n,
          "escaped": bool, "receipt_path": path or None}
Optional input "receipt_path" (absolute path): the script writes {"kind": "delete-receipt",
"deleted_ids": [...]} there. The run record lists at most 50 deleted IDs, so pass this file to
delete_approval.py --receipt when the plan deletes more than 50 elements (issue #443).
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json

from System import Int64
from pyrevit.api import DB

import read_type_usage as usage


def load_preview():
    if inputs.get("preview"):  # noqa: F821
        return inputs["preview"]  # noqa: F821
    path = inputs.get("preview_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs preview_path or preview")
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.loads(f.read())


def check_state(document, steps):
    """Return a list of problems. Empty means the model still matches the preview."""
    type_ids = set(s["id"] for s in steps if s["kind"] == "type")
    material_ids = [str(s["id"]) for s in steps if s["kind"] == "material"]
    read = usage.collect(document, [label for label, _ in usage.HOST], material_ids)
    types = dict((t["id"], t) for t in read["types"])
    materials = dict((m["id"], m) for m in read["materials"])
    problems = []
    for s in steps:
        if s["kind"] == "type":
            t = types.get(s["id"])
            if t is None:
                problems.append("type %s (%s) no longer exists" % (s["id"], usage.txt(s["name"])))
            elif t["name"] != usage.txt(s["name"]):
                problems.append("type %s is now named %s" % (s["id"], t["name"]))
            elif t["placed"] > 0:
                problems.append("type %s (%s) has %d placed instances now" % (s["id"], t["name"], t["placed"]))
        else:
            m = materials.get(s["id"])
            if m is None:
                problems.append("material %s (%s) no longer exists" % (s["id"], usage.txt(s["name"])))
                continue
            if m["name"] != usage.txt(s["name"]):
                problems.append("material %s is now named %s" % (s["id"], m["name"]))
            outside = [u for u in m["used_by"] if u["id"] not in type_ids]
            if outside:
                problems.append("material %s (%s) is used by %d type(s) outside the plan, for example %s"
                                % (s["id"], m["name"], len(outside), outside[0]["name"]))
    return problems


def run(document, preview):
    if preview.get("kind") != "change-preview":
        raise ValueError("Not a change-preview file.")
    if preview.get("blocked"):
        raise ValueError("The preview is BLOCKED. Resolve its blocking warnings first.")
    steps = sorted(preview.get("steps") or [], key=lambda s: s["order"])
    if not steps:
        raise ValueError("The preview has no steps. Nothing to apply.")
    seen_material = False
    for s in steps:
        if s["kind"] == "material":
            seen_material = True
        elif seen_material:
            raise ValueError("The preview must delete types before materials.")
    stale = check_state(document, steps)
    if stale:
        raise ValueError("Model changed since the preview. Read and preview again. " + "; ".join(stale[:10]))
    planned = set(s["id"] for s in steps)
    deleted = []
    t = DB.Transaction(document, preview.get("title") or "Purge unused types and materials")
    t.Start()
    try:
        for s in steps:
            removed = document.Delete(DB.ElementId(Int64(int(s["id"]))))
            ids = set(usage.eid_int(i) for i in removed)
            extra = sorted(ids - planned)
            if extra or s["id"] not in ids:
                raise ValueError("Step %d (%s): Revit would delete these IDs that are not in the preview: %s."
                                 % (s["order"], usage.txt(s["name"]), ", ".join(str(i) for i in extra) or "none"))
            deleted.append({"order": int(s["order"]), "kind": s["kind"], "id": int(s["id"]),
                            "name": usage.txt(s["name"])})
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    ids = [d["id"] for d in deleted]
    receipt_path = inputs.get("receipt_path") if "inputs" in globals() else None  # noqa: F821
    if receipt_path:
        with io.open(receipt_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "delete-receipt", "deleted_ids": ids}, indent=1, ensure_ascii=True) + "\n")
    return {"deleted": deleted, "deleted_ids": ids, "count": len(deleted), "escaped": usage.ESCAPE,
            "receipt_path": receipt_path or None}


if "inputs" in globals():
    result = run(doc, load_preview())  # noqa: F821
