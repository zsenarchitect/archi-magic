# -*- coding: utf-8 -*-
"""EXECUTE step for the level-alignment recipe (run_modify).

inputs: {"plan": {...}, "approved_basis_sha256": "<64 hex>"}
    plan = the output of `python level_alignment_preview.py snapshot.json --probe-plan`
    approved_basis_sha256 = the basis_sha256 of the preview the user approved.

Operations (set in the plan request): rotation, offset, nearest_level.
Scope: point-based, one-level family instances that the read script marks supported and editable.

What it does, in this order:
    1. Reads the model again (read_level_alignment.read_snapshot) and computes the plan again.
       If the result differs from the plan (an element, its UniqueId, its level, its offset or the
       elevation frame changed), it stops with no change.
    2. In ONE transaction (inside a transaction group), changes only the planned instances:
       rotation = rotate about the instance point, offset = set the offset parameter,
       nearest_level = set the level parameter, then set the offset that keeps the elevation.
    3. Reads the model after the commit. Every target must reach the planned point, rotation, level and
       offset. For nearest_level and offset, the real insertion point Z is compared too. That check
       does not use the level-elevation conversion, so a wrong conversion cannot pass.
       Revit must report exactly the planned ids as modified, and nothing added or deleted.
    4. Any difference: the whole group rolls back and the script raises. No difference: one undo step.

result = {"status": "applied", "modified_ids": [...], "targets": {id: {"point", "rotation_rad", "level_uid", "offset_ft"}}}
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import apply_guard as guard
import level_alignment_preview as preview_lib
import probe_level_alignment as probe
import read_level_alignment as reader

TRANSACTION = "Agent: Match rotation, offset, or level"


def state_after(snapshot, ids):
    rows = {}
    for row in snapshot["targets"]:
        if row["id"] in ids:
            rows[row["id"]] = preview_lib.read_state(row)
    return rows


def absolute_z_problems(before_rows, after_rows, changes, operation):
    """Nearest-level keeps the insertion Z. Offset sets it to level Z + new offset (checked by verify)."""
    problems = []
    if operation != "nearest_level":
        return problems
    for row in before_rows:
        if row["id"] not in changes:
            continue
        for after in after_rows:
            if after["id"] == row["id"]:
                if abs(after["point"][2] - row["point"][2]) > preview_lib.POSITION_TOLERANCE:
                    problems.append("Element %s changed its absolute elevation from %s to %s ft."
                                    % (row["id"], row["point"][2], after["point"][2]))
    return problems


def apply_change(document, DB, args):
    if not isinstance(args, dict) or set(args) != {"plan", "approved_basis_sha256"}:
        raise ValueError("inputs needs plan and approved_basis_sha256.")
    plan = args["plan"]
    if (not isinstance(plan, dict) or plan.get("kind") != "level-alignment-rollback-plan"
            or type(plan.get("version")) is not int or plan["version"] != 1):
        raise ValueError("Supply the level-alignment plan from level_alignment_preview.py --probe-plan.")
    if args["approved_basis_sha256"] != plan.get("basis_sha256"):
        raise ValueError("The approved digest does not match the plan. Show the preview again.")
    if document is None or document.IsFamilyDocument or document.IsReadOnly:
        raise ValueError("Open a writable project.")
    request = plan["request"]
    operation = request["operation"]
    changes = plan["changes"]
    held = {}

    def recheck():
        try:
            before = reader.read_snapshot(document, request)
            computed = preview_lib.probe_plan(before)
        except ValueError as error:
            return ["The model no longer supports the plan: %s" % error]
        if computed != plan:
            return ["The project, reference, targets, or level evidence changed after review."]
        held["before"] = before
        held["levels"] = dict((row["uid"], row) for row in before.get("levels", []))
        return []

    def apply():
        before = held["before"]
        for row in before["targets"]:
            if row["id"] in changes:
                probe.update(document, row, changes[row["id"]], operation, held["levels"], before.get("reference"))
        document.Regenerate()
        return None

    def verify(_applied):
        after = reader.read_snapshot(document, request)
        problems = []
        try:
            probe.verify(held["before"], after, changes, held["levels"])
        except ValueError as error:
            problems.append(str(error))
        problems.extend(absolute_z_problems(held["before"]["targets"], after["targets"], changes, operation))
        held["after"] = after
        return problems

    expected = {"added": set(), "modified": set(changes), "deleted": set()}
    outcome = guard.run_group(document, DB, TRANSACTION, recheck, apply, verify, expected)
    guard.raise_unless_applied(outcome)
    return {"status": "applied", "modified_ids": sorted(changes, key=int),
            "targets": state_after(held["after"], set(changes))}


if "doc" in globals() and "inputs" in globals():
    from pyrevit.api import DB as _DB
    result = apply_change(doc, _DB, inputs)  # noqa: F821
