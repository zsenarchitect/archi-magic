# -*- coding: utf-8 -*-
"""EXECUTE step for the model-cleanup delete plan (run_modify). Not run in Revit.

Deletes unused views, view templates, filters, scope boxes and CAD imports that the
user selected. The preview comes from
`python am-model-health/scripts/cleanup_preview.py inventory.json <id> ... --delete-plan`.

inputs: {"preview_path": "C:/.../cleanup.preview.json"}   (or "preview": {...})
        optional "receipt_path": "C:/.../cleanup.receipt.json" (absolute)

Run it with dry_run true first, then with the same inputs for the real run.
Before it deletes anything it checks, for each planned item, that the element exists, that
its UniqueId and VersionGuid equal the values in the preview, and that it is not pinned.
It stops with no change when one item fails or when the preview is blocked. It deletes in
one transaction. It rolls back when Revit would delete an element that the preview lacks
(for example a view with dependent views) or when a planned id is missing from the result.

result = {"deleted_ids": [...], "count": n, "receipt_path": path or None}
Run the recipe's dry run, then delete_approval.py with --receipt when the plan has more
than 50 items (the run record lists at most 50 ids, issue #443).
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json

from System import Int64
from pyrevit.api import DB


def eid_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def stale_problems(elements, lookup):
    """Names every planned item that no longer matches the preview. Empty list = all match."""
    problems = []
    for want in elements:
        item = lookup(int(want["id"]))
        if item is None:
            problems.append("%s no longer exists" % want["id"])
        elif str(item.UniqueId) != want["uid"] or str(item.VersionGuid) != want["version_guid"]:
            problems.append("%s changed since the inventory" % want["id"])
        elif item.Pinned:
            problems.append("%s is pinned" % want["id"])
    return problems


def run(document, preview):
    if preview.get("recipe") != "model-cleanup-delete" or preview.get("blocked"):
        raise ValueError("Use an unblocked delete plan from cleanup_preview.py --delete-plan.")
    elements = preview["cleanup_selection"]["elements"]
    planned = [int(d["id"]) for d in preview.get("deletions") or []]
    if not planned or sorted(planned) != sorted(int(e["id"]) for e in elements):
        raise ValueError("The deletions and the selected elements differ. Make the preview again.")
    stale = stale_problems(elements, lambda i: document.GetElement(DB.ElementId(Int64(i))))
    if stale:
        raise ValueError("Model changed since the inventory. Read and preview again. " + "; ".join(stale[:10]))
    deleted = set()
    t = DB.Transaction(document, preview.get("title") or "Delete unused items")
    t.Start()
    try:
        for i in planned:
            for removed in document.Delete(DB.ElementId(Int64(i))):
                deleted.add(eid_int(removed))
        missing = sorted(set(planned) - deleted)
        extra = sorted(deleted - set(planned))
        if missing or extra:
            raise ValueError("Delete result differs from the preview. Missing: %s. Extra: %s."
                             % (missing[:20], extra[:20]))
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    ids = sorted(deleted)
    receipt_path = inputs.get("receipt_path")  # noqa: F821
    if receipt_path:
        with io.open(receipt_path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"kind": "delete-receipt", "deleted_ids": ids}, indent=1) + "\n")
    return {"deleted_ids": ids, "count": len(ids), "receipt_path": receipt_path or None}


if "inputs" in globals():
    if inputs.get("preview"):  # noqa: F821
        _preview = inputs["preview"]  # noqa: F821
    else:
        with io.open(inputs["preview_path"], "r", encoding="utf-8-sig") as _f:  # noqa: F821
            _preview = json.loads(_f.read())
    result = run(doc, _preview)  # noqa: F821
