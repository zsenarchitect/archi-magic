# -*- coding: utf-8 -*-
"""EXECUTE step for color-by-parameter view filters and the legend (issue #141).

run_modify: dry run first, then the real run with the same inputs.
The request, proposal and preview come from scripts/read_color_parameter_values.py
and scripts/view_color_preview.py. See recipes/graphics-and-materials/color-by-parameter.md.

inputs: {"request": {...}, "proposal": {...}, "preview": {...},
         "allow_borrowing": false}

The script does what the rollback trial (probe_color_legend.py with
exercise_filters) does, and then keeps it:
1. Re-read the model and rebuild the proposal. Stop with nothing changed when
   the proposal or the preview differ (stale-state guard). The view must be
   independent, unplaced and without a template (color_filter_trial.fixture_view,
   which also re-checks its UniqueId, the applied filters and element overrides).
2. A re-run with filters and legend already in place changes nothing
   (status "no_changes"). A filter with the same rule is reused, never copied.
3. In ONE transaction inside a transaction group: create the missing filters,
   add them to the view with the reviewed color, create the legend view with
   one swatch and one label per value.
4. Read everything again. When a filter, a swatch, a label or the source
   values differ from the proposal, or a fresh proposal still finds work to
   do, the whole group is rolled back.

Another user must not borrow the view. A view that nobody owns needs
"allow_borrowing": true.
result = {"status": "applied" | "no_changes" | "stopped" | "transaction_unresolved", ...}
Runs under IronPython 2.7 and CPython 3 (no f-strings).
Verified live in Revit 2026 (pyRevit 7.0.0, IronPython, template copy): apply, no_changes on re-run.
A 4th value stops on the existing legend (see the recipe).
"""
from pyrevit.api import DB

from color_filter_trial import apply_filters, fixture_view, verify_filters
from duplicate_views import can_edit, identifier, key, owner_state, rollback
from probe_color_legend import create_rows, read_snapshot, validate_view, verify_rows, verify_unchanged
from view_color_preview import build

TRANSACTION_NAME = "Color view by parameter"
SOURCE_FIELDS = ("rows", "types", "link_candidate_ids", "native_rules")


def reviewed(document, args):
    request = args["request"]
    baseline = read_snapshot(document, request)
    proposal, display = build(baseline)
    if proposal != args["proposal"] or display != args["preview"]:
        raise ValueError("The reviewed proposal or preview no longer matches the live model.")
    if proposal["blocked"] or not proposal["legend_preflight"]:
        raise ValueError("The proposal is blocked. Resolve its warnings first.")
    return request, baseline, proposal


def guard_view(document, view, allow_borrowing):
    owner = owner_state(document, view)
    if not can_edit(owner):
        raise ValueError("Model changed since the preview. View %s is borrowed or out of date." % key(view.Id))
    if owner and owner[0] == "NotOwned" and not allow_borrowing:
        raise ValueError("View %s is not owned by you. Review and approve borrowing first." % key(view.Id))


def check_after(document, request, baseline, proposal, model_view, filter_trial, legend, pairs):
    """Read the model after the write. Raise ValueError at the first difference."""
    receipt = {"basis_sha256": proposal["basis_sha256"],
               "legend": verify_rows(document, legend, proposal, pairs),
               "filters": verify_filters(document, model_view, baseline, filter_trial),
               "ordered_filter_ids": filter_trial["order"]}
    fresh = read_snapshot(document, request)
    for field in SOURCE_FIELDS:
        if fresh[field] != baseline[field]:
            raise ValueError("The source values or native rule matches changed during the write.")
    again, _ = build(fresh)
    if not again["no_change_candidate"]:
        raise ValueError("A fresh proposal still finds filters or legend rows to create.")
    return receipt


def apply(document, args):
    allow = args.get("allow_borrowing", False)
    if type(allow) is not bool:
        raise ValueError("allow_borrowing must be true or false.")
    request, baseline, proposal = reviewed(document, args)
    if proposal["no_change_candidate"]:
        result = verify_unchanged(document, request, baseline, proposal)
        return {"status": "no_changes", "receipt": result["receipt"]}
    if proposal["legend_preflight"]["state"] != "available":
        raise ValueError("The existing legend needs an exact, unchanged combined fixture. Review it first.")
    model_view, order = fixture_view(document, baseline, proposal)
    guard_view(document, model_view, allow)

    group = DB.TransactionGroup(document, TRANSACTION_NAME)
    transaction = DB.Transaction(document, TRANSACTION_NAME)
    if group.Start() != DB.TransactionStatus.Started:
        return {"status": "transaction_unresolved", "message": "Revit did not start the change group."}
    failure, receipt = None, None
    try:
        if transaction.Start() != DB.TransactionStatus.Started:
            raise ValueError("Revit did not start the transaction.")
        filter_trial = apply_filters(document, model_view, order, baseline, proposal)
        drafting = identifier(proposal["legend_preflight"]["resources"]["drafting"]["id"])
        legend = DB.ViewDrafting.Create(document, drafting)
        legend.Name, legend.Scale = proposal["legend_name"], 1
        validate_view(legend, proposal)
        pairs = create_rows(document, legend, proposal)
        document.Regenerate()
        if transaction.Commit() != DB.TransactionStatus.Committed:
            raise ValueError("Revit did not commit the transaction.")
        receipt = check_after(document, request, baseline, proposal, model_view, filter_trial, legend, pairs)
        receipt["created_filter_ids"] = sorted(filter_trial["added"], key=int)
        receipt["legend_id"] = key(legend.Id)
        if group.Assimilate() != DB.TransactionStatus.Committed:
            raise ValueError("Revit did not finish the change group.")
    except Exception as error:
        failure = str(error)
    if failure is not None:
        if not rollback(transaction, group):
            return {"status": "transaction_unresolved",
                    "message": "Revit did not confirm the rollback. Check the model. " + failure}
        return {"status": "stopped", "message": failure, "rolled_back": True}
    return {"status": "applied", "receipt": receipt}


if "inputs" in globals():
    try:
        result = apply(doc, inputs)  # noqa: F821
    except (KeyError, TypeError, ValueError) as error:
        result = {"status": "stopped", "message": str(error)}
    except Exception:
        result = {"status": "transaction_unresolved", "message": "Revit could not verify the color change."}
