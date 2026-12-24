"""Offline tests for the DWG route helpers (no Revit or Rhino needed)."""
import importlib.util
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


d = load("export_view_dwg")
i = load("rhino_import_dwg")
u = load("transfer_units")


def test_loading_does_not_run_revit_part():
    assert "result" not in vars(d)


def test_dwg_unit_table_matches_transfer_units():
    assert d.DWG_EXPORT_UNITS == u.DWG_EXPORT_UNITS


def test_new_pcp_files_only_new_and_ours():
    before = ["old.pcp", "notes.txt"]
    after = ["old.pcp", "notes.txt", "view-export.dwg", "view-export.pcp", "other.pcp"]
    assert d.new_pcp_files(before, after, "view-export") == ["view-export.pcp"]


def test_new_pcp_files_ignores_existing_same_name():
    assert d.new_pcp_files(["View-Export.pcp"], ["View-Export.pcp"], "view-export") == []


@pytest.mark.parametrize("raw,safe", [("3D View: North", "3D View_ North"), ("", "view-export"),
                                      ("..", "__"), ("  ", "view-export"), ("a/b\\c", "a_b_c")])
def test_safe_name(raw, safe):
    assert d.safe_name(raw) == safe


def test_union_box():
    box = d.union_box([([0, 0, 0], [1, 1, 1]), ([-2, 0.5, 0], [0.5, 3, 4])])
    assert box == {"min": [-2, 0, 0], "max": [1, 3, 4]}
    assert d.union_box([]) is None


def test_check_inputs():
    assert d.check_inputs({"folder": "C:/work", "name": "x", "unit": "Millimeters"}) == ("C:/work", "x", "Millimeters", "Millimeter")
    with pytest.raises(ValueError):
        d.check_inputs({"folder": "work", "unit": "Millimeters"})
    with pytest.raises(ValueError):
        d.check_inputs({"folder": "C:/work", "unit": "mm"})


def test_import_check_inputs():
    assert i.check_inputs({"dwg_path": "C:/w/a.dwg", "unit": "Feet"}) == ("C:/w/a.dwg", "Feet", None)
    for bad in ({"dwg_path": "C:/w/a.dxf", "unit": "Feet"}, {"dwg_path": "C:/w/a.dwg"},
                {"dwg_path": "C:/w/a.dwg", "unit": "Feet", "target_path": "C:/w/a.txt"}):
        with pytest.raises(ValueError):
            i.check_inputs(bad)


def test_import_diagonal_feeds_check_scale():
    revit_ft = {"min": [0, 0, 0], "max": [100, 0, 0]}
    expected_mm = u.bbox_diagonal(revit_ft["min"], revit_ft["max"]) * u.feet_to("Millimeters")
    rhino_box = {"min": [0, 0, 0], "max": [30480.0, 0, 0]}
    assert u.check_scale(expected_mm, i.diagonal(rhino_box))["status"] == "ok"
    wrong = {"min": [0, 0, 0], "max": [100.0, 0, 0]}
    assert u.check_scale(expected_mm, i.diagonal(wrong))["status"] == "unit_mismatch"


def test_import_counts_new_objects_on_hidden_layers(monkeypatch):
    """"for o in doc.Objects" skips hidden objects, so the import must use GetObjectList."""
    import types

    class Settings(object):
        HiddenObjects = LockedObjects = False

    class Obj(object):
        def __init__(self, oid, hidden):
            self.Id, self.hidden = oid, hidden

    class Table(list):
        def __iter__(self):
            return (o for o in list.__iter__(self) if not o.hidden)

        def GetObjectList(self, settings):
            return [o for o in list.__iter__(self) if settings.HiddenObjects or not o.hidden]

    class Doc(object):
        Objects = Table([Obj(1, True)])

        def Import(self, path, options):
            assert options == "dwg options"  # without options, Rhino waits for input
            self.Objects.extend([Obj(2, False), Obj(3, True)])
            return True

    read_options = types.SimpleNamespace(ToDictionary=lambda: "dwg options")
    rhino = types.SimpleNamespace(DocObjects=types.SimpleNamespace(ObjectEnumeratorSettings=Settings),
                                  FileIO=types.SimpleNamespace(FileDwgReadOptions=lambda: read_options))
    monkeypatch.setitem(sys.modules, "Rhino", rhino)
    ok, new = i._import_into(Doc(), "a.dwg")
    assert ok and [o.Id for o in new] == [2, 3]
