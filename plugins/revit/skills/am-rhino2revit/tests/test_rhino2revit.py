"""Offline tests for am-rhino2revit (no Revit or Rhino needed)."""
import filecmp
import importlib.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")


def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


plan_mod = load("rhino2revit_plan")
reader = load("rhino_read_for_revit")
apply_mod = load("apply_directshapes")
readds = load("read_directshapes")
tagger = load("rhino_tag_revit_ids")

SQUARE_MM = {"vertices": [0, 0, 0, 1000, 0, 0, 1000, 1000, 0, 0, 1000, 0], "faces": [0, 1, 2, 0, 2, 3]}


def rhino(unit="Millimeters", objects=None):
    objs = objects if objects is not None else [dict(SQUARE_MM, rhino_id="aaaa-1", name="Block A", layer="Massing",
                                                     source_revit_id=None)]
    return {"schema": "am-rhino2revit-read/1", "document": "Example.3dm", "unit": unit, "objects": objs}


def read(items=(), tol=0.00256):
    return {"document": "Project A", "count": len(items), "items": list(items), "short_curve_tolerance": tol}


def test_plan_scales_mm_to_feet_once():
    p, preview = plan_mod.plan(rhino(), read(), "Generic Models")
    o = p["objects"][0]
    assert p["factor_to_feet"] == pytest.approx(1 / 304.8)
    assert o["vertices"][3] == pytest.approx(1000 / 304.8)
    assert p["built_in_category"] == "OST_GenericModel"
    assert not p["blocked"] and preview["kind"] == "change-preview"
    assert len(preview["before"]) == len(preview["after"]) == 1


def test_plan_refuses_unknown_unit_and_category():
    with pytest.raises(ValueError):
        plan_mod.plan(rhino(unit="None"), read(), "Generic Models")
    with pytest.raises(ValueError):
        plan_mod.plan(rhino(), read(), "Walls")


def test_tiny_triangles_are_dropped():
    tiny = {"rhino_id": "t", "name": "", "layer": "L", "source_revit_id": None,
            "vertices": [0, 0, 0, 0.1, 0, 0, 0, 0.1, 0], "faces": [0, 1, 2]}
    p, preview = plan_mod.plan(rhino(objects=[tiny]), read(), "Mass")
    assert p["objects"] == [] and p["blocked"]
    assert any("No usable triangle" in w["text"] for w in preview["warnings"])


def test_clean_triangles_counts_bad_indices():
    faces, dropped = plan_mod.clean_triangles([0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2, 0, 1, 5])
    assert faces == [0, 1, 2] and dropped == 1


def test_already_sent_blocks_unless_copies_allowed():
    items = [{"id": 501, "data_id": "aaaa-1"}]
    p, preview = plan_mod.plan(rhino(), read(items), "Generic Models")
    assert p["blocked"] and p["expected_existing"] == 1
    p2, _ = plan_mod.plan(rhino(), read(items), "Generic Models", allow_copies=True)
    assert not p2["blocked"]


def test_object_from_revit_gets_a_warning_not_a_block():
    obj = dict(SQUARE_MM, rhino_id="b", name="", layer="From Revit::Walls", source_revit_id="12345")
    p, preview = plan_mod.plan(rhino(objects=[obj]), read(), "Generic Models")
    assert not p["blocked"]
    assert any("does not change" in w["text"] for w in preview["warnings"])


def test_caps_block():
    objs = [dict(SQUARE_MM, rhino_id=str(i), name="", layer="L", source_revit_id=None) for i in range(3)]
    old = plan_mod.MAX_OBJECTS
    plan_mod.MAX_OBJECTS = 2
    try:
        p, _ = plan_mod.plan(rhino(objects=objs), read(), "Generic Models")
    finally:
        plan_mod.MAX_OBJECTS = old
    assert p["blocked"]


