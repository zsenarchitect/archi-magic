# -*- coding: utf-8 -*-
"""Storeys at grade: pure decision logic, the command line, and the reader with stand-ins."""
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(0, str(SCRIPTS))

import storeys_at_grade as sg  # noqa: E402
import storeys_report  # noqa: E402


def door(i, level, x, from_room=None, to_room=None, exterior=False, z=0.0):
    return {"id": i, "mark": str(i), "level_id": level, "location": [x, 0.0, z], "facing": [0.0, 1.0],
            "host": "wall", "exterior_wall": exterior, "from_room": from_room, "to_room": to_room,
            "room_read_failed": False}


def room(i, level, name="Room", area=60.0):
    return {"id": i, "number": str(i), "name": name, "level_id": level, "area_sf": area}


def ground(x, z, size=10.0):
    a, b, c, d = [x - size, -size, z], [x + size, -size, z], [x + size, size, z], [x - size, size, z]
    return [[a, b, c], [a, c, d]]


def sloped_building(site=None):
    """Level 1 at 0 ft and Level 3 at 24 ft both have an entrance. The site stops at 12 ft."""
    return {
        "kind": "storeys-read", "phase": {"id": 1, "name": "New Construction"}, "complete": True,
        "levels": [{"id": 1, "name": "Level 1", "elevation_ft": 0.0},
                   {"id": 2, "name": "Level 2", "elevation_ft": 12.0},
                   {"id": 3, "name": "Level 3", "elevation_ft": 24.0}],
        "rooms": [room(10, 1), room(20, 2), room(21, 2), room(30, 3, "Porch"), room(31, 3, "Store", 200.0),
                  room(32, 3, "Office")],
        "doors": [door(101, 1, 0.0, to_room=10, exterior=True),
                  door(201, 2, 50.0, from_room=20, to_room=21),
                  door(301, 3, 100.0, from_room=30, exterior=True, z=24.0),
                  door(302, 3, 110.0, from_room=30, to_room=31, z=24.0),
                  door(303, 3, 130.0, from_room=31, to_room=32, z=24.0)],
        "site": site if site is not None else {
            "elements": 1, "z_max_ft": 12.0, "triangles": ground(0.0, 0.0) + ground(100.0, 12.0),
            "truncated": False},
    }


def levels_of(report):
    return dict((row["name"], row) for row in report["levels"])


def classes_of(report):
    return dict((row["id"], row["class"]) for row in report["spaces"])


def test_two_storeys_at_grade_are_both_reported():
    report = sg.analyze(sloped_building())
    assert report["at_grade"] == ["Level 1", "Level 3"]
    assert any("More than one storey is at grade: Level 1, Level 3." == n for n in report["notes"])
    levels = levels_of(report)
    assert [levels[n]["outside_doors"] for n in ("Level 1", "Level 2", "Level 3")] == [1, 0, 1]
    assert levels["Level 2"]["status"] == sg.NO_DOOR


def test_site_that_stops_below_an_entrance_storey_is_reported_and_the_storey_kept():
    report = sg.analyze(sloped_building())
    levels = levels_of(report)
    assert levels["Level 1"]["site"] == sg.SITE_OK
    assert levels["Level 3"]["status"] == sg.AT_GRADE
    assert levels["Level 3"]["site"] == sg.SITE_INCOMPLETE
    assert "stops below" in levels["Level 3"]["site_reason"]
    assert "above ground" not in json.dumps(report)


@pytest.mark.parametrize("site,reason", [
    ({"elements": 0, "z_max_ft": None, "triangles": []}, "no topography"),
    ({"elements": 1, "z_max_ft": 40.0, "triangles": []}, "no site ground near"),
    ({"elements": 1, "z_max_ft": 40.0, "triangles": ground(100.0, 12.0)}, "below the level"),
])
def test_other_site_gaps_are_incomplete_too(site, reason):
    row = levels_of(sg.analyze(sloped_building(site)))["Level 3"]
    assert row["site"] == sg.SITE_INCOMPLETE and reason in row["site_reason"]


def test_truncated_site_read_is_not_called_complete():
    site = {"elements": 1, "z_max_ft": 40.0, "triangles": [], "truncated": True}
    assert levels_of(sg.analyze(sloped_building(site)))["Level 3"]["site"] == sg.SITE_NOT_CHECKED


