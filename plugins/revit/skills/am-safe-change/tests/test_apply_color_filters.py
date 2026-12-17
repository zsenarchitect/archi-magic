"""Tests for scripts/apply_color_filters.py (issue #141) with a fake Revit.

The heavy native helpers (rule creation, legend swatches, readback) have their own tests.
Here they are replaced with small fakes, so the tests cover the new logic: the stale-state
guard, reuse on a re-run, borrowing, and the rollback when the result differs.

Run: python -m pytest plugins/revit/skills/am-safe-change/tests/test_apply_color_filters.py -q
"""
from pathlib import Path
from types import SimpleNamespace as NS
import runpy
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


class Id(object):
    def __init__(self, value):
        self.Value = int(value)


class Model(object):
    """The fake document: filters and legend exist only after the write."""

    def __init__(self):
        self.written = False
        self.saved = None
        self.log = []
        self.workshared = False
        self.owner = ("OwnedByCurrentUser", "CurrentWithCentral")
        self.status = {}
        self.view = NS(Id=Id(31))

    IsWorkshared = property(lambda self: self.workshared)

    def GetElement(self, _id):
        return self.view

    def Regenerate(self):
        self.log.append("regenerate")


class Txn(object):
    def __init__(self, model, _name):
        self.model, self.state = model, "Uninitialized"

    def Start(self):
        self.state = "Started"
        self.model.saved = self.model.written
        return self.state

    def Commit(self):
        self.state = "Committed"
        return self.state

    def RollBack(self):
        self.model.written = self.model.saved
        self.state = "RolledBack"
        return self.state

    def Assimilate(self):
        self.state = "Committed"
        return self.state

    def GetStatus(self):
        return self.state


class Group(Txn):
    pass


def make(monkeypatch, model, fail_after=None, again_clean=True, proposal_override=None):
    legend = NS(Id=Id(41), Name=None, Scale=None)
    proposal = {"basis_sha256": "abc", "blocked": False, "no_change_candidate": False,
                "legend_name": "Legend", "legend_preflight": {
                    "state": "available", "resources": {"drafting": {"id": "7"}}}}
    proposal.update(proposal_override or {})
    display = {"kind": "change-preview"}
    snapshot = {"rows": [1], "types": [2], "link_candidate_ids": [], "native_rules": {"groups": []}}

    db = NS(Transaction=lambda doc, name: Txn(model, name), TransactionGroup=lambda doc, name: Group(model, name),
            TransactionStatus=NS(Started="Started", Committed="Committed", RolledBack="RolledBack",
                                 Pending="Pending"),
            ViewDrafting=NS(Create=lambda doc, ident: legend), ElementId=Id,
            WorksharingUtils=NS(GetCheckoutStatus=lambda doc, i: model.owner[0],
                                GetModelUpdatesStatus=lambda doc, i: model.owner[1]))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    monkeypatch.setitem(sys.modules, "System", NS(Int64=int))
    monkeypatch.setitem(sys.modules, "System.Diagnostics", NS(Stopwatch=NS(StartNew=lambda: NS(ElapsedMilliseconds=1))))
    monkeypatch.syspath_prepend(str(SCRIPTS))
    helpers = runpy.run_path(str(SCRIPTS / "duplicate_views.py"))

    def build(snap):
        current = dict(proposal, no_change_candidate=model.written and again_clean)
        return current, display

    def apply_filters(doc, view, order, baseline, prop):
        model.written = True
        model.log.append("filters")
        return {"order": ["601"], "added": {"601"}}

    def create_rows(doc, view, prop):
        model.log.append("rows")
        return {"v": {"region": "501", "note": "502"}}

    def verify_rows(doc, view, prop, pairs):
        if fail_after == "rows":
            raise ValueError("A native legend swatch differs from the reviewed color.")
        return {"id": "41"}

    def verify_filters(doc, view, baseline, trial):
        if fail_after == "filters":
            raise ValueError("A native filter differs from its reviewed rules or graphics.")
        return [{"filter_id": "601"}]

    def read_snapshot(doc, request):
        if fail_after == "source" and model.written:
            return dict(snapshot, rows=[9])
        return dict(snapshot)

    stubs = {
        "color_filter_trial": NS(apply_filters=apply_filters, fixture_view=lambda d, b, p: (model.view, ["601"]),
                                 verify_filters=verify_filters),
        "duplicate_views": NS(**helpers),
        "probe_color_legend": NS(create_rows=create_rows, read_snapshot=read_snapshot,
                                 validate_view=lambda v, p: None, verify_rows=verify_rows,
                                 verify_unchanged=lambda d, r, b, p: {"receipt": {"basis_sha256": "abc"}}),
        "view_color_preview": NS(build=build),
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)
    module = runpy.run_path(str(SCRIPTS / "apply_color_filters.py"))
    args = {"request": {"view_id": "31"}, "proposal": proposal, "preview": display}
    return module, args, legend


