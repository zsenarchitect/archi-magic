"""Create a reviewed CAD layout and hand it to Revit's Keep/Discard prompt.

This is the Keep version of probe_cad_layout_in_revit.py. It re-reads the
reviewed preview, checks the preview digest and a clean model scan, and
requires the verified rollback probe records for the same preview. It then
creates the walls, doors and rooms in a transaction group, reads the result
back against the preview, and assimilates the group into the pyRevit outer
transaction. The user then clicks Keep or Discard in Revit. Any failure
rolls the group back and raises, so the bridge rolls back its outer group.

Not verified in live Revit yet. Qualify it first in a disposable project.
"""

import json
from uuid import uuid4

from pyrevit.api import DB

from apply_family_placement import require_ask
from cad_layout_batch import CLEAN_SCAN, classify_preview
from cad_layout_preview import fields
from preview_cad_layout_in_revit import read_preview
from probe_cad_layout_in_revit import create_probe_geometry, install_failure_guard
from verify_cad_layout_probe import verify, verify_measurements


def reviewed_preview(document, request):
    """Re-read the preview and require its digest and a clean model scan."""
    baseline = read_preview(document, request["preview"])
    if baseline["status"] != "proposed" or baseline["preview_sha256"] != request["preview_sha256"]:
        raise ValueError("The full reviewed preview differs from the current project.")
    preview = json.loads(baseline["preview_json"])
    if classify_preview(preview)["state"] == "already_created":
        raise ValueError("This CAD layout is already created and recognized by its "
                         "provenance tags. Read the existing elements back. "
                         "Do not create it again.")
    for key, clean in CLEAN_SCAN.items():
        if preview[key]["status"] != clean:
            raise ValueError(
                "Resolve the %s result before creating the CAD layout." % key)
    return baseline, preview


def expected_created_count(preview):
    pieces = preview["placement_manifest"]["pieces"].values()
    return len(pieces) + int(any(piece["kind"] == "separator" for piece in pieces))


def as_record(measurements):
    """The measurements as a run record holds them. Live points are tuples, and the check needs lists."""
    return json.loads(json.dumps(measurements))


def rollback(transaction, group):
    states = DB.TransactionStatus
    try:
        if transaction.GetStatus() == states.Started:
            if transaction.RollBack() != states.RolledBack:
                return False
        if group.GetStatus() == states.Started:
            if group.RollBack() != states.RolledBack:
                return False
        return group.GetStatus() == states.RolledBack
    except Exception:
        return False


def apply(document, request, context):
    fields(request, "mode preview preview_sha256 before trial after")
    if request["mode"] != "keep_apply":
        raise ValueError("Use keep_apply for the Keep/Discard creation run.")
    if document is None or document.IsReadOnly or document.IsModifiable:
        raise ValueError("Use a writable project without an active transaction.")
    require_ask(context)
    proof = verify(request["before"], request["trial"], request["after"])
    if proof["preview_sha256"] != request["preview_sha256"]:
        raise ValueError("The verified rollback probe covers a different preview.")
    baseline, preview = reviewed_preview(document, request)

    name = "Create reviewed CAD layout " + uuid4().hex
    states = DB.TransactionStatus
    group = DB.TransactionGroup(document, name)
    transaction = DB.Transaction(document, name)
    created = []
    handed_off = False
    try:
        if group.Start() != states.Started or transaction.Start() != states.Started:
            raise ValueError("Revit did not start the CAD layout creation.")
        if install_failure_guard(transaction) is None:
            raise ValueError("The creation failure guard is unavailable.")
        measurements = as_record(create_probe_geometry(document, preview, created))
        verify_measurements(preview, measurements)
        if len(created) != expected_created_count(preview):
            raise ValueError("Revit created a different number of elements than reviewed.")
        if transaction.Commit() != states.Committed or transaction.GetStatus() != states.Committed:
            raise ValueError("Revit did not commit the provisional CAD layout.")
        if any(document.GetElement(identifier) is None for identifier in created):
            raise ValueError("A created CAD layout element is missing at readback.")
        require_ask(context)
        if group.Assimilate() != states.Committed or group.GetStatus() != states.Committed:
            raise ValueError("Revit did not transfer the CAD layout to the bridge.")
        handed_off = True
    except Exception:
        if not handed_off and not rollback(transaction, group):
            raise RuntimeError(
                "The CAD layout did not close cleanly. The bridge must roll it back.")
        raise
    finally:
        for scope in (transaction, group):
            try:
                scope.Dispose()
            except Exception:
                pass
    return {"status": "awaiting_bridge_decision",
            "preview_sha256": baseline["preview_sha256"],
            "created_element_ids": [str(identifier.Value) for identifier in created],
            "metadata_readback": measurements.get("metadata_readback", []),
            "provenance_tag_count": len(measurements.get("provenance_tags", [])),
            "measurements": measurements,
            "transaction": name}


try:
    active_project, modify_inputs = doc, inputs
except NameError:
    pass
else:
    # Let errors propagate so pyRevit rolls back its outer group.
    result = apply(active_project, modify_inputs, __agent__)
