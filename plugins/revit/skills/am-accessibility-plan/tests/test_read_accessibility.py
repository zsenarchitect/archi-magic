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


def pt(x, y, z=0.0):
    return NS(X=x, Y=y, Z=z)


class Seg(object):
    def __init__(self, a, b):
        self._pts = [pt(*a), pt(*b)]

    def GetCurve(self):
        return NS(Tessellate=lambda: self._pts)


def loop_segments(points):
    return [Seg(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]


RECT = [(0.0, 0.0), (20.0, 0.0), (20.0, 12.0), (0.0, 12.0)]
COLUMN = [(5.0, 5.0), (5.0, 6.0), (6.0, 6.0), (6.0, 5.0)]


class Room(object):
    def __init__(self, i, number, name, level_id, area, regions=None):
        self.Id, self.LevelId, self.Area, self.Location = Eid(i), Eid(level_id), area, None
        self._p = {"ROOM_NUMBER": Param(number, string=True), "ROOM_NAME": Param(name, string=True)}
        self._regions = regions

    def GetBoundarySegments(self, options):
        if self._regions is None:
            raise Exception("no boundary")
        return [loop_segments(r) for r in self._regions]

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
        self.HandOrientation = NS(X=1.0, Y=0.0)
        self.Host = NS(Width=0.5)
        self.FacingFlipped, self.HandFlipped = False, True

    def get_Parameter(self, key):
        return self._p.get(key)

    def get_FromRoom(self, phase):
        return self._from

    def get_ToRoom(self, phase):
        return self._to


class Ramp(object):
    """A ramp whose sloped face rises 1 ft over 12 ft (x from 8 to 20), plus a flat landing."""
    def __init__(self, i, level_id, z0, with_geometry=True):
        self.Id, self.LevelId, self.Name = Eid(i), Eid(level_id), "Ramp %d" % i
        self._z0, self._geometry = z0, with_geometry

    def GetTypeId(self):
        return Eid(900)

    def get_Geometry(self, options):
        if not self._geometry:
            return []
        z0 = self._z0
        slope_pts = [(8.0, 4.0, z0), (8.0, 8.0, z0), (20.0, 8.0, z0 + 1.0), (20.0, 4.0, z0 + 1.0)]
        flat_pts = [(20.0, 4.0, z0 + 1.0), (20.0, 8.0, z0 + 1.0), (24.0, 8.0, z0 + 1.0), (24.0, 4.0, z0 + 1.0)]

        def face(points, nz):
            edges = [NS(AsCurve=(lambda a=points[i], b=points[(i + 1) % 4]:
                                 NS(GetEndPoint=lambda k: pt(*(a if k == 0 else b))))) for i in range(4)]
            return NS(FaceNormal=NS(Z=nz), EdgeLoops=[edges])
        solid = NS(Faces=[face(slope_pts, 12.0 / (145.0 ** 0.5)), face(flat_pts, 1.0)])
        return [NS(GetInstanceGeometry=lambda: [solid])]

    def get_Parameter(self, key):
        return None


class LinkInstance(object):
    """A link instance. doc=None means the link is not loaded."""
    def __init__(self, i, link_doc, dx=100.0, dz=12.0):
        self.Id, self._doc = Eid(i), link_doc
        self._transform = NS(Origin=pt(dx, 0.0, dz), OfPoint=lambda p: pt(p.X + dx, p.Y, p.Z + dz),
                             OfVector=lambda v: v)
        self._cat = None

    def GetLinkDocument(self):
        return self._doc

    def GetTotalTransform(self):
        return self._transform


def make_link_doc(ramps):
    """A link document with one level (elevation 0 in its own coordinates) and the given ramps."""
    link_level = Level(1, "Link Level", 0.0)
    ramp_type = NS(get_Parameter=lambda key: Param(12.0))
    for r in ramps:
        r._cat = "ramps"
    return NS(IsFamilyDocument=False, Title="Linked Example", elements=[link_level] + ramps,
              GetElement=lambda i: link_level if i.Value == 1 else ramp_type)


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
        Options=lambda: NS(),
        SpatialElementBoundaryOptions=lambda: NS(),
        BuiltInParameter=NS(RAMP_ATTR_MIN_INV_SLOPE="RAMP_ATTR_MIN_INV_SLOPE", ROOM_NUMBER="ROOM_NUMBER", ROOM_NAME="ROOM_NAME", DOOR_WIDTH="DOOR_WIDTH",
                            ALL_MODEL_MARK="ALL_MODEL_MARK",
                            ALL_MODEL_INSTANCE_COMMENTS="ALL_MODEL_INSTANCE_COMMENTS"),
        BuiltInCategory=NS(OST_Rooms="rooms", OST_Doors="doors", OST_Ramps="ramps"),
        StorageType=NS(String="String"),
        Element=NS(Name=NS(GetValue=lambda e: e.Name)),
        Level=Level, RevitLinkInstance=LinkInstance)
    ns.FilteredElementCollector = Collector([])
    return ns


