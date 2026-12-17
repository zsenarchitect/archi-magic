"""export_bim_json.py: material colour helpers (issue #288). Revit is faked; no Revit needed."""
import importlib.util
import os
import sys
import types
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_bim_json.py"


def load_script():
    os.environ["AM_EXPORT_SKIP_RUN"] = "1"
    names = ["Autodesk", "Autodesk.Revit", "Autodesk.Revit.DB"]
    db = types.ModuleType("Autodesk.Revit.DB")
    for name in ("BuiltInParameter", "CategoryType", "FilteredElementCollector", "GeometryInstance", "Mesh",
                 "Options", "Solid", "SpecTypeId", "StorageType", "View3D", "ViewDetailLevel", "ViewType"):
        setattr(db, name, type(name, (), {}))
    saved = {n: sys.modules.get(n) for n in names}
    for n in names[:2]:
        sys.modules[n] = types.ModuleType(n)
    sys.modules["Autodesk.Revit.DB"] = db
    try:
        spec = importlib.util.spec_from_file_location("export_bim_json_under_test", str(SCRIPT))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for n, old in saved.items():
            if old is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = old
    return mod


M = load_script()


class Eid(object):
    def __init__(self, v):
        self.Value = v


class Color(object):
    def __init__(self, r, g, b, valid=True):
        self.Red, self.Green, self.Blue, self.IsValid = r, g, b, valid


class Material(object):
    def __init__(self, color):
        self.Color = color


class Doc(object):
    def __init__(self, materials):
        self.materials = materials
        self.calls = 0

    def GetElement(self, eid):
        self.calls += 1
        return self.materials.get(eid.Value)


class Category(object):
    def __init__(self, material=None):
        self.Material = material


def test_main_material_is_the_largest_area_lowest_id_on_tie():
    assert M.main_material_id({}) is None
    assert M.main_material_id({5: 1.0, 9: 3.0}) == 9
    assert M.main_material_id({9: 2.0, 5: 2.0}) == 5


def test_builder_ignores_invalid_material_ids_and_sums_area():
    b = M.MeshBuilder()
    b.add_material_area(None, 4)
    b.add_material_area(Eid(-1), 4)
    b.add_material_area(Eid(7), 1.5)
    b.add_material_area(Eid(7), 2.0)
    assert b.material_areas == {7: 3.5}


def test_color_list_is_rgb_integers_or_none():
    assert M.color_list(Color(10, 20, 30)) == [10, 20, 30]
    assert M.color_list(Color(10, 20, 30, valid=False)) is None
    assert M.color_list(None) is None


def test_element_color_comes_from_main_material_without_any_name():
    b = M.MeshBuilder()
    b.add_material_area(Eid(3), 1.0)
    b.add_material_area(Eid(4), 9.0)
    doc = Doc({3: Material(Color(1, 1, 1)), 4: Material(Color(200, 100, 50))})
    cache = {}
    assert M.material_color(doc, b, Category(), cache) == [200, 100, 50]
    M.material_color(doc, b, Category(), cache)
    assert doc.calls == 1, "the material is read once per id"


def test_falls_back_to_category_material_then_none():
    b = M.MeshBuilder()
    doc = Doc({})
    assert M.material_color(doc, b, Category(Material(Color(9, 8, 7))), {}) == [9, 8, 7]
    assert M.material_color(doc, b, Category(), {}) is None
    b.add_material_area(Eid(3), 1.0)  # material missing from the model
    assert M.material_color(Doc({}), b, Category(Material(Color(9, 8, 7))), {}) == [9, 8, 7]


def test_script_never_writes_a_material_name():
    text = SCRIPT.read_text(encoding="utf-8")
    assert "material.Name" not in text and "Material.Name" not in text
