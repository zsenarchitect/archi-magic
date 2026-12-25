"""The area report asks for the phase and for the basis of the targets before it gives a number."""
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace as NS

import pytest

SCRIPT = str(Path(__file__).parents[1] / "scripts" / "area_report.py")


class Id:
    def __init__(self, value):
        self.Value = value


def room(identifier, phase=1, area=100.0, option=None, name="Office"):
    """option: None (main model), True (primary design option) or False (another option)."""
    params = {
        "name": NS(AsString=lambda: name),
        "phase": NS(AsValueString=lambda: "Phase %d" % phase),
        "phase_id": NS(AsElementId=lambda: Id(phase)),
        "department": NS(StorageType="String", AsString=lambda: name),
    }
    return NS(Id=Id(identifier), Area=area, Number=str(identifier), Level=NS(Name="L1"), Location=object(),
              DesignOption=None if option is None else NS(IsPrimary=option),
              get_Parameter=params.get, GetBoundarySegments=lambda options: [])


def load(monkeypatch, rooms=None, inputs=None):
    """Run the script with a stand-in for Revit. With rooms=None there is no document."""
    collector = NS(OfCategory=lambda category: NS(WhereElementIsNotElementType=lambda: list(rooms)))
    db = NS(FilteredElementCollector=lambda doc: collector, SpatialElementBoundaryOptions=object,
            BuiltInCategory=NS(OST_Rooms="rooms", OST_Areas="areas"),
            BuiltInParameter=NS(ROOM_NAME="name", ROOM_PHASE="phase", ROOM_PHASE_ID="phase_id",
                                ROOM_DEPARTMENT="department"),
            StorageType=NS(String="String"))
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    doc = None if rooms is None else NS(IsFamilyDocument=False, Title="Model")
    settings = dict({"include_area_plans": False}, **(inputs or {}))
    return runpy.run_path(SCRIPT, init_globals={"doc": doc, "inputs": settings})


@pytest.fixture
def pure(monkeypatch):
    namespace = load(monkeypatch)
    return NS(total_status=namespace["total_status"], verdict=namespace["verdict"])


def phase(identifier, placed):
    return {"id": identifier, "name": "Phase " + identifier, "placed": placed, "area_ft2": 100.0 * placed}


def test_one_phase_gives_a_total(pure):
    assert pure.total_status([phase("1", 3)], None) == "ok"


def test_two_phases_with_placed_rooms_ask(pure):
    assert pure.total_status([phase("1", 3), phase("2", 1)], None) == "ask_phase"


def test_a_chosen_phase_gives_a_total(pure):
    assert pure.total_status([phase("1", 3), phase("2", 1)], "1") == "ok"
    assert pure.total_status([phase("1", 3), phase("2", 1)], 2) == "ok"


def test_a_second_phase_with_no_placed_room_does_not_ask(pure):
    assert pure.total_status([phase("1", 3), phase("2", 0)], None) == "ok"


def test_a_phase_id_that_no_room_has_asks(pure):
    assert pure.total_status([phase("1", 3)], "9") == "ask_phase"


def test_no_verdict_without_the_basis_of_the_targets(pure):
    assert pure.verdict(100, 100, 5, None) == "NO VERDICT"


def test_no_verdict_when_the_basis_differs(pure):
    assert pure.verdict(100, 100, 5, "gross") == "NO VERDICT"
    assert pure.verdict(100, 100, 5, "other") == "NO VERDICT"


def test_same_basis_keeps_todays_result(pure):
    assert pure.verdict(100, 104, 5, "net_room") == "OK"
    assert pure.verdict(100, 110, 5, "net_room") == "OVER"
    assert pure.verdict(100, 90, 5, "net_room") == "UNDER"
    assert pure.verdict(100, None, 5, "net_room") == "MISSING"


PROGRAM = "key,target\nOffice,100\nLab,50"


def test_one_phase_and_no_options_keeps_the_totals(monkeypatch):
    result = load(monkeypatch, [room(1), room(2, area=50.0, name="Lab")])["result"]
    assert result["total_status"] == "ok"
    assert result["basis"] == "Net: placed rooms, measured inside their boundaries."
    assert result["total"]["area_ft2"] == 150.0
    assert result["phases"] == [{"id": "1", "name": "Phase 1", "placed": 2, "area_ft2": 150.0}]
    assert result["rooms_in_options"] == 0
    assert [row["key"] for row in result["by_group"]] == ["Lab", "Office"]


def test_ask_phase_gives_no_comparison(monkeypatch):
    result = load(monkeypatch, [room(1), room(2, phase=2)],
                  {"program_csv": PROGRAM, "program_basis": "net_room"})["result"]
    assert result["total_status"] == "ask_phase"
    for key in ("total", "by_level", "by_group", "by_level_group", "program"):
        assert result[key] is None, key
    assert len(result["rows"]) == 2 and len(result["phases"]) == 2
    assert any("phase_id" in note for note in result["notes"])


def test_the_chosen_phase_limits_the_report_and_the_comparison(monkeypatch):
    result = load(monkeypatch, [room(1), room(2, phase=2, area=900.0)],
                  {"phase_id": "1", "program_csv": PROGRAM, "program_basis": "net_room",
                   "program_units": "ft2"})["result"]
    assert result["total"]["area_ft2"] == 100.0
    assert [row[0] for row in result["rows"]] == [1]
    assert result["status_counts"] == {"placed": 1}
    assert [p["id"] for p in result["phases"]] == ["1", "2"]
    assert [(p["key"], p["actual"], p["status"]) for p in result["program"]] == [
        ("Office", 100.0, "OK"), ("Lab", 0.0, "MISSING")]


def test_no_delta_when_the_basis_of_the_targets_is_not_net_room(monkeypatch):
    result = load(monkeypatch, [room(1)], {"program_csv": PROGRAM, "program_units": "ft2"})["result"]
    assert [(p["status"], p["delta"], p["delta_pct"]) for p in result["program"]] == [
        ("NO VERDICT", None, None), ("NO VERDICT", None, None)]
    assert any("program_basis" in note for note in result["notes"])


def test_a_room_in_a_non_primary_option_is_left_out(monkeypatch):
    rooms = [room(1), room(2, option=True), room(3, option=False), room(4, phase=2, option=False)]
    result = load(monkeypatch, rooms)["result"]
    assert result["rooms_in_options"] == 2
    assert result["total_status"] == "ok"
    assert result["total"]["area_ft2"] == 200.0
    assert result["room_count"] == 2
