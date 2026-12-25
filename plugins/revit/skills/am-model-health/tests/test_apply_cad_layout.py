"""Offline tests for the Keep/Discard CAD layout creation wrapper.

The Revit geometry creation itself is covered by the rollback probe tests.
These tests fake the DB transaction group and the sibling modules, and check
the wrapper gates: preview digest, clean scan, verified probe records,
readback count, assimilate on success and rollback on failure.
"""

import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def load(monkeypatch, fault=None):
    calls = []
    states = NS(Started="started", Committed="committed", RolledBack="rolled_back",
                Uninitialized="new")

    class Scope:
        def __init__(self, _document, name):
            self.name = name
            self.state = states.Uninitialized
            calls.append(("scope", name))

        def Start(self):
            self.state = states.Started
            calls.append("start")
            return self.state

        def GetStatus(self):
            return self.state

        def Commit(self):
            calls.append("commit")
            self.state = states.RolledBack if fault == "commit_rolled_back" else states.Committed
            return self.state

        def Assimilate(self):
            calls.append("assimilate")
            self.state = states.Committed
            return self.state

        def RollBack(self):
            calls.append("rollback")
            if fault == "rollback_fails":
                raise RuntimeError("rollback failed")
            self.state = states.RolledBack
            return self.state

        def Dispose(self):
            calls.append("dispose")

    db = NS(Transaction=Scope, TransactionGroup=Scope, TransactionStatus=states)
    api = ModuleType("pyrevit.api")
    api.DB = db
    monkeypatch.setitem(sys.modules, "pyrevit.api", api)

    def stub(name, **attrs):
        module = ModuleType(name)
        for key, value in attrs.items():
            setattr(module, key, value)
        monkeypatch.setitem(sys.modules, name, module)
        return module

    stub("apply_family_placement",
         require_ask=lambda context: calls.append(("require_ask", context)))
    preview = {
        "status": "proposed",
        "proposal": {"unresolved": []},
        "metadata": {"status": "proposed", "assignments": [], "unresolved": []},
        "provenance": {"status": "no_tags", "matches": {}, "conflicts": [],
                       "missing_piece_keys": []},
        "existing_model_scan": {"status": "none_found", "candidates": [],
                                "unavailable": []},
        "wall_collision_scan": {"status": "none_measured", "measured": [],
                                "unresolved": []},
        "existing_room_boundaries": {"status": "none_found", "rooms": [],
                                     "unresolved": []},
        "placement_manifest": {"pieces": {
            "a": {"kind": "wall", "target_key": "wall-1"},
            "b": {"kind": "separator", "target_key": "room-1#0"},
            "c": {"kind": "room", "target_key": "room-1"}}},
    }
    if fault == "dirty_scan":
        preview["existing_model_scan"] = {"status": "candidates"}
    if fault == "already_created":
        preview["provenance"] = {
            "status": "matching_tags_pending_readback", "conflicts": [],
            "missing_piece_keys": [],
            "matches": {key: {"id": str(110 + index), "observed_sha256": "a" * 64}
                        for index, key in enumerate("abc")}}
        preview["existing_model_scan"] = {
            "status": "candidates", "unavailable": [],
            "candidates": [{"id": str(110 + index)} for index in range(3)]}
    baseline = {"status": "proposed", "preview_sha256": "digest-1",
                "preview_json": json.dumps(preview)}
    if fault == "changed_preview":
        baseline["preview_sha256"] = "digest-2"
    stub("preview_cad_layout_in_revit", read_preview=lambda doc, req: baseline)

    def create(document, reviewed, created):
        calls.append("create")
        count = 3 if fault == "wrong_count" else 4
        created.extend(NS(Value=100 + index) for index in range(count))
        if fault == "late_failure":
            raise ValueError("Late room placement failure.")
        return {"wall_axes_mm": {}, "metadata_readback": [],
                "provenance_tags": [{"piece_key": key} for key in "abc"]}

    stub("probe_cad_layout_in_revit", create_probe_geometry=create,
         install_failure_guard=lambda transaction: object())
    proof = {"preview_sha256": "other" if fault == "wrong_probe" else "digest-1"}
    stub("verify_cad_layout_probe", verify=lambda *records: proof,
         verify_measurements=lambda reviewed, measured: calls.append("verify_measurements"))
    monkeypatch.delitem(sys.modules, "apply_cad_layout", raising=False)
    import apply_cad_layout
    document = NS(IsReadOnly=False, IsModifiable=False,
                  GetElement=lambda identifier: None if fault == "missing_readback" else object())
    request = {"mode": "keep_apply", "preview": {}, "preview_sha256": "digest-1",
               "before": {}, "trial": {}, "after": {}}
    return apply_cad_layout, document, request, calls


