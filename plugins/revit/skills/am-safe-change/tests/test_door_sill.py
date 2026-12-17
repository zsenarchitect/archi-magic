# -*- coding: utf-8 -*-
"""Tests for scripts/apply_door_sill.py (issue #299) with a fake Revit.

The preview comes from the real plan in am-modeling-helpers
(scripts/lib/door_thresholds.py), so the two skills stay in step.

Run either way:
    python -m pytest plugins/revit/skills/am-safe-change/tests -q
    python plugins/revit/skills/am-safe-change/tests/test_door_sill.py
"""
import copy
import os
import runpy
import sys
from types import SimpleNamespace as NS

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
PLAN_LIB = os.path.join(HERE, "..", "..", "am-modeling-helpers", "scripts", "lib")
sys.path.insert(0, PLAN_LIB)

import door_thresholds as dt  # noqa: E402

STRING = "String"


class Id(object):
    def __init__(self, value):
        self.Value = int(value)


class Param(object):
    def __init__(self, value="", read_only=False, storage=STRING, set_ok=True):
        self.value, self.IsReadOnly, self.StorageType, self.set_ok = value, read_only, storage, set_ok

    def AsString(self):
        return self.value

    def Set(self, value):
        if self.set_ok:
            self.value = value
        return self.set_ok


class Door(object):
    def __init__(self, eid, params):
        self.Id, self.params = Id(eid), params

    def GetParameters(self, name):
        return list(self.params.get(name, []))


class Document(object):
    def __init__(self, doors, workshared=False, borrowed=()):
        self.doors = dict((d.Id.Value, d) for d in doors)
        self.IsWorkshared, self.borrowed = workshared, set(borrowed)
        self.transactions = []

    def GetElement(self, element_id):
        return self.doors.get(element_id.Value)


class Transaction(object):
    def __init__(self, doc, name):
        self.doc, self.name, self.state = doc, name, None
        doc.transactions.append(self)

    def Start(self):
        self.state = "started"

    def Commit(self):
        self.state = "committed"

    def RollBack(self):
        self.state = "rolled back"

    def HasStarted(self):
        return self.state is not None

    def HasEnded(self):
        return self.state in ("committed", "rolled back")


def room(rid, finish):
    return {"id": rid, "number": str(rid), "name": "Room", "finish": finish}


def door_row(eid, a, b, sill=""):
    return {"id": eid, "mark": "D%d" % eid, "level": "Level 1", "sill": sill, "sill_found": True,
            "sill_read_only": False, "from_room": room(10 + eid, a), "to_room": room(20 + eid, b)}


READ = {"kind": "door-threshold-read", "sill_parameter": "SILL", "finish_parameter": "Floor Finish",
        "phase": {"id": 1, "name": "New Construction"},
        "doors": [door_row(1, "CPT", "TZ"), door_row(2, "RF", "CPT"), door_row(3, "CPT", "CPT")],
        "details": [{"sheet_id": 9, "sheet_number": "A-501", "view_id": 91,
                     "view_name": "Carpet to Terrazzo", "detail_number": "5"},
                    {"sheet_id": 9, "sheet_number": "A-501", "view_id": 92,
                     "view_name": "Rubber to Carpet", "detail_number": "6"}],
        "missing": [], "complete": True}

MAP = {"confirmed": True, "codes": {"CPT": ["carpet"], "TZ": ["terrazzo"], "RF": ["rubber"]}}


def plan(finish_map=None):
    analysis = dt.analyse(READ, dt.load_map(finish_map or MAP))
    return dt.build_preview(analysis)


@pytest.fixture
def fake(monkeypatch):
    def make(doc):
        db = NS(ElementId=Id, Transaction=Transaction, StorageType=NS(String=STRING),
                WorksharingUtils=NS(GetCheckoutStatus=lambda d, i: (
                    "OwnedByOtherUser" if i.Value in doc.borrowed else "NotOwned")))
        monkeypatch.setitem(sys.modules, "System", NS(Int64=int))
        monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
        monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))

        def run(preview):
            return runpy.run_path(os.path.join(SCRIPTS, "apply_door_sill.py"),
                                  init_globals={"doc": doc, "inputs": {"preview": preview}})["result"]
        return run
    return make


def doors(override=None):
    params = {1: [Param()], 2: [Param()], 3: [Param()]}
    params.update(override or {})
    return [Door(i, {"SILL": p}) for i, p in params.items()]


def test_plan_has_two_clear_matches():
    preview = plan()
    assert [(s["element_id"], s["value"]) for s in preview["steps"]] == [(1, "5/A-501"), (2, "6/A-501")]
    assert [d["status"] for d in preview["not_changed"]] == [dt.SAME]


def test_apply_writes_only_the_clear_matches(fake):
    doc = Document(doors())
    result = fake(doc)(plan())
    assert result["rows"] == [[1, "5/A-501"], [2, "6/A-501"]]
    assert result["steps_applied"] == 2 and result["parameter"] == "SILL"
    assert doc.doors[3].params["SILL"][0].value == ""
    assert [t.state for t in doc.transactions] == ["committed"]


