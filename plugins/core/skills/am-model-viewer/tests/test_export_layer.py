"""Element "layer" and top-level "paths" in both exporters (issue #324).

Rhino: private exports carry the full layer path, public exports the leaf
name only, and paths pass through (public paths keep the route, drop the
words). Revit: rooms, areas and departments name the layer. No Rhino or
Revit runtime is needed; both hosts are faked.
"""
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

from test_export_rhino_json import FakeDoc, FakeLayer, FakeRhinoObject, exporter, unit_box_mesh

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_bim_json.py"


def load_revit_script():
    os.environ["AM_EXPORT_SKIP_RUN"] = "1"
    names = ["Autodesk", "Autodesk.Revit", "Autodesk.Revit.DB"]
    db = types.ModuleType("Autodesk.Revit.DB")
    for name in ("BuiltInParameter", "CategoryType", "FilteredElementCollector", "GeometryInstance",
                 "Mesh", "Options", "Solid", "SpecTypeId", "StorageType", "View3D",
                 "ViewDetailLevel", "ViewType"):
        setattr(db, name, type(name, (), {}))
    db.BuiltInParameter.ROOM_DEPARTMENT = "ROOM_DEPARTMENT"
    saved = {n: sys.modules.get(n) for n in names}
    for n in names[:2]:
        sys.modules[n] = types.ModuleType(n)
    sys.modules["Autodesk.Revit.DB"] = db
    try:
        spec = importlib.util.spec_from_file_location("export_bim_json_layer_test", str(SCRIPT))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    finally:
        for n, old in saved.items():
            if old is None:
                sys.modules.pop(n, None)
            else:
                sys.modules[n] = old
    return mod


R = load_revit_script()
PATHS = [{"id": "p1", "kind": "car-path", "name": "Entry", "layer": "Site::Roads",
          "points": [[0, 0, 0], [40, 0, 0]]}]


def rhino_doc():
    layers = [FakeLayer(0, "Option A::Walls"), FakeLayer(1, "Site::Roads")]
    objects = [
        FakeRhinoObject(unit_box_mesh(2.0), layer_index=0, name="Wall A"),
        FakeRhinoObject(unit_box_mesh(1.0), layer_index=1, name="Road A"),
    ]
    return FakeDoc(layers, objects)


def test_rhino_private_layer_is_the_full_path_and_paths_pass_through():
    data, summary, _ = exporter.build_rhino_export(
        rhino_doc(), privacy="private", paths=PATHS, simulation={"seed": 7})
    assert [el["layer"] for el in data["elements"]] == ["Option A::Walls", "Site::Roads"]
    assert data["paths"] == PATHS
    assert data["simulation"] == {"seed": 7}
    assert summary["layered"] == 2 and summary["paths"] == 1


def test_rhino_public_layer_is_the_leaf_and_public_paths_drop_the_words(tmp_path):
    out = tmp_path / "public.json"
    summary = exporter.export_rhino_doc(
        rhino_doc(), out_path=str(out), privacy="public", title="Model", paths=PATHS)
    data = json.loads(out.read_text(encoding="utf-8"))
    assert [el["layer"] for el in data["elements"]] == ["Walls", "Roads"]
    assert data["paths"] == [{"id": "p1", "kind": "car-path",
                              "points": [[0, 0, 0], [40, 0, 0]], "layer": "Roads"}]
    assert summary["layered"] == 2 and summary["paths"] == 1
    assert "Option A" not in out.read_text(encoding="utf-8")


def test_rhino_no_paths_no_paths_key():
    data, summary, _ = exporter.build_rhino_export(rhino_doc(), privacy="private")
    assert "paths" not in data and "simulation" not in data
    assert summary["paths"] == 0


def test_public_verify_refuses_a_full_layer_path():
    data = {"elements": [{"id": "a", "category": "Walls", "layer": "Option A::Walls",
                          "name": "", "family": "", "type": "", "params": {}}],
            "paths": [{"kind": "car-path", "layer": "Site::Roads", "points": [[0, 0, 0]]}]}
    try:
        exporter.verify_public_export(data)
    except exporter.PublicExportViolationError as err:
        text = str(err)
        assert "elements[0].layer" in text and "paths[0].layer" in text
    else:
        raise AssertionError("a full layer path in a public export must be refused")


def test_revit_layer_from_room_area_and_department():
    name = R.element_layer_name
    assert name("Furniture", {}, room_name="Room 101", department="Care") == "Rooms::Care::Room 101"
    assert name("Furniture", {}, room_name="Room 101") == "Rooms::Room 101"
    assert name("Furniture", {}, space_name="Space 9", department="Care") == "Spaces::Care::Space 9"
    assert name("Rooms", {"Department": "Care"}) == "Rooms::Care"
    assert name("Areas", {"Department": "Care"}) == "Areas::Care"
    assert name("Rooms", {}) == "Rooms"
    assert name("Walls", {"Department": "Care"}) == "Departments::Care"
    assert name("Walls", {}) == "", "no room, area or department: no layer"
    assert name("Walls", {"Department": {"v": 3, "u": "ft"}}) == "", "a numeric param is not a department"


class FakeParam(object):
    def __init__(self, value):
        self.HasValue = value is not None
        self._value = value

    def AsString(self):
        return self._value


class FakeRoom(object):
    def __init__(self, name, department=None):
        self.Name = name
        self._department = department

    def get_Parameter(self, built_in):
        assert built_in == "ROOM_DEPARTMENT"
        return FakeParam(self._department)


class FakeElement(object):
    def __init__(self, room=None, space=None, raises=False):
        self._room, self._space, self._raises = room, space, raises

    @property
    def Room(self):
        if self._raises:
            raise RuntimeError("no room")
        return self._room

    @property
    def Space(self):
        return self._space


def test_revit_room_info_reads_room_space_and_guards_errors():
    assert R.room_info(FakeElement(room=FakeRoom("Room 101", "Care"))) == ("Room 101", "Care", "")
    assert R.room_info(FakeElement(space=FakeRoom("Space 9"))) == ("", "", "Space 9")
    assert R.room_info(FakeElement(raises=True, space=FakeRoom("Space 9"))) == ("", "", "Space 9")
    assert R.room_info(FakeElement()) == ("", "", "")
    assert R.room_info(object()) == ("", "", "")