def test_live_measurements_pass_the_real_check(monkeypatch):
    """Revit points are tuples. The real check accepts them only in the form of a run record."""
    module = load(monkeypatch)[0]
    monkeypatch.delitem(sys.modules, "verify_cad_layout_probe")
    from verify_cad_layout_probe import verify_measurements
    preview = {"proposal": {"tolerance_mm": 1, "level_mm": 0, "doors": [], "rooms": [],
                            "walls": [{"id": "wall-1", "axis": [[0, 0], [1000, 0]], "width_mm": 200}]},
               "door_choices": {}, "placement_manifest": {"pieces": {}}}
    measured = {"wall_axes_mm": {"wall-1": [(0.0, 0.0, 0.0), (1000.0, 0.0, 0.0)]},
                "wall_face_offsets_mm": {"wall-1": [[-100.0], [100.0]]},
                "door_cuts": {}, "rooms": {}, "metadata_readback": [], "provenance_tags": []}
    with pytest.raises(ValueError, match="wall axis"):
        verify_measurements(preview, measured)
    verify_measurements(preview, module.as_record(measured))


def test_keep_apply_assimilates_after_readback(monkeypatch):
    module, document, request, calls = load(monkeypatch)
    result = module.apply(document, request, "context")
    assert result["status"] == "awaiting_bridge_decision"
    assert result["preview_sha256"] == "digest-1"
    assert result["created_element_ids"] == ["100", "101", "102", "103"]
    assert result["metadata_readback"] == []
    assert result["provenance_tag_count"] == 3
    assert calls.count(("require_ask", "context")) == 2
    assert calls.index("create") < calls.index("verify_measurements") < calls.index("commit")
    assert calls.index("commit") < calls.index("assimilate")
    assert "rollback" not in calls


@pytest.mark.parametrize("fault,message", [
    ("changed_preview", "reviewed preview differs"),
    ("dirty_scan", "existing_model_scan"),
    ("wrong_probe", "different preview"),
    ("already_created", "already created"),
])
def test_gates_stop_before_any_transaction(monkeypatch, fault, message):
    module, document, request, calls = load(monkeypatch, fault)
    with pytest.raises(ValueError, match=message):
        module.apply(document, request, "context")
    assert "start" not in calls and "create" not in calls


@pytest.mark.parametrize("fault", ["late_failure", "wrong_count", "missing_readback",
                                   "commit_rolled_back"])
def test_failure_rolls_back_and_raises(monkeypatch, fault):
    module, document, request, calls = load(monkeypatch, fault)
    with pytest.raises((ValueError, RuntimeError)):
        module.apply(document, request, "context")
    assert "assimilate" not in calls
    assert "rollback" in calls


def test_failed_rollback_reports_unresolved(monkeypatch):
    module, document, request, calls = load(monkeypatch, "rollback_fails")
    # Make creation fail so the wrapper must roll back.
    def boom(doc, reviewed, created):
        raise ValueError("boom")
    monkeypatch.setattr(module, "create_probe_geometry", boom)
    with pytest.raises(RuntimeError, match="did not close cleanly"):
        module.apply(document, request, "context")


def test_wrong_mode_and_readonly_document_stop(monkeypatch):
    module, document, request, calls = load(monkeypatch)
    with pytest.raises(ValueError, match="keep_apply"):
        module.apply(document, dict(request, mode="rollback_probe"), "context")
    document.IsReadOnly = True
    with pytest.raises(ValueError, match="writable"):
        module.apply(document, request, "context")
    assert "start" not in calls
