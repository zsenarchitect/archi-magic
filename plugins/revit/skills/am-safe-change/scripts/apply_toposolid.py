# -*- coding: utf-8 -*-
"""EXECUTE step for Toposolid vertex alignment and Toposolid-to-floor conversion (issue #167).
Verified live on Revit 2026 (see recipes/datums-and-geometry/toposolid.md). Revit 2026 only, like the probes it builds on.

inputs: the output of `python toposolid_apply_plan.py alignment|floor probe-input.json`:
    {"mode": "alignment" | "floor", "plan": {...probe input...}, "approved_input_sha256": "<64 hex>"}
    The digest must be the digest of the plan the user approved. A plan with another value is refused.

mode alignment: move the reviewed Toposolid vertices in Z only, so they touch the selected edge or pad face.
    1. Read the terrain again. It must equal the reviewed baseline (vertices, support id, UniqueId and
       version, tolerance, rows). Any difference stops the run with no change.
    2. In ONE transaction (inside a transaction group), set each vertex with SlabShapeEditor.ModifySubElement,
       using the probe's measured offset calibration.
    3. After the commit, read the terrain again. Each selected vertex must be at its planned Z within the
       tolerance and within the tolerance of the support, every other vertex must be unchanged, and
       Revit must report only the terrain as modified.
mode floor: make a floor from the Toposolid top boundary, with the shape of the reviewed plan.
    1. Read the Toposolid region again. It must equal the reviewed baseline. The profile must be valid.
    2. In ONE transaction (inside a transaction group), Floor.Create with the floor type and level of the
       plan, set the height offset, then shape the floor (boundary vertices, interior points, grade breaks).
    3. After the commit, read the new floor and compare it with the terrain (coverage, elevation, profile,
       type, level, offset) with the same check the probe uses. The terrain must be unchanged.
       Revit must report no modified and no deleted ids and must list the new floor as added.
Any difference: the group rolls back and the script raises. No difference: one undo step.

result (alignment) = {"status": "applied", "mode": "alignment", "vertices": [...], "toposolid": {...}}
result (floor)     = {"status": "applied", "mode": "floor", "floor": {...}, "geometry": {...}}
"""
import json

from pyrevit.api import DB

import apply_guard as guard
import toposolid_apply_plan as plan_lib
from probe_toposolid_alignment import measure_alignment
from probe_toposolid_floor_conversion import check_shape, profile_at_level, shape_floor
from probe_toposolid_vertex_offset import TOLERANCE_FT
from read_toposolid_floor_region import read_floor, read_region
from read_toposolid_vertices import element_id, project_identity, read_vertices
from toposolid_grade_check import compare_conversion

TRANSACTION_ALIGN = "Agent: Align Toposolid vertices"
TRANSACTION_FLOOR = "Agent: Make floor from Toposolid"


def check_document(document):
    project = project_identity(document)
    if document.IsReadOnly or document.IsModelInCloud:
        raise ValueError("Open a writable project that is not a cloud model.")
    return project


def apply_alignment(document, plan):
    project = check_document(document)
    baseline = plan["baseline"]
    if baseline.get("document") != project:
        raise ValueError("The open project differs from the reviewed alignment baseline.")
    alignment = baseline["alignment"]
    points = baseline["vertices_ft"]
    if len(set((point[0], point[1]) for point in points)) != len(points):
        raise ValueError("The terrain has stacked or duplicate XY vertices.")
    read_args = {"toposolid_id": baseline["toposolid"]["id"], "alignment": alignment["request"]}
    terrain_id = element_id(read_args["toposolid_id"], "Toposolid")
    tolerance = min(alignment["tolerance_ft"], TOLERANCE_FT)
    wanted = plan_lib.expected_vertices(points, alignment["rows"])
    held = {}

    def read():
        return json.loads(read_vertices(document, read_args)["snapshot_json"])

    def recheck():
        try:
            if read() != baseline:
                return ["The terrain, selected support or targets changed since the preview."]
        except ValueError as error:
            return ["The terrain could not be read again: %s" % error]
        return []

    def apply():
        held["measured"] = measure_alignment(document, terrain_id, alignment["rows"], points,
                                             alignment["tolerance_ft"])
        return None

    def verify(_applied):
        current = read()
        problems = plan_lib.vertex_problems(wanted, current["vertices_ft"], tolerance)
        after = current["alignment"]
        if (after["blocked"] or after["support"] != alignment["support"]
                or [row["after_ft"] for row in after["rows"]] != [row["after_ft"] for row in alignment["rows"]]):
            problems.append("The selected support or its projected targets changed during the alignment.")
            return problems
        for actual, row in zip(held["measured"], after["rows"]):
            if actual["position_ft"] != row["before_ft"]:
                problems.append("The independent read disagrees with the native vertex for point %s." % row["point"])
            bound = actual["elevation_error_ft"] + row["support_distance_ft"]
            if bound > after["tolerance_ft"]:
                problems.append("Point %s is %s ft from the support, above the tolerance." % (row["point"], bound))
        held["vertices"] = current["vertices_ft"]
        return problems

    effects = {"added": set(), "modified": set([baseline["toposolid"]["id"]]), "deleted": set()}
    outcome = guard.run_group(document, DB, TRANSACTION_ALIGN, recheck, apply, verify, effects)
    guard.raise_unless_applied(outcome)
    return {"status": "applied", "mode": "alignment", "toposolid": baseline["toposolid"],
            "vertices": held["vertices"], "measured": held["measured"]}


