"""apply_level_alignment.py with a fake Revit model (issue #168).

The fake model comes from test_read_level_alignment.py. The fake transaction group
here adds Assimilate and lets a test break one thing at a time.
"""
from pathlib import Path
import runpy
import sys
from types import ModuleType, SimpleNamespace as NS

import pytest

from test_read_level_alignment import (  # noqa: F401  (model is a pytest fixture)
    Changes, ElementId, FamilyInstance, Vector, model, read, verified_frame,
)

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from level_alignment_preview import probe_plan  # noqa: E402


@pytest.fixture
def apply(model, monkeypatch):
    query, doc, _, _ = model
    event = Changes()
    doc.Application.DocumentChanged = event
    doc.Regenerate = lambda: None
    log = []
    mode = NS(extra=False, drift=None, rollback_failure=False, fail_target=None)
    status = NS(Uninitialized="Uninitialized", Started="Started", Committed="Committed", RolledBack="RolledBack")

    def snapshot_of(document):
        return dict((i, (e.LevelId.Value, e.Offset, e.Location.Point.Z, e.Location.Rotation))
                    for i, e in document.elements.items() if isinstance(e, FamilyInstance))

    class Group:
        def __init__(self, document, name):
            self.document, self.name = document, name
            self.state = status.Uninitialized

        def GetStatus(self):
            return self.state

        def Start(self):
            self.baseline = snapshot_of(self.document)
            self.state = status.Started
            return self.state

        def RollBack(self):
            if mode.rollback_failure:
                raise RuntimeError("fixture rollback failure")
            for i, (level, offset, z, rotation) in self.baseline.items():
                item = self.document.elements[i]
                item.LevelId, item.Offset = ElementId(level), offset
                item.Location.Point.Z, item.Location.Rotation = z, rotation
            self.state = status.RolledBack
            log.append("group rolled back")
            return self.state

        def Assimilate(self):
            self.state = status.Committed
            log.append("group assimilated")
            return self.state

    class Transaction(Group):
        def Commit(self):
            now = snapshot_of(self.document)
            modified = [i for i, v in now.items() if self.baseline[i] != v]
            if mode.extra:
                modified.append(102)
            self.state = status.Committed
            log.append(("commit", modified))
            event.send(doc, self.name, "TransactionCommitted", modified)
            return self.state

    def rotate(document, element_id, axis, angle):
        if element_id.Value == mode.fail_target:
            raise ValueError("fixture rotation failure")
        document.GetElement(element_id).Location.Rotation += angle

    api = sys.modules["pyrevit.api"].DB
    api.TransactionGroup, api.Transaction, api.TransactionStatus = Group, Transaction, status
    api.XYZ = Vector
    api.Line = NS(CreateBound=lambda start, end: (start, end))
    api.ElementTransformUtils = NS(RotateElement=rotate)
    exceptions = ModuleType("Autodesk.Revit.Exceptions")
    exceptions.RegenerationFailedException = type("RegenerationFailedException", (Exception,), {})
    monkeypatch.setitem(sys.modules, "Autodesk.Revit.Exceptions", exceptions)
    for name in ("apply_level_alignment", "probe_level_alignment", "read_level_alignment"):
        sys.modules.pop(name, None)

    def run(plan, approved=None):
        values = runpy.run_path(
            str(SCRIPTS / "apply_level_alignment.py"),
            init_globals={"doc": doc, "inputs": {
                "plan": plan, "approved_basis_sha256": plan["basis_sha256"] if approved is None else approved}})
        return values["result"]

    return query, doc, run, mode, log


def plan_for(query, operation):
    request = {"operation": operation, "target_ids": ["101"]}
    if operation != "nearest_level":
        request["reference_id"] = "102"
    if operation != "rotation":
        request["verified_frame"] = verified_frame(read(query, **dict(request)))
    return request, probe_plan(read(query, **request))


@pytest.mark.parametrize("operation", ["rotation", "offset", "nearest_level"])
def test_each_operation_commits_once_and_reports_the_reviewed_state(apply, operation):
    query, doc, run, _, log = apply
    request, plan = plan_for(query, operation)
    result = run(plan)
    assert result["status"] == "applied"
    assert result["modified_ids"] == ["101"]
    expected = plan["changes"]["101"]
    assert result["targets"]["101"]["level_uid"] == expected["level_uid"]
    assert log == [("commit", [101]), "group assimilated"]
    # A second run on the same plan is stale: the model already changed.
    with pytest.raises(ValueError) as stale:
        run(plan)
    assert "stale" in str(stale.value)


def test_relevel_keeps_the_absolute_elevation(apply):
    query, doc, run, _, _ = apply
    _, plan = plan_for(query, "nearest_level")
    before_z = doc.elements[101].Location.Point.Z
    result = run(plan)
    assert doc.elements[101].Location.Point.Z == pytest.approx(before_z)
    assert doc.elements[101].LevelId.Value == 2
    assert result["targets"]["101"]["offset_ft"] == -2


def test_a_wrong_digest_stops_before_any_transaction(apply):
    query, _, run, _, log = apply
    _, plan = plan_for(query, "rotation")
    with pytest.raises(ValueError):
        run(plan, approved="0" * 64)
    assert log == []


def test_changed_reference_is_stale_and_changes_nothing(apply):
    query, doc, run, _, log = apply
    _, plan = plan_for(query, "rotation")
    doc.elements[102].Location.Rotation += 0.3
    with pytest.raises(ValueError) as stale:
        run(plan)
    assert "stale" in str(stale.value)
    assert log == []


def test_an_extra_modified_element_rolls_the_group_back(apply):
    query, doc, run, mode, log = apply
    request, plan = plan_for(query, "rotation")
    baseline = read(query, **request)
    mode.extra = True
    with pytest.raises(ValueError) as stopped:
        run(plan)
    assert "rolled_back" in str(stopped.value)
    assert log[-1] == "group rolled back"
    assert read(query, **request) == baseline


def test_wrong_elevation_after_a_correct_level_and_offset_rolls_back(apply):
    query, doc, run, _, log = apply
    request, plan = plan_for(query, "nearest_level")
    baseline = read(query, **request)
    target = doc.elements[101]

    def regenerate():
        if target.LevelId.Value == 2 and target.Offset == -2:
            target.Location.Point.Z += 0.1

    doc.Regenerate = regenerate
    with pytest.raises(ValueError) as stopped:
        run(plan)
    assert "rolled_back" in str(stopped.value)
    assert "group rolled back" in log
    assert read(query, **request) == baseline


def test_failure_while_applying_rolls_back_and_never_assimilates(apply):
    query, doc, run, mode, log = apply
    request, plan = plan_for(query, "rotation")
    baseline = read(query, **request)
    mode.fail_target = 101
    with pytest.raises(ValueError):
        run(plan)
    assert "group assimilated" not in log
    assert read(query, **request) == baseline


def test_failed_rollback_is_reported_as_unresolved(apply):
    query, _, run, mode, _ = apply
    _, plan = plan_for(query, "rotation")
    mode.extra = True
    mode.rollback_failure = True
    with pytest.raises(ValueError) as stopped:
        run(plan)
    assert "transaction_unresolved" in str(stopped.value)
