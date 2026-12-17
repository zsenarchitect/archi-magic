# -*- coding: utf-8 -*-
"""Build, load and place a confirmed PDF spec family under Keep/Discard.

This is the Keep version of the two rollback probes. It has two modes,
because the family document and the project document are different runs:

- build_family: in a blank Generic Model family, create the box extrusion,
  the clearance zone and the PDF source parameters from the confirmed table.
  Flex each dimension, read the result back against the table, then hand
  the transaction group to the pyRevit Keep/Discard prompt. Save the RFA
  yourself after Keep, then verify it with read_verified_spec_family_rfa.py.
- load_place: in a project, load the verified RFA type and place one
  instance. The confirmed table must match the verified receipt. Read the
  loaded dimensions and PDF parameters back against the table, then hand
  the group to Keep/Discard.

Any failure rolls the group back and raises, so the bridge rolls back its
outer group. Not verified in live Revit yet. Qualify both modes first in
disposable files, after the rollback probes pass there.
"""

import os
import shutil
import tempfile
from uuid import uuid4

from pyrevit.api import DB

from probe_spec_family_box import AXES, TOLERANCE_FT, build, prepare, specification
from probe_spec_family_placement import load_and_place, validate_request
from spec_family_source_parameters import source_values


def require_ask(context):
    """Read the same in-force policy used by pyRevit's get_context."""
    if context is None or str(context.Mode) != "modify" or bool(context.Reckless):
        raise ValueError("Use a guarded pyRevit modify run with ask policy.")
    from System.Reflection import BindingFlags
    assembly = context.GetType().Assembly
    service = assembly.GetType("PyRevitLabs.PyRevit.Runtime.Agent.AgentRunService", False)
    method = service.GetMethod("PolicyNameInForce", BindingFlags.Static | BindingFlags.NonPublic) if service else None
    if method is None or str(method.Invoke(None, None)) != "ask":
        raise ValueError("The live pyRevit ask policy could not be established.")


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


def keep_transaction(document, title, work, context):
    """Run work(created) in a group, read back, then assimilate to the bridge."""
    name = title + " " + uuid4().hex
    states = DB.TransactionStatus
    group = DB.TransactionGroup(document, name)
    transaction = DB.Transaction(document, name)
    created = []
    handed_off = False
    try:
        if group.Start() != states.Started or transaction.Start() != states.Started:
            raise ValueError("Revit did not start the spec family transaction.")
        result = work(created)
        if transaction.Commit() != states.Committed or transaction.GetStatus() != states.Committed:
            raise ValueError("Revit did not commit the provisional spec family change.")
        if not created or any(document.GetElement(identifier) is None for identifier in created):
            raise ValueError("A created spec family element is missing at readback.")
        require_ask(context)
        if group.Assimilate() != states.Committed or group.GetStatus() != states.Committed:
            raise ValueError("Revit did not transfer the spec family change to the bridge.")
        handed_off = True
    except Exception:
        if not handed_off and not rollback(transaction, group):
            raise RuntimeError(
                "The spec family change did not close cleanly. The bridge must roll it back.")
        raise
    finally:
        for scope in (transaction, group):
            try:
                scope.Dispose()
            except Exception:
                pass
    return dict(result, status="awaiting_bridge_decision", transaction=name,
                created_element_ids=[str(identifier.Value) for identifier in created])


def check_table_dimensions(measured_ft, dimensions):
    for axis, expected in zip(AXES, dimensions):
        if abs(measured_ft[axis] - expected) > TOLERANCE_FT:
            raise ValueError("The {} dimension differs from the confirmed table.".format(axis))


def build_family(document, args, context):
    if document is None or document.IsModifiable:
        raise ValueError("Use the family document without an active transaction.")
    require_ask(context)
    prepared = prepare(document, args, require_constraints=True)

    def work(created):
        measured = build(document, prepared, created)
        bounds = measured["geometry"]
        extents = dict(zip(AXES, [high - low for low, high in
                                   zip(bounds["min_ft"], bounds["max_ft"])]))
        check_table_dimensions(extents, prepared["dimensions"])
        if measured["source_parameters"] != prepared["metadata"]:
            raise ValueError("The PDF source parameters differ from the confirmed table.")
        return {"mode": "build_family", "geometry": bounds,
                "clearance_geometry": measured["clearance_geometry"],
                "flexed_geometry": measured["flexed_geometry"],
                "flexed_clearance": measured["flexed_clearance"],
                "dimensions_ft": dict(zip(AXES, prepared["dimensions"])),
                "source_parameters": measured["source_parameters"],
                "specification_sha256": args["specification_sha256"]}

    return keep_transaction(document, "Build reviewed equipment family", work, context)


def load_place(document, args, context):
    if document is None or document.IsModifiable:
        raise ValueError("Use the project document without an active transaction.")
    if not isinstance(args, dict) or set(args) != {
            "mode", "baseline", "type_name", "rfa_path", "rfa_sha256",
            "placement_level_relative_ft", "verified_rfa",
            "specification_json", "specification_sha256"}:
        raise ValueError("Supply the placement inputs and the confirmed specification.")
    require_ask(context)
    dimensions, spec = specification(args["specification_json"], args["specification_sha256"])
    metadata = source_values(spec)
    request = dict((key, args[key]) for key in (
        "baseline", "type_name", "rfa_path", "rfa_sha256",
        "placement_level_relative_ft", "verified_rfa"))
    baseline, type_name, coordinates, verified, data = validate_request(document, request)
    if verified.get("specification_sha256") != args["specification_sha256"]:
        raise ValueError("The verified RFA receipt covers a different confirmed table.")
    check_table_dimensions(verified["dimensions_ft"], dimensions)
    if verified["source_parameters"] != metadata:
        raise ValueError("The verified RFA PDF parameters differ from the confirmed table.")
    directory = tempfile.mkdtemp(prefix="archi-spec-family-apply-")
    try:
        path = os.path.join(directory, os.path.basename(args["rfa_path"]))
        with open(path, "wb") as stream:
            stream.write(data)

        def work(created):
            placement = load_and_place(document, path, baseline, type_name,
                                       coordinates, verified, created)
            check_table_dimensions(placement["dimensions_ft"], dimensions)
            if placement["source_parameters"] != metadata:
                raise ValueError("The loaded PDF parameters differ from the confirmed table.")
            return {"mode": "load_place", "placement": placement,
                    "rfa_sha256": args["rfa_sha256"],
                    "specification_sha256": args["specification_sha256"]}

        return keep_transaction(document, "Load and place reviewed equipment family",
                                work, context)
    finally:
        try:
            shutil.rmtree(directory)
        except OSError:
            pass


def apply(document, args, context):
    if not isinstance(args, dict) or args.get("mode") not in ("build_family", "load_place"):
        raise ValueError("Use mode build_family in the family, or load_place in the project.")
    if args["mode"] == "build_family":
        return build_family(document, dict((key, value) for key, value in args.items()
                                           if key != "mode"), context)
    return load_place(document, args, context)


try:
    active_document, modify_inputs = doc, inputs
except NameError:
    pass
else:
    # Let errors propagate so pyRevit rolls back its outer group.
    result = apply(active_document, modify_inputs, __agent__)