def make_doc():
    levels = [Level(1, "Level 1", 0.0), Level(2, "Level 2", 12.0)]
    rooms = [Room(10, "101", "LOBBY", 1, 400.0, [RECT, COLUMN]), Room(11, "102", "TOILET", 1, 64.0),
             Room(12, "201", "OFFICE", 2, 90.0), Room(13, "103", "UNPLACED", 1, 0.0)]
    doors = [Door(20, 1, 3.0, None, rooms[0], "D1", {"Door Hardware": "PUSH BUTTON, CLOSER", "Fire Rating": "20"}),
             Door(21, 1, 2.5, rooms[0], rooms[1], "D2"),
             Door(22, 2, None, rooms[2], None, "D3")]
    ramps = [Ramp(40, 1, 0.0), Ramp(41, 2, 12.0), Ramp(42, 1, 0.0, with_geometry=False)]
    for r in rooms:
        r._cat = "rooms"
    for d in doors:
        d._cat = "doors"
    for r in ramps:
        r._cat = "ramps"
    ramp_type = NS(get_Parameter=lambda key: Param(12.0))
    doc = NS(IsFamilyDocument=False, Title="Example Model", Phases=[NS(Id=Eid(5), Name="New Construction")],
             elements=levels + rooms + doors + ramps, GetElement=lambda i: ramp_type)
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
    assert out["rooms"][0]["name"] == "LOBBY" and out["rooms"][0]["area_ft2"] == 400.0
    assert out["rooms"][0]["boundary"] == {"outer": [[0.0, 0.0], [20.0, 0.0], [20.0, 12.0], [0.0, 12.0]],
                                          "inner": [[[5.0, 5.0], [5.0, 6.0], [6.0, 6.0], [6.0, 5.0]]]}
    assert out["rooms"][1]["boundary"] is None  # this room has no boundary segments
    doors = dict((d["mark"], d) for d in out["doors"])
    assert sorted(doors) == ["D1", "D2"]
    assert doors["D1"]["width_in"] == 36.0 and doors["D1"]["from_room"] is None and doors["D1"]["to_room"] == 10
    assert doors["D1"]["hardware"] == {"Door Hardware": "PUSH BUTTON, CLOSER"}  # Fire Rating is not hardware
    assert doors["D2"]["from_room"] == 10 and doors["D2"]["to_room"] == 11
    assert doors["D1"]["location"] == [1.23, 5.68] and doors["D1"]["hand_flipped"] is True
    assert doors["D1"]["facing"] == [0.0, -1.0] and doors["D1"]["hand"] == [1.0, 0.0]
    assert doors["D1"]["host_width_in"] == 6.0
    assert out["phase"] == {"id": 5, "name": "New Construction"}


def test_boundaries_can_be_skipped(run):
    out = json.loads(run({"level_names": ["Level 1"], "read_boundaries": False})["payload"])
    assert all(r["boundary"] is None for r in out["rooms"])


def test_inner_loop_outside_the_outer_loop_means_no_boundary(run, monkeypatch):
    doc = make_doc()
    doc.elements[2] = Room(10, "101", "LOBBY", 1, 400.0, [RECT, [(30.0, 0.0), (32.0, 0.0), (32.0, 2.0)]])
    doc.elements[2]._cat = "rooms"
    db = make_db()
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    out = runpy.run_path(str(SCRIPT), init_globals={"doc": doc, "inputs": {"level_names": ["Level 1"]}})["result"]
    assert json.loads(out["payload"])["rooms"][0]["boundary"] is None


