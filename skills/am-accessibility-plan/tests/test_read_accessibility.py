"""Run read_accessibility.py against a small fake Revit API. No Revit needed."""
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "read_accessibility.py"


class Eid(object):
    def __init__(self, value):
        self.Value = value


class Param(object):
    def __init__(self, value, name="X", string=False):
        self._value = value
        self.HasValue = value is not None
        self.StorageType = "String" if string else "Double"
        self.Definition = NS(Name=name)

    def AsString(self):
        return self._value

    def AsDouble(self):
        return self._value

    def AsValueString(self):
        return str(self._value)


class Level(object):
    def __init__(self, i, name, elevation):
        self.Id, self.Name, self.Elevation = Eid(i), name, elevation


class Room(object):
    def __init__(self, i, number, name, level_id, area):
        self.Id, self.LevelId, self.Area, self.Location = Eid(i), Eid(level_id), area, None
        self._p = {"ROOM_NUMBER": Param(number, string=True), "ROOM_NAME": Param(name, string=True)}

    def get_Parameter(self, key):
        return self._p.get(key)


class Door(object):
    def __init__(self, i, level_id, width_ft, from_room, to_room, mark, hardware=None):
        self.Id, self.LevelId = Eid(i), Eid(level_id)
        self.Symbol = NS(FamilyName="Swing_Single", Name="36 x 84", Parameters=[],
                         get_Parameter=lambda key: None)
        self._p = {"DOOR_WIDTH": Param(width_ft) if width_ft else None,
                   "ALL_MODEL_MARK": Param(mark, string=True),
                   "ALL_MODEL_INSTANCE_COMMENTS": None}
        self._from, self._to = from_room, to_room
        self.Parameters = [Param(v, name=k, string=True) for k, v in (hardware or {}).items()]
        self.Location = NS(Point=NS(X=1.234, Y=5.678, Z=0.0))
        self.FacingOrientation = NS(X=0.0, Y=-1.0)
        self.FacingFlipped, self.HandFlipped = False, True

    def get_Parameter(self, key):
        return self._p.get(key)

    def get_FromRoom(self, phase):
        return self._from

    def get_ToRoom(self, phase):
        return self._to


class Collector(object):
    def __init__(self, elements):
        self._elements, self._kind = elements, None

    def __call__(self, document):
        return Collector(document.elements)

    def OfClass(self, cls):
        return Collector([e for e in self._elements if isinstance(e, cls)])

    def OfCategory(self, cat):
        return Collector([e for e in self._elements if getattr(e, "_cat", None) == cat])

    def WhereElementIsNotElementType(self):
        return self

    def __iter__(self):
        return iter(self._elements)


def make_db():
    ns = NS(
        BuiltInParameter=NS(ROOM_NUMBER="ROOM_NUMBER", ROOM_NAME="ROOM_NAME", DOOR_WIDTH="DOOR_WIDTH",
                            ALL_MODEL_MARK="ALL_MODEL_MARK",
                            ALL_MODEL_INSTANCE_COMMENTS="ALL_MODEL_INSTANCE_COMMENTS"),
        BuiltInCategory=NS(OST_Rooms="rooms", OST_Doors="doors"),
        StorageType=NS(String="String"),
        Element=NS(Name=NS(GetValue=lambda e: e.Name)),
        Level=Level, RevitLinkInstance=type("RevitLinkInstance", (), {}))
    ns.FilteredElementCollector = Collector([])
    return ns


def make_doc():
    levels = [Level(1, "Level 1", 0.0), Level(2, "Level 2", 12.0)]
    rooms = [Room(10, "101", "LOBBY", 1, 400.0), Room(11, "102", "TOILET", 1, 64.0),
             Room(12, "201", "OFFICE", 2, 90.0), Room(13, "103", "UNPLACED", 1, 0.0)]
    doors = [Door(20, 1, 3.0, None, rooms[0], "D1", {"Door Hardware": "PUSH BUTTON, CLOSER", "Fire Rating": "20"}),
             Door(21, 1, 2.5, rooms[0], rooms[1], "D2"),
             Door(22, 2, None, rooms[2], None, "D3")]
    for r in rooms:
        r._cat = "rooms"
    for d in doors:
        d._cat = "doors"
    doc = NS(IsFamilyDocument=False, Title="Example Model", Phases=[NS(Id=Eid(5), Name="New Construction")],
             elements=levels + rooms + doors)
    return doc