@pytest.mark.parametrize("name", ["Lift Lobby", "Store", "Zz"])
def test_lobby_through_a_vestibule_is_entrance_space_whatever_its_name(name):
    read = sloped_building()
    read["rooms"][4]["name"] = name
    spaces = classes_of(sg.analyze(read))
    assert spaces[30] == sg.DIRECT
    assert spaces[31] == sg.VESTIBULE
    assert 32 not in spaces and 20 not in spaces


def test_a_large_room_with_the_outside_door_is_not_a_vestibule():
    read = sloped_building()
    read["rooms"][3]["area_sf"] = 900.0
    assert classes_of(sg.analyze(read))[31] == sg.NEXT_TO


@pytest.mark.parametrize("kwargs,expected", [
    (dict(from_room=30, exterior=True), "exterior_wall_one_room"),
    (dict(from_room=30), "one_room_only"),
    (dict(exterior=True), "exterior_wall_no_room"),
    (dict(from_room=30, to_room=31, exterior=True), "exterior_wall_two_rooms"),
    (dict(from_room=30, to_room=31), None),
    (dict(), None),
])
def test_evidence_class(kwargs, expected):
    assert sg.evidence_of(door(1, 1, 0.0, **kwargs)) == expected


def test_one_sided_door_in_an_inner_wall_is_weak_and_asks_for_confirmation():
    read = sloped_building()
    read["doors"][2]["exterior_wall"] = False
    report = sg.analyze(read)
    row = levels_of(report)["Level 3"]
    assert row["status"] == sg.POSSIBLE and row["site"] == sg.SITE_INCOMPLETE
    assert "shaft" in [d for d in report["doors"] if d["id"] == 301][0]["uncertain"]
    assert classes_of(report)[30] == sg.MAYBE_DIRECT
    assert classes_of(report)[31] == sg.MAYBE_VESTIBULE
    named = sg.analyze(read, entrance_ids=[301])
    assert levels_of(named)["Level 3"]["status"] == sg.AT_GRADE


def test_architect_answers_drive_the_decision_flag():
    read = sloped_building()
    assert sg.analyze(read)["decision_ready"] is False
    assert sg.analyze(read)["to_confirm"] == ["Level 1", "Level 3"]
    assert sg.analyze(read, confirmed_levels=["Level 1", "Level 3"])["decision_ready"] is True
    report = sg.analyze(read, rejected_ids=[301])
    assert levels_of(report)["Level 3"]["status"] == sg.REJECTED
    with pytest.raises(ValueError):
        sg.analyze(read, confirmed_levels=["Level 9"])
    with pytest.raises(ValueError):
        sg.analyze(read, entrance_ids=[999])


def test_a_level_with_no_rooms_is_not_checked_and_a_door_with_no_level_gets_one():
    read = sloped_building()
    read["rooms"] = [r for r in read["rooms"] if r["level_id"] != 2]
    read["doors"][1].update(from_room=None, to_room=None)
    read["doors"][2]["level_id"] = -1
    levels = levels_of(sg.analyze(read))
    assert levels["Level 2"]["status"] == sg.NO_ROOMS
    assert levels["Level 3"]["status"] == sg.AT_GRADE


def test_command_line_exit_codes(tmp_path, capsys):
    path = tmp_path / "read.json"
    path.write_text(json.dumps({"payload": json.dumps(sloped_building())}), encoding="ascii")
    out = tmp_path / "report.json"
    assert storeys_report.main(["--read", str(path), "--out", str(out)]) == 1
    text = capsys.readouterr().out
    assert "site model incomplete at this level" in text and "3D view or a section" in text
    assert json.loads(out.read_text())["at_grade"] == ["Level 1", "Level 3"]
    assert storeys_report.main(["--read", str(path), "--confirmed-level", "Level 1",
                                "--confirmed-level", "Level 3"]) == 0
    assert storeys_report.main(["--read", str(path), "--entrance", "x"]) == 2


class Collector(object):
    def __init__(self, data, document):
        self.data, self.document, self.items = data, document, []

    def OfCategory(self, category):
        self.items = self.data.get((self.document, category), [])
        return self

    def OfClass(self, cls):
        self.items = self.data.get((self.document, cls), [])
        return self

    def WhereElementIsNotElementType(self):
        return self

    def __iter__(self):
        return iter(self.items)


