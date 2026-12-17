"""apply_element_split.py orchestration with fake probe, reader and verifier modules (issue #151).

The geometry checks live in probe_element_split.py and verify_element_split.py and have their own tests.
These tests check what the apply script adds: re-check before the change, one transaction, the
effects and the readback compared with the preview, and rollback on any difference.
"""
from copy import deepcopy
from pathlib import Path
import runpy
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest

from apply_fakes import ElementId, FakeDocument, make_db

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

SOURCE_REQUEST = {"host_identity": {"project_uid": "p", "path_sha256": "0" * 64}, "scope": []}
ARGS = {"source_request": SOURCE_REQUEST, "approval_json": "{}", "approval_sha256": "a" * 64}


def snapshot(*rows):
    return {"host_identity": SOURCE_REQUEST["host_identity"], "elements": list(rows)}


WALL = {"id": "10", "uid": "wall-uid", "category": "wall", "cuts": [{"id": "1", "uid": "l1", "elevation_ft": 12.0}]}
COLUMN = {"id": "20", "uid": "col-uid", "category": "structural_column",
          "cuts": [{"id": "1", "uid": "l1", "elevation_ft": 12.0}]}
FLOOR = {"id": "30", "uid": "floor-uid", "category": "floor", "cuts": []}


class Rig(object):
    def __init__(self, monkeypatch, rows):
        self.doc = FakeDocument()
        self.doc.state = {"pieces": 0}
        self.doc.elements = {10: object(), 20: object()}
        self.rows = rows
        self.stale = False
        self.verify_status = "matched"
        self.wall_error = None
        self.extra_modified = False
        self.fail_split = False
        self.next_id = 100
        self.calls = []
        rig = self

        probe = ModuleType("probe_element_split")

        def preflight(document, args):
            rig.calls.append("preflight")
            assert args["mode"] == "rollback_trial" and args["disposable_fixture"] is True
            if rig.stale:
                raise ValueError("The original wall faces differ.")
            expected = dict((r["id"], {"pieces": []}) for r in rig.rows)
            facts = dict((r["id"], {"wall_axis": None}) for r in rig.rows)
            source = {"snapshot_json": "S", "inventory_json": "I"}
            return source, snapshot(*rig.rows), {"elements": []}, {}, expected, facts, None

        def new_piece(source_id):
            if rig.fail_split:
                raise ValueError("The native split did not land at the reviewed elevation.")
            rig.next_id += 1
            rig.doc.state["pieces"] += 1
            rig.doc.pending["added"].append(rig.next_id)
            rig.doc.pending["modified"].append(int(source_id))
            rig.doc.elements[rig.next_id] = object()
            return ElementId(rig.next_id)

        def split_wall(document, element, row, facts, expected, created, budget):
            ids = [ElementId(int(row["id"])), new_piece(row["id"])]
            created.add(str(ids[1].Value))
            return ids

        def split_piece(document, ids, elevation, created, budget):
            ids.append(new_piece("20"))
            created.add(str(ids[-1].Value))

        def verify_wall_pieces(document, requests, facts, measured):
            if rig.wall_error:
                raise ValueError(rig.wall_error)

        probe.preflight, probe.split_wall, probe.split_piece = preflight, split_wall, split_piece
        probe.verify_wall_pieces = verify_wall_pieces
        probe.parse = lambda text: {"pieces": []}
        probe.digest = lambda text: "d" + text

        reader = ModuleType("read_element_split_evidence")

        class Budget(object):
            pass

        reader.ReadBudget = Budget
        reader.selected = lambda document, identity: object()
        reader.identity = lambda element: {"id": "r", "uid": "u"}
        reader.main = lambda document, request: {"readback_json": "R"}

        verifier = ModuleType("verify_element_split")
        verifier.verify = lambda *a: {"status": rig.verify_status}

        system = ModuleType("System")
        system.Int64 = int
        for name, module in (("probe_element_split", probe), ("read_element_split_evidence", reader),
                             ("verify_element_split", verifier), ("System", system),
                             ("pyrevit.api", make_db(self.doc))):
            monkeypatch.setitem(sys.modules, name, module)
        sys.modules.pop("apply_element_split", None)
        sys.modules.pop("apply_guard", None)

    def run(self, args=None):
        values = runpy.run_path(str(SCRIPTS / "apply_element_split.py"),
                                init_globals={"doc": self.doc, "inputs": args or deepcopy(ARGS)})
        return values["result"]


@pytest.fixture
def rig(monkeypatch):
    return lambda *rows: Rig(monkeypatch, list(rows))


def test_wall_and_column_split_commit_once_and_report_the_new_pieces(rig):
    r = rig(WALL, COLUMN)
    result = r.run()
    assert result["status"] == "applied"
    assert result["added_ids"] == ["101", "102"]
    assert [p["source_id"] for p in result["pieces"]] == ["10", "10", "20", "20"]
    assert r.doc.log == ["transaction started", "commit", "group assimilated"]
    assert r.doc.state["pieces"] == 2


def test_stale_preflight_stops_before_any_transaction(rig):
    r = rig(WALL)
    r.stale = True
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "stale" in str(stopped.value)
    assert r.doc.log == []


def test_a_floor_in_scope_stops_with_no_change(rig):
    r = rig(FLOOR)
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "Floor" in str(stopped.value)
    assert r.doc.log == []


def test_bad_inputs_are_refused(rig):
    r = rig(WALL)
    with pytest.raises(ValueError):
        r.run({"source_request": SOURCE_REQUEST})
    r.doc.IsReadOnly = True
    with pytest.raises(ValueError):
        r.run()
    assert r.doc.log == []


def test_a_split_failure_part_way_rolls_the_group_back(rig):
    r = rig(WALL, COLUMN)
    original = r.doc.state["pieces"]
    r.fail_split = True
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "rolled_back" in str(stopped.value)
    assert "group assimilated" not in r.doc.log
    assert r.doc.state["pieces"] == original


def test_readback_that_differs_from_the_preview_rolls_back(rig):
    r = rig(WALL)
    r.verify_status = "mismatch"
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "differ from the reviewed preview" in str(stopped.value)
    assert r.doc.log[-1] == "group rolled back"
    assert r.doc.state["pieces"] == 0


def test_wall_face_check_failure_rolls_back(rig):
    r = rig(WALL)
    r.wall_error = "The split wall faces moved in plan."
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "moved in plan" in str(stopped.value)
    assert r.doc.state["pieces"] == 0


def test_an_unplanned_modified_element_rolls_back(rig):
    r = rig(WALL)
    # A joined wall that Revit also changed: add an id outside the sources.
    real_send = r.doc.send

    def send(operation, effects):
        if operation == "TransactionCommitted":
            effects = dict(effects, modified=list(effects["modified"]) + [999])
        real_send(operation, effects)

    r.doc.send = send
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "modified" in str(stopped.value)
    assert r.doc.state["pieces"] == 0


def test_failed_rollback_is_unresolved(rig):
    r = rig(WALL)
    r.verify_status = "mismatch"
    r.doc.rollback_failure = True
    with pytest.raises(ValueError) as stopped:
        r.run()
    assert "transaction_unresolved" in str(stopped.value)
