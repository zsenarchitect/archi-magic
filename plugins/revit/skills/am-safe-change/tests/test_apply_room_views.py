"""apply_room_views.py orchestration with fake probe and reader modules (issue #160)."""
from copy import deepcopy
import json
from pathlib import Path
import runpy
import sys
from types import ModuleType

import pytest

from apply_fakes import ElementId, FakeDocument, make_db

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))


def spec(name, side, room="5"):
    return {"name": name, "kind": "elevation", "room_id": room, "source": {"side": side},
            "type": {"id": "7", "uid": "t", "version": "1"}, "template": {"id": "8", "uid": "tp", "version": "1"}}


def make_args(views):
    snapshot = json.dumps({"rooms": [{"id": "5", "uid": "r", "host_plan": {"id": "2", "uid": "h"},
                                      "phase": {"id": "3", "uid": "p"}}]})
    proposal = json.dumps({"views": views})
    return {"room_views": {"rooms": ["5"]},
            "room_view_preflight": {"snapshot_json": snapshot, "proposal_json": proposal, "proposal_sha256": "abc"},
            "approved_proposal_sha256": "abc", "settings": {"scale": 48, "far_clip_mode": 1}}


class Rig(object):
    def __init__(self, monkeypatch):
        self.doc = FakeDocument()
        self.doc.state = {"views": []}
        self.stale = False
        self.bad_view = None
        self.fail_on = None
        self.modify_host = False
        self.next_id = 200
        rig = self

        reader = ModuleType("read_room_finish_boundaries")

        def native_preflight(document, selection, preflight):
            if rig.stale:
                raise ValueError("The saved project room view evidence has changed. Rebuild the preview.")
            return {"status": "verified"}

        reader.native_preflight = native_preflight

        probe = ModuleType("probe_room_views")
        probe.resolve = lambda document, identity: ElementId(int(identity["id"]))

        def create_view(document, spec_, host, room, scale, additions):
            if rig.fail_on == spec_["name"]:
                raise ValueError("The new elevation marker has no available trial slot.")
            rig.next_id += 2
            marker, view = rig.next_id - 1, rig.next_id
            additions.update((str(marker), str(view)))
            rig.doc.pending["added"] += [marker, view]
            if rig.modify_host:
                rig.doc.pending["modified"].append(2)
            rig.doc.state["views"].append(spec_["name"])
            return ElementId(view), ElementId(marker), 0

        def configure_view(document, view, spec_, template, scale, phase, clip_mode):
            assert (scale, clip_mode) == (48, 1)

        def verify_view(view, marker, slot, spec_, room, template, scale, phase, clip_mode, host=None):
            if rig.bad_view == spec_["name"]:
                raise ValueError("The created view does not match the reviewed far clip.")
            return {"name": spec_["name"], "view": {"id": str(view.Value), "uid": "u"}, "kind": spec_["kind"],
                    "room_id": spec_["room_id"]}

        probe.create_view, probe.configure_view, probe.verify_view = create_view, configure_view, verify_view
        for name, module in (("read_room_finish_boundaries", reader), ("probe_room_views", probe),
                             ("pyrevit.api", make_db(self.doc))):
            monkeypatch.setitem(sys.modules, name, module)
        sys.modules.pop("apply_room_views", None)
        sys.modules.pop("apply_guard", None)

    def run(self, args):
        values = runpy.run_path(str(SCRIPTS / "apply_room_views.py"),
                                init_globals={"doc": self.doc, "inputs": args})
        return values["result"]


@pytest.fixture
def rig(monkeypatch):
    return Rig(monkeypatch)


VIEWS = [spec("101 Interior Elevation 01", 0), spec("101 Interior Elevation 02", 1)]


def test_views_commit_once_with_one_assimilated_group(rig):
    result = rig.run(make_args(VIEWS))
    assert result["status"] == "applied"
    assert [v["name"] for v in result["views"]] == [v["name"] for v in VIEWS]
    assert result["added_ids"] == ["201", "202", "203", "204"]
    assert rig.doc.log == ["transaction started", "commit", "group assimilated"]


def test_stale_rooms_or_names_stop_before_any_transaction(rig):
    rig.stale = True
    with pytest.raises(ValueError) as stopped:
        rig.run(make_args(VIEWS))
    assert "stale" in str(stopped.value)
    assert rig.doc.log == []


@pytest.mark.parametrize("change", [
    lambda a: a.update(approved_proposal_sha256="other"),
    lambda a: a["settings"].update(scale=0),
    lambda a: a["settings"].update(far_clip_mode=3),
    lambda a: a.pop("settings"),
])
def test_unapproved_or_bad_settings_are_refused(rig, change):
    args = make_args(VIEWS)
    change(args)
    with pytest.raises(ValueError):
        rig.run(args)
    assert rig.doc.log == []


def test_failure_on_the_second_view_leaves_no_view(rig):
    rig.fail_on = VIEWS[1]["name"]
    with pytest.raises(ValueError) as stopped:
        rig.run(make_args(VIEWS))
    assert "rolled_back" in str(stopped.value)
    assert rig.doc.state["views"] == []
    assert "group assimilated" not in rig.doc.log


def test_a_measured_view_that_differs_rolls_everything_back(rig):
    rig.bad_view = VIEWS[0]["name"]
    with pytest.raises(ValueError) as stopped:
        rig.run(make_args(VIEWS))
    assert VIEWS[0]["name"] in str(stopped.value)
    assert rig.doc.state["views"] == []
    assert rig.doc.log[-1] == "group rolled back"


def test_a_modified_host_plan_is_an_unreviewed_effect(rig):
    rig.modify_host = True
    with pytest.raises(ValueError) as stopped:
        rig.run(make_args(VIEWS))
    assert "modified" in str(stopped.value)
    assert rig.doc.state["views"] == []
