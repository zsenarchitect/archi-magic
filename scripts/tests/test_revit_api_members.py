"""Revit API member names in skill scripts exist, checked without Revit (TODO-9993).

The regression case is the one that filed the item: `opts.SolidMode` on a
DWGExportOptions does not exist (`ExportOfSolids` does), and CI could not see
it because the script only runs inside Revit.
"""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))

import check_revit_api_members as checker  # noqa: E402

DATA = checker.load_data()


def problems(source):
    return checker.check_source(source, DATA, "fixture.py")


def test_every_skill_script_names_real_revit_members():
    found = checker.check_tree(data=DATA)
    assert found == [], "\n".join(found)


def test_the_solid_mode_regression_is_caught():
    bad = problems(
        "from pyrevit.api import DB\n"
        "opts = DB.DWGExportOptions()\n"
        "opts.SolidMode = DB.SolidGeometry.ACIS\n")
    assert len(bad) == 1 and "SolidMode" in bad[0], bad
    good = problems(
        "from pyrevit.api import DB\n"
        "opts = DB.DWGExportOptions()\n"
        "opts.ExportOfSolids = DB.SolidGeometry.ACIS\n"
        "opts.SharedCoords = False\n")
    assert good == [], good


def test_made_up_type_and_static_member_are_caught():
    bad = problems(
        "from pyrevit.api import DB\n"
        "x = DB.FilterStringNotEquals()\n"
        "y = DB.BuiltInCategory.OST_NotACategory\n"
        "z = DB.Wall.Createe(doc)\n")
    assert len(bad) == 3, bad


def test_real_static_and_subnamespace_names_pass():
    good = problems(
        "from pyrevit.api import DB\n"
        "a = DB.BuiltInCategory.OST_Walls\n"
        "b = isinstance(room, DB.Architecture.Room)\n"
        "c = DB.SpecTypeId.Reference.Material\n"
        "d = DB.Visual.AppearanceAssetEditScope(doc)\n"
        "e = d.Start(asset_id)\n")
    assert good == [], good


def test_reassignment_drops_the_tracked_type():
    # A reused name must not be checked against the type it no longer holds.
    good = problems(
        "from pyrevit.api import DB\n"
        "opts = DB.DWGExportOptions()\n"
        "opts = load_something_else()\n"
        "opts.SolidMode = 1\n")
    assert good == [], good


def test_attribute_error_guarded_fallback_is_not_flagged():
    # The old-Revit fallback shape: ParameterType was removed in Revit 2023,
    # and the script asks for it only inside an AttributeError guard.
    good = problems(
        "from pyrevit.api import DB\n"
        "try:\n"
        "    old = DB.ParameterType.Material\n"
        "except AttributeError:\n"
        "    old = None\n")
    assert good == [], good


def test_direct_db_imports_are_checked():
    bad = problems("from Autodesk.Revit.DB import NoSuchType\n")
    assert len(bad) == 1, bad
    good = problems(
        "from Autodesk.Revit.DB.ExtensibleStorage import Schema\n"
        "from Autodesk.Revit.DB import FilteredElementCollector\n"
        "collector = FilteredElementCollector(doc)\n"
        "collector.OfCategory(category)\n")
    assert good == [], good


def test_data_covers_the_types_the_scripts_use():
    # check_tree already fails on a used type with no member data; this pins
    # that the data file is the generated one, not an empty stub.
    assert DATA["meta"]["years"] == ["2024", "2026"]
    assert len(DATA["types"]) > 2000
    assert "ExportOfSolids" in DATA["members"]["DWGExportOptions"]
    assert "SolidMode" not in DATA["members"]["DWGExportOptions"]