def test_reads_ramps_with_slope_ends_and_levels(run):
    out = json.loads(run({"level_names": ["Level 1"]})["payload"])
    ramps = dict((r["id"], r) for r in out["ramps"])
    assert sorted(ramps) == [40, 42]  # the ramp on Level 2 is out of scope
    ramp = ramps[40]
    assert ramp["slope"] == pytest.approx(1.0 / 12.0, abs=1e-4)
    assert ramp["ends"] == [[8.0, 6.0], [20.0, 6.0]]
    assert ramp["level"] == "Level 1" and ramp["low_level"] == "Level 1"
    assert ramp["max_slope_inv"] == 12.0
    assert ramps[42]["slope"] is None and ramps[42]["ends"] is None  # geometry not readable
    assert ramps[42]["low_level"] == "Level 1"
    assert any("42" in n for n in out["notes"])


def test_ramp_on_another_level_is_read_with_that_level(run):
    out = json.loads(run({"level_ids": [2]})["payload"])
    assert [r["id"] for r in out["ramps"]] == [41]
    assert out["ramps"][0]["low_level"] == "Level 2"


@pytest.fixture()
def run_doc(monkeypatch):
    db = make_db()

    def go(doc, inputs):
        monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
        monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
        return runpy.run_path(str(SCRIPT), init_globals={"doc": doc, "inputs": inputs})["result"]
    return go


def doc_with_links(*instances):
    doc = make_doc()
    doc.elements = doc.elements + list(instances)
    return doc


def test_reads_ramps_of_a_loaded_link_in_host_coordinates(run_doc):
    link = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]))
    out = json.loads(run_doc(doc_with_links(link), {"level_names": ["Level 2"]})["payload"])
    ramps = dict((str(r["id"]), r) for r in out["ramps"])
    assert sorted(ramps) == ["41", "L1:50"]
    row = ramps["L1:50"]
    assert row["source"] == "link" and row["link"] == "L1" and row["link_id"] == 300
    assert ramps["41"]["source"] == "host" and "link_id" not in ramps["41"]
    assert row["slope"] == pytest.approx(1.0 / 12.0, abs=1e-4)
    assert row["ends"] == [[108.0, 6.0], [120.0, 6.0]]  # link points plus the instance offset
    assert row["level"] == "Level 2" and row["low_level"] == "Level 2" and row["high_level"] == "Level 2"
    assert row["max_slope_inv"] == 12.0
    assert any("L1 = link Linked Example" in n for n in out["notes"])
    assert "links_skipped" not in out


def test_link_ramp_levels_come_from_the_elevation_in_the_host(run_doc):
    link = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]), dz=0.0)  # the link sits on Level 1
    out = json.loads(run_doc(doc_with_links(link), {"level_names": ["Level 1"]})["payload"])
    row = [r for r in out["ramps"] if r["source"] == "link"][0]
    assert row["level"] == "Level 1" and row["low_level"] == "Level 1"
    assert row["ends"] == [[108.0, 6.0], [120.0, 6.0]]


def test_link_ramp_with_unreadable_geometry_has_no_slope(run_doc):
    link = LinkInstance(300, make_link_doc([Ramp(51, 1, 0.0, with_geometry=False)]))
    out = json.loads(run_doc(doc_with_links(link), {"level_names": ["Level 2"]})["payload"])
    row = [r for r in out["ramps"] if r["source"] == "link"][0]
    assert row["id"] == "L1:51" and row["slope"] is None and row["ends"] is None
    assert row["low_level"] == "Level 2"
    assert any("L1:51" in n for n in out["notes"])


def test_unloaded_links_are_listed_as_skipped(run_doc):
    loaded = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]))
    unloaded_a, unloaded_b = LinkInstance(301, None), LinkInstance(302, None)
    out = json.loads(run_doc(doc_with_links(unloaded_a, loaded, unloaded_b), {"level_names": ["Level 2"]})["payload"])
    assert out["links_skipped"] == {"count": 2, "ids": [301, 302]}
    assert [r["id"] for r in out["ramps"]] == [41, "L1:50"]  # the tag counts loaded links only
    assert any("not loaded" in n for n in out["notes"])


