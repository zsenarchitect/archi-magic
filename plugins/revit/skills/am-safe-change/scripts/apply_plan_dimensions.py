# -*- coding: utf-8 -*-
"""EXECUTE and VERIFY steps for plan dimensions on grids, walls and openings (issue #146).

run_modify: dry run first, then the real run with the same inputs.
The plan comes from `python scripts/plan_dimension_preview.py snapshot.json --apply-plan`,
on the saved read of scripts/read_plan_dimensions.py. See recipes/annotation-and-dimensions/plan-dimensions.md.

inputs, mode "apply" (default):
    {"plan": {...plan-dimension-apply-plan...}, "allow_borrowing": false}
inputs, mode "verify" (run_query, after Keep):
    {"mode": "verify", "plan": {...}}

apply works on the ACTIVE plan view, in a transaction group:
1. Re-read the view and rebuild the plan. Stop with nothing changed when the
   references, the view or the existing dimensions differ from the plan
   (stale-state guard), when the preview is blocked (the unresolved rows are
   listed in the message), or when every string already exists
   (status "no_changes").
2. Another user must not borrow the view. A view that nobody owns needs
   "allow_borrowing": true.
3. Parse every stored reference again and check that it still points to the
   same element (UniqueId and stable form). Create each dimension string with
   NewDimension and the reviewed dimension type.
4. Read every new dimension: owner view, type, line, references, segment
   values. When any value differs from the plan, or the existing dimensions
   or the sources changed, roll the whole group back.
5. After the commit, read the view again. A fresh preview must show every
   string as "Already exists". Otherwise the group is rolled back.

verify: reads the view after Keep. Every string of the plan must exist and
a fresh preview must propose nothing.

result = {"status": "applied" | "no_changes" | "verified" | "stopped" |
          "transaction_unresolved", ...}
Runs under IronPython 2.7 and CPython 3 (no f-strings).
Verified live in Revit 2026 (pyRevit 7.0.0, IronPython, template copy) for grid and overall rows.
Opening rows are not verified.
"""
from pyrevit.api import DB

from plan_dimension_preview import APPLY_KIND, apply_plan, compute
from probe_plan_dimensions import create, measure, rollback
from read_plan_dimensions import get, key, read_snapshot

TRANSACTION_NAME = "Add plan dimensions"
EXISTS = "Already exists"


def check_kept(plan, snapshot):
    """Raise ValueError unless every string of the plan exists and nothing is left to add."""
    preview, proposals = compute(snapshot)
    status = dict((row[0], row[2]) for row in preview["after"])
    missing = sorted(name for name in plan["proposals"] if status.get(name) != EXISTS)
    if missing or proposals or preview["blocked"]:
        raise ValueError("These dimension strings are not in the view as planned: %s."
                         % (", ".join(missing) or "none listed"))
    return {"status": "verified", "basis_sha256": plan["basis_sha256"], "strings": sorted(plan["proposals"])}


def blocked_text(preview):
    return "; ".join("%s: %s" % (w["row"], w["text"]) for w in preview["warnings"])


def guard_owner(document, view, allow_borrowing):
    if not document.IsWorkshared:
        return
    owner = (str(DB.WorksharingUtils.GetCheckoutStatus(document, view.Id)),
             str(DB.WorksharingUtils.GetModelUpdatesStatus(document, view.Id)))
    if owner[0] not in ("OwnedByCurrentUser", "NotOwned") or owner[1] not in ("CurrentWithCentral",
                                                                              "NotYetInCentral"):
        raise ValueError("Model changed since the preview. The view is borrowed or out of date.")
    if owner[0] == "NotOwned" and not allow_borrowing:
        raise ValueError("The view is not owned by you. Review and approve borrowing first.")


def apply(document, view, args):
    allow = args.get("allow_borrowing", False)
    plan = args["plan"]
    if type(allow) is not bool:
        raise ValueError("allow_borrowing must be true or false.")
    if plan.get("kind") != APPLY_KIND or plan.get("version") != 1:
        raise ValueError("Supply the plan from plan_dimension_preview.py --apply-plan.")
    if document.IsReadOnly or document.IsModifiable:
        raise ValueError("Open a saved, writable project with no other transaction open.")
    request = plan["request"]
    baseline = read_snapshot(document, view, request)
    preview, proposals = compute(baseline)
    if preview["blocked"]:
        raise ValueError("The preview is blocked. Unresolved rows: " + blocked_text(preview))
    if not proposals:
        return {"status": "no_changes", "basis_sha256": preview["basis_sha256"]}
    if apply_plan(baseline) != plan:
        raise ValueError("Model changed since the preview. The references, view or existing dimensions differ.")
    guard_owner(document, view, allow)
    dimension_type = get(document, baseline["dimension_type"]["id"])

    group = DB.TransactionGroup(document, TRANSACTION_NAME)
    transaction = DB.Transaction(document, TRANSACTION_NAME)
    status = DB.TransactionStatus
    if group.Start() != status.Started:
        return {"status": "transaction_unresolved", "message": "Revit did not start the change group."}
    failure, created, measurements = None, {}, None
    try:
        if transaction.Start() != status.Started:
            raise ValueError("Revit did not start the transaction.")
        for name in sorted(plan["proposals"]):
            dimension = create(document, view, dimension_type, plan["proposals"][name])
            created[name] = (key(dimension.Id), str(dimension.UniqueId))
        document.Regenerate()
        measure(document, view, created, plan, baseline)
        if transaction.Commit() != status.Committed:
            raise ValueError("Revit did not commit the transaction.")
        measurements = measure(document, view, created, plan, baseline)
        new_ids = set(item[0] for item in created.values())
        after = read_snapshot(document, view, request)
        after["existing"] = [row for row in after["existing"] if row["id"] not in new_ids]
        if after != baseline:
            raise ValueError("The sources or existing dimensions changed while the strings were added.")
        check_kept(plan, read_snapshot(document, view, request))
        if group.Assimilate() != status.Committed:
            raise ValueError("Revit did not finish the change group.")
    except Exception as error:
        failure = str(error) if isinstance(error, ValueError) else "Revit could not add the dimensions."
    if failure is not None:
        try:
            restored = rollback(transaction, group)
        except Exception:
            restored = False
        if not restored:
            return {"status": "transaction_unresolved",
                    "message": "Revit did not confirm the rollback. Check the model. " + failure}
        return {"status": "stopped", "message": failure, "rolled_back": True}
    return {"status": "applied", "basis_sha256": plan["basis_sha256"],
            "dimension_ids": sorted(item[0] for item in created.values()),
            "dimensions": dict((name, created[name][0]) for name in created),
            "measurements": measurements}


def main(document, ui_document, args):
    try:
        if ui_document is None or not document.Equals(ui_document.Document):
            raise ValueError("The UI document does not match the reviewed host project.")
        view = ui_document.ActiveView
        mode = args.get("mode", "apply")
        if mode == "apply":
            return apply(document, view, args)
        if mode == "verify":
            plan = args["plan"]
            return check_kept(plan, read_snapshot(document, view, plan["request"]))
        raise ValueError("Choose apply or verify.")
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return {"status": "stopped", "message": str(error)}
    except Exception as error:
        return {"status": "stopped", "message": "Revit could not prepare the dimensions.",
                "error_type": type(error).__name__}


if "doc" in globals() and "uidoc" in globals() and "inputs" in globals():
    result = main(doc, uidoc, inputs)  # noqa: F821