def pt(x, y, z):
    return NS(X=x, Y=y, Z=z)


def test_reader_uses_the_phase_and_reads_linked_site_ground(monkeypatch):
    phase = NS(Id=NS(Value=1), Name="New Construction")
    link_doc = "linked"

    class HostDoc(object):
        IsFamilyDocument = False
        Phases = [phase]

    host = HostDoc()

    def make_room(i, phase_id):
        # In Revit, CreatedPhaseId of a room is always -1. Only the parameter has the phase.
        def parameter(bip):
            if bip == "room-phase":
                return None if phase_id is None else NS(AsElementId=lambda: NS(Value=phase_id))
            return NS(AsString=lambda: "Lobby")
        return NS(Id=NS(Value=i), Area=60.0, CreatedPhaseId=NS(Value=-1), LevelId=NS(Value=1),
                  get_Parameter=parameter)

    inside = make_room(30, 1)
    asked = []

    def make_door(i, status, function):
        return NS(Id=NS(Value=i), LevelId=NS(Value=1), Location=NS(Point=pt(0.0, 0.0, 0.0)),
                  FacingOrientation=pt(0.0, 1.0, 0.0),
                  Host=NS(WallType=NS(Kind="Basic", Function=function)),
                  GetPhaseStatus=lambda pid: status, get_Parameter=lambda bip: None,
                  get_FromRoom=lambda p: asked.append(p) or inside, get_ToRoom=lambda p: None)

    corners = [pt(-5.0, -5.0, 0.0), pt(5.0, -5.0, 0.0), pt(0.0, 5.0, 0.0)]
    far = [pt(500.0, 500.0, 9.0), pt(501.0, 500.0, 9.0), pt(500.0, 501.0, 9.0)]
    triangles = [corners, far]
    mesh = NS(NumTriangles=2, get_Triangle=lambda i: NS(get_Vertex=lambda k: triangles[i][k]))
    link = NS(GetLinkDocument=lambda: link_doc, GetTotalTransform=lambda: NS(OfPoint=lambda v: v))
    data = {(host, "Level"): [NS(Id=NS(Value=1), Name="Level 1", ProjectElevation=0.0)],
            (host, "rooms"): [inside, make_room(31, 2), make_room(32, None)],
            (host, "doors"): [make_door(1, "New", "Exterior"), make_door(2, "Demolished", "Exterior")],
            (host, "Link"): [link],
            (link_doc, "topo"): [NS(get_Geometry=lambda options: [mesh])]}
    db = NS(Level="Level", RevitLinkInstance="Link", Options=lambda: None,
            BuiltInCategory=NS(OST_Rooms="rooms", OST_Doors="doors", OST_Topography="topo"),
            BuiltInParameter=NS(ALL_MODEL_MARK="mark", ROOM_NUMBER="number", ROOM_NAME="name",
                                ROOM_PHASE="room-phase"),
            FilteredElementCollector=lambda document: Collector(data, document))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    out = runpy.run_path(str(SCRIPTS / "read_storeys_at_grade.py"), init_globals={"doc": host, "inputs": {}})
    read = json.loads(out["result"]["payload"])
    assert asked == [phase]
    assert [d["id"] for d in read["doors"]] == [1]
    assert read["doors"][0]["from_room"] == 30 and read["doors"][0]["exterior_wall"] is True
    assert read["skipped"]["doors_not_in_phase"] == 1
    assert [r["id"] for r in read["rooms"]] == [30]
    assert read["skipped"]["rooms_not_in_phase"] == 1 and read["skipped"]["rooms_phase_unknown"] == 1
    assert "1 room(s) are missing: their phase could not be read." in sg.analyze(read)["notes"]
    assert read["site"]["elements"] == 1 and read["site"]["z_max_ft"] == 9.0
    assert len(read["site"]["triangles"]) == 1 and read["loaded_links"] == 1
    assert sg.analyze(read)["at_grade"] == ["Level 1"]
    bad = runpy.run_path(str(SCRIPTS / "read_storeys_at_grade.py"),
                         init_globals={"doc": host, "inputs": {"phase_id": 9}})
    assert bad["result"]["error"] == "bad_inputs"
