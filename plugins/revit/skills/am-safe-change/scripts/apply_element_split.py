"""EXECUTE step for splitting walls and columns at levels (issue #151). Live status: see references/element-splits.md.

Run it with the CPython bridge, like probe_element_split.py. It keeps the change; the probe rolls it back.

inputs: {"source_request": {...}, "approval_json": "<exact text>", "approval_sha256": "<64 hex>"}
    source_request  = the query input of read_element_split_evidence.py (host_identity and scope).
    approval_json   = the reviewed approval file (kind element-split-readback-approval), exact text.
    approval_sha256 = the digest of that text that the user approved.
Scope: walls and straight vertical columns that split at levels. A floor row stops the run: a floor split
deletes and recreates the floor, so use the reviewed floor replacement trial first.

Steps:
    1. Read the model again with read_element_split_evidence and rebuild the split preview. Every source
       must still have its id AND UniqueId, its type, its geometry and its parameters. Any difference stops
       the run with no change. The preflight of probe_element_split.py does the same checks.
    2. In ONE transaction (inside a transaction group): split each column with Element.Split at each cut
       level, and make each wall piece (Wall.Create on its level, same type, same axis, same top rule), then
       copy the writable instance parameters of the source to each new piece.
    3. After the commit, read every piece back and compare it with the preview and the approval:
       extents, type, instance parameters, wall faces, conserved volume, no new joins.
       Revit must report the new pieces as added, the sources as modified, and nothing deleted.
    4. Any difference: the group rolls back and the script raises. No difference: one undo step.

result = {"status": "applied", "pieces": [{"source_id", "id", "uid"}], "added_ids": [...]}
"""
from System import Int64
from pyrevit.api import DB

import apply_guard as guard
import probe_element_split as probe
import read_element_split_evidence as reader
import verify_element_split as verifier

TRANSACTION = "Agent: Split walls and columns at levels"
KEYS = {"source_request", "approval_json", "approval_sha256"}


def apply_change(document, args):
    if not isinstance(args, dict) or set(args) != KEYS:
        raise ValueError("inputs needs source_request, approval_json and approval_sha256.")
    if document is None or document.IsFamilyDocument or document.IsReadOnly:
        raise ValueError("Open a writable project.")
    held = {}

    def recheck():
        try:
            full = dict(args, mode="rollback_trial", disposable_fixture=True)
            held["pre"] = probe.preflight(document, full)
        except ValueError as error:
            return ["The model no longer matches the reviewed split: %s" % error]
        snapshot = held["pre"][1]
        if any(row["category"] == "floor" for row in snapshot["elements"]):
            return ["A floor is in the scope. Floor splits are not applied by this script."]
        return []

    def apply():
        source, snapshot, inventory, approval, expected, facts, floor_basis = held["pre"]
        created = set()
        budget = reader.ReadBudget()
        requests = []
        for row in snapshot["elements"]:
            source_id = row["id"]
            if row["category"] == "wall":
                element = reader.selected(document, {"id": source_id, "uid": row["uid"]})
                ids = probe.split_wall(document, element, row, facts[source_id], expected[source_id], created, budget)
            else:
                ids = [DB.ElementId(Int64(int(source_id)))]
                for cut in sorted(row["cuts"], key=lambda item: item["elevation_ft"]):
                    probe.split_piece(document, ids, float(cut["elevation_ft"]), created, budget)
            for identifier in ids:
                requests.append({"source_id": source_id, "result": reader.identity(document.GetElement(identifier))})
        held["created"] = created
        held["requests"] = requests
        held["sources"] = set(expected)
        return requests

    def verify(requests):
        source, snapshot, inventory, approval, expected, facts, floor_basis = held["pre"]
        data = reader.main(document, {"host_identity": snapshot["host_identity"], "readback": requests})
        measured = probe.parse(data["readback_json"])
        problems = []
        comparison = verifier.verify(snapshot, probe.digest(source["snapshot_json"]), inventory,
                                     probe.digest(source["inventory_json"]), approval, measured)
        if comparison["status"] != "matched":
            problems.append("The pieces differ from the reviewed preview, types or instance parameters.")
        try:
            probe.verify_wall_pieces(document, requests, facts, measured)
        except ValueError as error:
            problems.append(str(error))
        return problems

    def effects():
        return {"added": held["created"], "modified": held["sources"], "deleted": set()}

    outcome = guard.run_group(document, DB, TRANSACTION, recheck, apply, verify, effects)
    guard.raise_unless_applied(outcome)
    pieces = [{"source_id": row["source_id"], "id": row["result"]["id"], "uid": row["result"]["uid"]}
              for row in held["requests"]]
    return {"status": "applied", "pieces": pieces, "added_ids": sorted(held["created"], key=int)}


if "doc" in globals() and "inputs" in globals():
    result = apply_change(doc, inputs)  # noqa: F821