def test_compare_and_verify():
    p, _ = plan_mod.plan(rhino(), read(), "Generic Models")
    run = {"rows": [{"rhino_id": "aaaa-1", "id": 900, "status": "created"}]}
    assert plan_mod.compare(p, run) == []
    assert plan_mod.compare(p, {"rows": []}) == ["aaaa-1: created 0 time(s), expected 1"]
    reread = read([{"id": 900, "data_id": "aaaa-1"}])
    id_map, problems = plan_mod.verify(p, reread, run)
    assert id_map == {"aaaa-1": 900} and problems == []
    _, problems = plan_mod.verify(p, read(), run)
    assert problems


def test_read_json_unwraps_run_envelope(tmp_path):
    path = tmp_path / "run.json"
    path.write_text(json.dumps({"status": "ok", "result": json.dumps({"rows": [1]})}), encoding="utf-8")
    assert plan_mod._read_json(str(path)) == {"rows": [1]}


def test_cli_plan_writes_files(tmp_path):
    (tmp_path / "rhino.json").write_text(json.dumps(rhino()), encoding="utf-8")
    (tmp_path / "read.json").write_text(json.dumps(read()), encoding="utf-8")
    out = subprocess.run([sys.executable, os.path.join(SCRIPTS, "rhino2revit_plan.py"), "plan",
                          "--rhino", str(tmp_path / "rhino.json"), "--read", str(tmp_path / "read.json"),
                          "--out-dir", str(tmp_path)], capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(out.stdout)["objects"] == 1
    assert (tmp_path / "plan.json").exists() and (tmp_path / "preview.json").exists()


def test_reader_helpers():
    assert reader.split_faces([(0, 1, 2, 2), (0, 1, 2, 3)]) == [0, 1, 2, 0, 1, 2, 0, 2, 3]
    assert reader.on_layer("Massing::Opt1", "Massing") and not reader.on_layer("Massing2", "Massing")
    with pytest.raises(ValueError):
        reader.check_inputs({"out_path": "rhino.json"})


def test_apply_helpers():
    pts = list(apply_mod.triangle_points([0, 0, 0, 1, 0, 0, 0, 1, 0], [0, 1, 2]))
    assert pts == [[(0, 0, 0), (1, 0, 0), (0, 1, 0)]]
    for bad in ({"schema": "x"}, {"schema": "am-rhino2revit-plan/1", "blocked": True, "objects": [1]},
                {"schema": "am-rhino2revit-plan/1", "objects": []}):
        with pytest.raises(ValueError):
            apply_mod.check_plan(bad)
    with pytest.raises(ValueError):
        apply_mod.load_plan("plan.json")


def test_read_directshapes_summary():
    items = [{"id": i} for i in range(60)]
    s = readds.summarize("Project A", items, 0.00256, "C:/w/read.json")
    assert s["count"] == 60 and s["items_in_result"] == 50
    assert readds.summarize("Project A", items, 0.00256, None)["items_in_result"] == 60
    assert "result" not in vars(readds) and "result" not in vars(apply_mod)


def test_tag_pairs():
    assert tagger.pairs({"b": 2, "a": "1"}) == [("a", "1"), ("b", "2")]
    with pytest.raises(ValueError):
        tagger.pairs({"a": "x"})


def test_rhino_scripts_print_only_result_lines():
    for name in ("rhino_read_for_revit", "rhino_tag_revit_ids"):
        with open(os.path.join(SCRIPTS, name + ".py"), encoding="utf-8") as f:
            lines = [l for l in f.read().splitlines() if "print(" in l and not l.strip().startswith("#")]
        assert lines and all("print(RESULT_PREFIX +" in l for l in lines)


def test_transfer_units_copy_matches_source():
    source = os.path.join(HERE, "..", "..", "am-revit2rhino", "scripts", "transfer_units.py")
    if not os.path.exists(source):
        pytest.skip("am-revit2rhino is not next to this skill")
    assert filecmp.cmp(source, os.path.join(SCRIPTS, "transfer_units.py"), shallow=False)
