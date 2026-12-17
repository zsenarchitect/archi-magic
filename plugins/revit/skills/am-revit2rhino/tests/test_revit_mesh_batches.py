"""Offline tests for the mesh route helpers (no Revit or Rhino needed)."""
import importlib.util
import json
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


b = load("revit_mesh_batches")
m = load("rhino_build_meshes")


def element(eid, category="Walls", tris=1):
    verts = [0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1]
    idx = [0, 1, 2] * tris
    return {"id": eid, "category": category, "name": "Wall Type A", "family": "Basic Wall",
            "type": "Wall Type A", "level": "Level 1", "mesh": {"vertices": verts, "indices": idx}}


def export(*els):
    return {"schema": "am-model-viewer/1", "units": "ft", "source": {"title": "Project A", "view": "{3D}"},
            "elements": list(els)}


def test_plan_scales_feet_to_mm_once():
    batches, manifest = b.plan(export(element(101)), "mm")
    item = batches[0][0]
    assert manifest["factor"] == pytest.approx(304.8)
    assert item["vertices"][3] == pytest.approx(304.8)
    assert item["user_text"]["revit_element_id"] == "101"
    assert item["layer"] == "From Revit::Walls"


def test_plan_refuses_unknown_unit():
    with pytest.raises(ValueError):
        b.plan(export(element(1)), "CustomUnits")


@pytest.mark.parametrize("bad", [{"schema": "x"}, dict(export(), units="mm"), {"schema": "am-model-viewer/1", "units": "ft"}])
def test_check_export_refuses(bad):
    with pytest.raises(ValueError):
        b.check_export(bad)


def test_bad_mesh_is_reported_not_sent():
    bad = element(7)
    bad["mesh"]["indices"] = [0, 1, 9]
    batches, manifest = b.plan(export(element(6), bad), "Feet")
    assert manifest["ids"] == [6]
    assert manifest["problems"] == [{"id": 7, "problem": "index 9 is out of range"}]


def test_layer_names_are_safe():
    assert b.layer_name("Doors::Old [x]") == "Doors Old _x_"
    assert b.layer_name("") == "Uncategorized"
    assert b.layer_path("From Revit", None) == "From Revit::Uncategorized"


def test_make_batches_caps():
    items = [{"id": i, "triangles": 40} for i in range(10)]
    out = b.make_batches(items, max_triangles=100, max_elements=3)
    assert [len(x) for x in out] == [2, 2, 2, 2, 2]
    out = b.make_batches(items, max_triangles=1000, max_elements=3)
    assert [len(x) for x in out] == [3, 3, 3, 1]
    big = b.make_batches([{"id": 1, "triangles": 500}, {"id": 2, "triangles": 1}], max_triangles=100)
    assert [len(x) for x in big] == [1, 1]


def test_write_plan_and_reconcile(tmp_path):
    batches, manifest = b.plan(export(element(1), element(2), element(3)), "Meters", max_elements=2)
    manifest = b.write_plan(batches, manifest, str(tmp_path))
    assert len(manifest["files"]) == 2
    with open(manifest["files"][0], encoding="utf-8") as f:
        body = json.load(f)
    assert body["schema"] == "am-revit2rhino-batch/1" and body["unit"] == "Meters"
    lines = ["started batch 1", "added 1", "skipped 2", "done batch 1"]
    r = b.reconcile(manifest, lines)
    assert (r["added"], r["skipped"], r["failed"], r["missing"]) == (1, 1, 0, 1)
    assert r["missing_ids"] == [3]


def test_rhino_script_helpers():
    assert m.triangles([0, 1, 2, 3, 3, 4, 2, 1, 0]) == [(0, 1, 2), (2, 1, 0)]
    assert m.layer_chain("From Revit::Walls") == ["From Revit", "From Revit::Walls"]
    assert m.to_skip([{"id": 1}, {"id": 2}], {"2"}) == [2]
    assert m.plain_unit("UnitSystem.Millimeters") == "Millimeters"


def test_rhino_scripts_print_only_result_lines():
    for name in ("rhino_build_meshes", "rhino_import_dwg"):
        with open(os.path.join(SCRIPTS, name + ".py"), encoding="utf-8") as f:
            text = f.read()
        prints = [l for l in text.splitlines() if "print(" in l and not l.strip().startswith("#")]
        assert prints and all("print(RESULT_PREFIX +" in l for l in prints)