def apply_floor(document, plan):
    check_document(document)
    baseline = plan["baseline"]
    request = {"region_id": baseline["region"]["id"], "floor_type_id": baseline["floor_type"]["id"],
               "level_id": baseline["level"]["id"]}
    offset = plan["floor_offset_ft"]
    xy, area, z = plan["xy_tolerance_ft"], plan["area_tolerance_sqft"], plan["elevation_tolerance_ft"]
    check_shape(baseline, plan["shape"])
    floor_type = element_id(request["floor_type_id"], "floor type")
    level = element_id(request["level_id"], "level")
    held = {}

    def read_source():
        return json.loads(read_region(document, request)["snapshot_json"])

    def recheck():
        try:
            if read_source() != baseline:
                return ["The Toposolid source, floor type or level changed since the preview."]
            profiles = profile_at_level(baseline["profile_loops"], baseline["level_project_elevation_ft"])
            if not DB.BoundaryValidation.IsValidHorizontalBoundary(profiles):
                return ["Revit refused the Toposolid profile and holes as a floor boundary."]
            held["profiles"] = profiles
        except ValueError as error:
            return ["The Toposolid could not be read again: %s" % error]
        return []

    def apply():
        floor = DB.Floor.Create(document, held["profiles"], floor_type, level)
        held["floor_id"] = floor.Id
        parameter = floor.get_Parameter(DB.BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)
        if parameter is None or parameter.IsReadOnly or parameter.StorageType != DB.StorageType.Double:
            raise ValueError("The new floor offset parameter is unavailable.")
        if not parameter.Set(float(offset)) and parameter.AsDouble() != offset:
            raise ValueError("Revit refused the reviewed floor offset.")
        document.Regenerate()
        shape_floor(document, floor, plan["shape"])
        return floor

    def verify(_floor):
        problems = []
        candidate = json.loads(read_floor(document, {"floor_id": str(guard.id_text(held["floor_id"]))})["snapshot_json"])
        report = compare_conversion(baseline, candidate, area, z, xy, offset)
        held["candidate"], held["report"] = candidate["floor"], report
        if not report["matches_floor"]:
            problems.append("The new floor does not match the Toposolid within the reviewed limits: %s"
                            % json.dumps(report, sort_keys=True)[:600])
        if read_source() != baseline:
            problems.append("The Toposolid source changed during the conversion.")
        return problems

    def effects():
        return {"added_includes": set([guard.id_text(held["floor_id"])]), "modified": set(), "deleted": set()}

    outcome = guard.run_group(document, DB, TRANSACTION_FLOOR, recheck, apply, verify, effects,
                              exact=("modified", "deleted"))
    guard.raise_unless_applied(outcome)
    return {"status": "applied", "mode": "floor", "floor": held["candidate"], "geometry": held["report"]}


def apply_change(document, args):
    kind, plan = plan_lib.check_apply_input(args)
    if kind == "alignment":
        return apply_alignment(document, plan)
    return apply_floor(document, plan)


if "doc" in globals() and "inputs" in globals():
    result = apply_change(doc, inputs)  # noqa: F821