@pytest.fixture()
def run(monkeypatch):
    db = make_db()

    def go(inputs):
        monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
        monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
        return runpy.run_path(str(SCRIPT), init_globals={"doc": make_doc(), "inputs": inputs})["result"]
    return go


def test_without_scope_lists_levels_only(run):
    out = json.loads(run({})["payload"])
    assert out["needs_scope"] is True
    assert out["rooms"] == [] and out["doors"] == []
    levels = dict((l["name"], l) for l in out["levels"])
    assert levels["Level 1"]["rooms"] == 2 and levels["Level 1"]["doors"] == 2  # unplaced room not counted
    assert levels["Level 2"]["in_scope"] is False


def test_reads_rooms_and_doors_of_the_chosen_level(run):
    out = json.loads(run({"level_names": ["Level 1"]})["payload"])
    assert [r["number"] for r in out["rooms"]] == ["101", "102"]
    assert out["rooms"][0] == {"id": 10, "number": "101", "name": "LOBBY", "level": "Level 1", "area_ft2": 400.0}
    doors = dict((d["mark"], d) for d in out["doors"])
    assert sorted(doors) == ["D1", "D2"]
    assert doors["D1"]["width_in"] == 36.0 and doors["D1"]["from_room"] is None and doors["D1"]["to_room"] == 10
    assert doors["D1"]["hardware"] == {"Door Hardware": "PUSH BUTTON, CLOSER"}  # Fire Rating is not hardware
    assert doors["D2"]["from_room"] == 10 and doors["D2"]["to_room"] == 11
    assert doors["D1"]["location"] == [1.23, 5.68] and doors["D1"]["hand_flipped"] is True
    assert out["phase"] == {"id": 5, "name": "New Construction"}


def test_door_without_width_reads_as_null(run):
    out = json.loads(run({"level_ids": [2]})["payload"])
    assert out["doors"][0]["width_in"] is None and out["doors"][0]["to_room"] is None


def test_unknown_level_name_is_reported(run):
    out = json.loads(run({"level_names": ["Nope"]})["payload"])
    assert out["needs_scope"] is True
    assert any("Nope" in n for n in out["notes"])


def test_out_path_writes_the_full_read_and_returns_a_summary(run, tmp_path):
    target = tmp_path / "read.json"
    summary = run({"level_names": ["Level 1"], "out_path": str(target)})
    assert summary["doors"] == 2 and summary["rooms"] == 2 and summary["out_path"] == str(target)
    assert "payload" not in summary
    assert len(json.loads(target.read_text(encoding="utf-8"))["doors"]) == 2


def test_relative_out_path_is_refused(run):
    out = run({"level_names": ["Level 1"], "out_path": "read.json"})
    assert out["error"] == "bad_inputs"


def test_large_read_without_out_path_asks_for_a_file(run, monkeypatch):
    big = make_doc()
    for i in range(400):
        d = Door(1000 + i, 1, 3.0, big.elements[2], None, "X%d" % i)
        d._cat = "doors"
        big.elements.append(d)
    db = make_db()
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    out = runpy.run_path(str(SCRIPT), init_globals={"doc": big, "inputs": {"level_names": ["Level 1"]}})["result"]
    assert out["too_large"] is True and "out_path" in out["message"]


def test_script_has_no_f_strings():
    source = SCRIPT.read_text(encoding="utf-8")
    import re
    assert re.search(r"(?<![A-Za-z0-9_])[fF][rR]?[\"']", source) is None