def test_link_ramps_can_be_turned_off(run_doc):
    link = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]))
    out = json.loads(run_doc(doc_with_links(link, LinkInstance(301, None)),
                             {"level_names": ["Level 2"], "read_link_ramps": False})["payload"])
    assert [r["id"] for r in out["ramps"]] == [41]
    assert "links_skipped" not in out


def test_link_ramps_and_link_rooms_share_one_tag(run_doc):
    link = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]))
    out = json.loads(run_doc(doc_with_links(link), {"level_names": ["Level 2"], "include_links": True})["payload"])
    assert [n for n in out["notes"] if n.startswith("L1 = ")] == ["L1 = link Linked Example"]
    assert "L1:50" in [r["id"] for r in out["ramps"]]


def test_summary_counts_link_ramps_and_skipped_links(run_doc, tmp_path):
    link = LinkInstance(300, make_link_doc([Ramp(50, 1, 0.0)]))
    target = tmp_path / "read.json"
    summary = run_doc(doc_with_links(link, LinkInstance(301, None)),
                      {"level_names": ["Level 2"], "out_path": str(target)})
    assert summary["ramps"] == 2 and summary["link_ramps"] == 1 and summary["links_skipped"] == 1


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


class CurtainDoor(Door):
    """A door in a curtain panel: Location is None, the instance transform holds the centre."""
    def __init__(self, i, level_id, mark, transform_origin=None, box=None):
        Door.__init__(self, i, level_id, 3.0, None, None, mark)
        self.Location = None
        self._origin, self._box = transform_origin, box

    def GetTransform(self):
        if self._origin is None:
            raise Exception("no transform")
        return NS(Origin=self._origin)

    def get_BoundingBox(self, view):
        return self._box


def test_curtain_panel_door_uses_the_transform_origin(run_doc):
    doc = make_doc()
    door = CurtainDoor(30, 1, "C1", transform_origin=pt(10.0, 3.0, 0.0))
    door._cat = "doors"
    doc.elements = doc.elements + [door]
    out = json.loads(run_doc(doc, {"level_names": ["Level 1"]})["payload"])
    doors = dict((d["mark"], d) for d in out["doors"])
    assert doors["C1"]["location"] == [10.0, 3.0]
    assert doors["C1"]["location_source"] == "transform_origin"
    assert doors["D1"]["location_source"] == "location_point"


def test_curtain_panel_door_falls_back_to_the_bounding_box_centre(run_doc):
    doc = make_doc()
    door = CurtainDoor(31, 1, "C2", box=NS(Min=pt(8.0, 2.0, 0.0), Max=pt(12.0, 4.0, 7.0)))
    door._cat = "doors"
    doc.elements = doc.elements + [door]
    out = json.loads(run_doc(doc, {"level_names": ["Level 1"]})["payload"])
    row = [d for d in out["doors"] if d["mark"] == "C2"][0]
    assert row["location"] == [10.0, 3.0] and row["location_source"] == "bounding_box"


def test_door_with_no_point_at_all_keeps_a_null_location(run_doc):
    doc = make_doc()
    door = CurtainDoor(32, 1, "C3")
    door._cat = "doors"
    doc.elements = doc.elements + [door]
    out = json.loads(run_doc(doc, {"level_names": ["Level 1"]})["payload"])
    row = [d for d in out["doors"] if d["mark"] == "C3"][0]
    assert row["location"] is None and row["location_source"] is None


def test_link_curtain_door_gets_a_level_from_its_transform_origin(run_doc):
    link_doc = make_link_doc([])
    door = CurtainDoor(33, 1, "LC1", transform_origin=pt(10.0, 3.0, 0.0))
    door._cat = "doors"
    link_doc.elements = link_doc.elements + [door]
    link = LinkInstance(300, link_doc, dx=100.0, dz=0.0)
    out = json.loads(run_doc(doc_with_links(link), {"level_names": ["Level 1"], "include_links": True})["payload"])
    row = [d for d in out["doors"] if d["mark"] == "LC1"][0]
    assert row["location"] == [110.0, 3.0] and row["location_source"] == "transform_origin"
    assert row["level"] == "Level 1"
