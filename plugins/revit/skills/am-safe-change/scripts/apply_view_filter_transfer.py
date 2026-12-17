# -*- coding: utf-8 -*-
"""EXECUTE and VERIFY steps for copying view filters and overrides (issue #142).

run_modify: dry run first, then the real run with the same inputs.
The plan and the preview come from scripts/view_filter_transfer_preview.py
(run it on the saved read of scripts/read_view_filter_graphics.py).
See recipes/graphics-and-materials/view-filter-transfer.md.

inputs, mode "apply" (default):
    {"plan": {...view-filter-transfer-plan...}, "preview": {...change-preview...},
     "allow_borrowing": false}
inputs, mode "verify" (run_query, after Keep):
    {"mode": "verify", "plan": {...}}

apply, in ONE transaction:
1. Re-read the model and rebuild the plan. Stop with nothing changed when the
   plan, the preview or the live filters differ (stale-state guard).
2. Re-check the UniqueId and the worksharing state of every changed view.
   A view that another user borrows, or that is out of date in the central
   model, stops the run. A view that nobody owns needs "allow_borrowing": true.
3. Write the filter stack of every target: add, reorder, overrides,
   visibility, enabled flag.
4. Read the model again inside the transaction. When any filter stack
   differs from the preview, roll back and report the difference.

verify: reads the model again after Keep. Every changed view must show the
filter stack of the plan, and a fresh plan must have no steps left.

result = {"status": "applied" | "no_changes" | "stopped", ...}
Runs under IronPython 2.7 and CPython 3 (no f-strings).
Verified live in Revit 2026 (pyRevit 7.0.0, IronPython, template copy): apply, verify, no_changes.
"""
from pyrevit.api import DB

from duplicate_views import can_edit, identifier, owner_state
from probe_view_filter_transfer import approved_snapshot, read_snapshot, request_for, set_filters, verify_state
from view_filter_transfer_preview import compute

TRANSACTION_NAME = "Copy view filters"


def stack_text(rows):
    return ", ".join("%s(v=%s,e=%s)" % (row["id"], row["visible"], row["enabled"]) for row in rows)


def stack_differences(plan, snapshot):
    """Names of the views whose live filter stack differs from the plan."""
    wanted = {}
    for step in plan["steps"]:
        for view_id in step["affected_ids"]:
            wanted[view_id] = step["after"]
    return [view_id for view_id in sorted(wanted, key=int)
            if snapshot["views"][view_id]["filters"] != wanted[view_id]]


def check_kept(plan, snapshot):
    """Raise ValueError when a kept transfer does not match the plan."""
    if snapshot.get("document") != plan["document"]:
        raise ValueError("Open the project that holds the kept transfer.")
    differing = stack_differences(plan, snapshot)
    if differing:
        raise ValueError("The filter stack of view %s differs from the plan after Keep."
                         % ", ".join(differing))
    fresh, _ = compute(snapshot)
    if fresh["blocked"] or fresh["steps"]:
        raise ValueError("A fresh preview still finds filters to copy.")
    return {"status": "verified", "basis_sha256": plan["basis_sha256"],
            "views_checked": sum(len(step["affected_ids"]) for step in plan["steps"])}


def guard_views(document, plan, snapshot, allow_borrowing):
    for view_id in plan["ownership_ids"]:
        view = document.GetElement(identifier(view_id))
        expected = snapshot["views"][view_id]
        if view is None or str(view.UniqueId) != expected["uid"]:
            raise ValueError("Model changed since the preview. View %s is gone or replaced." % view_id)
        owner = owner_state(document, view)
        if owner != expected["ownership"] or not can_edit(owner):
            raise ValueError("Model changed since the preview. Worksharing status of view %s changed." % view_id)
        if owner and owner[0] == "NotOwned" and not allow_borrowing:
            raise ValueError("View %s is not owned by you. Review and approve borrowing first." % view_id)


def abort(transaction):
    try:
        if transaction.GetStatus() == DB.TransactionStatus.Started:
            return transaction.RollBack() == DB.TransactionStatus.RolledBack
        return transaction.GetStatus() == DB.TransactionStatus.RolledBack
    except Exception:
        return False


def apply(document, args):
    allow = args.get("allow_borrowing", False)
    if type(allow) is not bool:
        raise ValueError("allow_borrowing must be true or false.")
    plan, display = args["plan"], args["preview"]
    request, snapshot = approved_snapshot(document, plan, display)
    if not plan["steps"]:
        return {"status": "no_changes", "basis_sha256": plan["basis_sha256"]}
    guard_views(document, plan, snapshot, allow)

    transaction = DB.Transaction(document, TRANSACTION_NAME)
    if transaction.Start() != DB.TransactionStatus.Started:
        return {"status": "stopped", "message": "Revit did not start the transaction."}
    try:
        source = document.GetElement(identifier(snapshot["scope"]["source_authority_id"]))
        for step in plan["steps"]:
            set_filters(document, source, step)
        document.Regenerate()
        observed = read_snapshot(document, request)
        verify_state(snapshot, observed, plan["steps"])
        differing = stack_differences(plan, observed)
        if differing:
            raise ValueError("The filter stack of view %s differs from the preview." % ", ".join(differing))
        if transaction.Commit() != DB.TransactionStatus.Committed:
            raise ValueError("Revit did not commit the transaction.")
    except Exception as error:
        if not abort(transaction):
            return {"status": "stopped", "message": "Revit did not confirm the rollback. Check the model. "
                    + str(error)}
        return {"status": "stopped", "message": str(error), "rolled_back": True}
    return {"status": "applied", "basis_sha256": plan["basis_sha256"], "document": plan["document"],
            "changed_view_ids": sorted({view_id for step in plan["steps"] for view_id in step["affected_ids"]},
                                       key=int),
            "filter_stacks": dict((view_id, step["after"]) for step in plan["steps"]
                                  for view_id in step["affected_ids"])}


def verify(document, args):
    plan = args["plan"]
    return check_kept(plan, read_snapshot(document, request_for(plan)))


def main(document, args):
    mode = args.get("mode", "apply")
    if mode == "apply":
        return apply(document, args)
    if mode == "verify":
        return verify(document, args)
    raise ValueError("Choose apply or verify.")


if "inputs" in globals():
    try:
        result = main(doc, inputs)  # noqa: F821
    except (KeyError, TypeError, ValueError) as error:
        result = {"status": "stopped", "message": str(error)}
    except Exception:
        result = {"status": "stopped", "message": "Revit could not verify the filter transfer inputs."}
