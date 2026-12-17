# -*- coding: utf-8 -*-
"""EXECUTE step for the delete-annotations recipe (run_modify). Not run in Revit.

inputs: {"preview_path": "C:/.../delete.preview.json",   (or "preview": {...})
         "read_path": "C:/.../annotations.read.json",    (the read with the tag text and view)
         "receipt_path": "C:/.../delete.receipt.json"}   (optional, absolute)

Run it with dry_run true first, then with the same inputs for the real run.
Before it deletes anything it checks each planned id: the element exists, it is an
IndependentTag, its text still equals the text in the read, and its owner view is the
view in the read. It stops with no change when one id fails. Then it deletes in one
transaction and compares the IDs that doc.Delete() returned with the preview. It rolls
back when Revit would delete an element that the preview lacks, or when a planned id is
missing from the returned set. Deleting a tag deletes no other element in the normal case.

result = {"deleted_ids": [...], "count": n, "missing_from_delete": [...], "extra_deleted": [...],
          "receipt_path": path or None}
The receipt holds the full list of deleted ids. The run record keeps only 50, so pass the
receipt to delete_approval.py --receipt (issue #443).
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


def load(path_key, inline_key):
    if inputs.get(inline_key):  # noqa: F821
        return inputs[inline_key]  # noqa: F821
    with io.open(inputs[path_key], "r", encoding="utf-8-sig") as f:  # noqa: F821
        return json.loads(f.read())


def stale_problems(document, planned_ids, read):
    tags = dict((t["id"], t) for t in read["tags"])
    problems = []
    for i in planned_ids:
        element = document.GetElement(DB.ElementId(Int64(i)))
        want = tags.get(i)
        if element is None:
            problems.append("%d no longer exists" % i)
        elif want is None:
            problems.append("%d is not in the read" % i)
        elif not isinstance(element, DB.IndependentTag):
            problems.append("%d is not a tag now" % i)
        elif (element.TagText or "").strip() != (want.get("text") or "").strip():
            problems.append("%d has other text now" % i)
        elif eid_int(element.OwnerViewId) != want["view_id"]:
            problems.append("%d is in another view now" % i)
    return problems


def run(document, preview, read):
    if preview.get("kind") != "change-preview" or preview.get("blocked"):
        raise ValueError("The preview is missing or BLOCKED.")
    planned = [int(d["id"]) for d in preview.get("deletions") or []]
    if not planned:
        raise ValueError("The preview has no deletions.")
    stale = stale_problems(document, planned, read)
    if stale:
        raise ValueError("Model changed since the preview. Read and preview again. " + "; ".join(stale[:10]))
    deleted = set()
    t = DB.Transaction(document, preview.get("title") or "Delete tags")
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
    return {"deleted_ids": ids, "count": len(ids), "missing_from_delete": [], "extra_deleted": [],
            "receipt_path": receipt_path or None}


if "inputs" in globals():
    result = run(doc, load("preview_path", "preview"), load("read_path", "read"))  # noqa: F821