def test_apply_creates_filters_and_legend_and_keeps_them(monkeypatch):
    model = Model()
    module, args, legend = make(monkeypatch, model)
    result = module["apply"](model, args)
    assert result["status"] == "applied", result
    assert model.log == ["filters", "rows", "regenerate"]
    assert result["receipt"]["created_filter_ids"] == ["601"]
    assert result["receipt"]["legend_id"] == "41"
    assert (legend.Name, legend.Scale) == ("Legend", 1)
    assert model.written is True


def test_a_repeat_run_reuses_and_writes_nothing(monkeypatch):
    model = Model()
    module, args, _ = make(monkeypatch, model, proposal_override={"no_change_candidate": True})
    args["proposal"] = dict(args["proposal"], no_change_candidate=True)
    model.written = True
    result = module["apply"](model, args)
    assert result["status"] == "no_changes"
    assert model.log == []


@pytest.mark.parametrize("fault", ["rows", "filters", "source", "again"])
def test_a_result_that_differs_rolls_everything_back(monkeypatch, fault):
    model = Model()
    module, args, _ = make(monkeypatch, model, fail_after=None if fault == "again" else fault,
                           again_clean=fault != "again")
    result = module["apply"](model, args)
    assert result["status"] == "stopped" and result["rolled_back"] is True, result
    assert model.written is False


def test_changed_proposal_stops_before_any_write(monkeypatch):
    model = Model()
    module, args, _ = make(monkeypatch, model)
    args["preview"] = {"kind": "other"}
    with pytest.raises(ValueError, match="no longer matches"):
        module["apply"](model, args)
    assert model.log == []


def test_blocked_proposal_and_unavailable_legend_stop(monkeypatch):
    model = Model()
    module, args, _ = make(monkeypatch, model, proposal_override={"blocked": True})
    with pytest.raises(ValueError, match="blocked"):
        module["apply"](model, args)
    module, args, _ = make(monkeypatch, model, proposal_override={
        "legend_preflight": {"state": "name_taken", "resources": {}}})
    with pytest.raises(ValueError, match="legend"):
        module["apply"](model, args)
    assert model.log == []


def test_borrowing_needs_approval_and_other_owner_stops(monkeypatch):
    model = Model()
    model.workshared = True
    model.owner = ("NotOwned", "CurrentWithCentral")
    module, args, _ = make(monkeypatch, model)
    with pytest.raises(ValueError, match="not owned by you"):
        module["apply"](model, args)
    assert module["apply"](model, dict(args, allow_borrowing=True))["status"] == "applied"
    model2 = Model()
    model2.workshared = True
    model2.owner = ("OwnedByOtherUser", "CurrentWithCentral")
    module, args, _ = make(monkeypatch, model2)
    with pytest.raises(ValueError, match="borrowed or out of date"):
        module["apply"](model2, args)
    assert model2.log == []


def test_allow_borrowing_must_be_a_boolean(monkeypatch):
    model = Model()
    module, args, _ = make(monkeypatch, model)
    with pytest.raises(ValueError):
        module["apply"](model, dict(args, allow_borrowing="yes"))