def test_apply_refuses_a_blocked_preview(fake):
    doc = Document(doors())
    blocked = plan(dict(MAP, confirmed=False))
    assert blocked["blocked"] is True
    with pytest.raises(ValueError) as err:
        fake(doc)(blocked)
    assert "BLOCKED" in str(err.value)
    assert doc.transactions == []  # no transaction started


def test_apply_refuses_a_hand_edited_blocked_flag(fake):
    doc = Document(doors())
    edited = plan(dict(MAP, confirmed=False))
    edited["blocked"] = False
    edited["steps"] = plan()["steps"]
    with pytest.raises(ValueError):
        fake(doc)(edited)
    assert doc.transactions == []


def test_apply_refuses_a_preview_from_another_recipe(fake):
    preview = plan()
    preview["recipe"] = "instance-flag"
    with pytest.raises(ValueError):
        fake(Document(doors()))(preview)


def test_stale_value_stops_before_any_write(fake):
    doc = Document(doors({2: [Param("4/A-502")]}))
    with pytest.raises(ValueError) as err:
        fake(doc)(plan())
    assert "Model changed since the preview" in str(err.value)
    assert doc.doors[1].params["SILL"][0].value == ""  # door 1 is checked first, still not written
    assert doc.transactions[0].state == "rolled back"


def test_two_parameters_with_the_same_name_stop(fake):
    doc = Document(doors({1: [Param(), Param()]}))
    with pytest.raises(ValueError) as err:
        fake(doc)(plan())
    assert "2 parameters named" in str(err.value)
    assert doc.transactions[0].state == "rolled back"


@pytest.mark.parametrize("param", [Param(read_only=True), Param(storage="Double")])
def test_read_only_or_non_text_parameter_stops(fake, param):
    doc = Document(doors({2: [param]}))
    with pytest.raises(ValueError):
        fake(doc)(plan())
    assert doc.transactions[0].state == "rolled back"


def test_borrowed_door_stops(fake):
    doc = Document(doors(), workshared=True, borrowed=[2])
    with pytest.raises(ValueError) as err:
        fake(doc)(plan())
    assert "borrowed" in str(err.value)
    assert doc.transactions[0].state == "rolled back"


def test_set_returning_false_rolls_back_the_earlier_write(fake):
    doc = Document(doors({2: [Param(set_ok=False)]}))
    with pytest.raises(ValueError) as err:
        fake(doc)(plan())
    assert "did not set" in str(err.value)
    assert doc.transactions[0].state == "rolled back"


def test_a_missing_door_stops(fake):
    doc = Document(doors())
    del doc.doors[2]
    with pytest.raises(ValueError) as err:
        fake(doc)(plan())
    assert "is gone" in str(err.value)


def test_duplicate_step_for_one_door_is_refused(fake):
    preview = plan()
    preview["steps"].append(copy.deepcopy(preview["steps"][0]))
    with pytest.raises(ValueError):
        fake(Document(doors()))(preview)


# --- the recipe's terminal steps around the apply script -------------------


def ownership_read(statuses):
    return {"workshared": True, "user": "user-a",
            "elements": [{"id": i, "exists": True, "status": s, "owner": "user-b" if s == "OwnedByOtherUser" else "",
                          "updates": "CurrentWithCentral", "category": "Doors", "name": "Door"}
                         for i, s in statuses]}


def annotated(statuses):
    sys.path.insert(0, os.path.join(SCRIPTS, "lib"))
    import ownership as ow
    preview = plan()
    assert sorted(ow.target_ids(preview)) == [1, 2]
    return ow.annotate(preview, ow.check(ownership_read(statuses)))


def test_apply_accepts_the_preview_after_a_clean_ownership_check(fake):
    doc = Document(doors(), workshared=True)
    result = fake(doc)(annotated([(1, "NotOwned"), (2, "OwnedByCurrentUser")]))
    assert result["rows"] == [[1, "5/A-501"], [2, "6/A-501"]]


def test_apply_refuses_the_preview_when_the_ownership_check_found_a_borrowed_door(fake):
    doc = Document(doors(), workshared=True)
    with pytest.raises(ValueError) as err:
        fake(doc)(annotated([(1, "NotOwned"), (2, "OwnedByOtherUser")]))
    assert "BLOCKED" in str(err.value)
    assert doc.transactions == []


def test_verify_commit_reads_the_preview_columns(tmp_path):
    import json
    import subprocess
    preview = tmp_path / "preview.json"
    preview.write_text(json.dumps(plan()), encoding="utf-8")
    reread = tmp_path / "reread.json"

    def verify(rows):
        reread.write_text(json.dumps({"columns": ["ElementId", "Mark", "SILL"], "rows": rows, "missing": []}),
                          encoding="utf-8")
        return subprocess.run([sys.executable, os.path.join(SCRIPTS, "verify_commit.py"),
                               "--preview", str(preview), "--reread", str(reread)],
                              capture_output=True, text=True)
    good = verify([[1, "D1", "5/A-501"], [2, "D2", "6/A-501"]])
    assert good.returncode == 0, good.stdout + good.stderr
    assert "Verified by re-read: 2 of 2" in good.stdout
    bad = verify([[1, "D1", "5/A-501"], [2, "D2", ""]])
    assert bad.returncode == 1


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
