import json
from pathlib import Path
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import cad_layer_map as lm


@pytest.fixture(scope="module")
def default_map():
    return lm.load_map()


@pytest.mark.parametrize("layer,role", [
    ("A-WALL", "wall"), ("a-wall-full", "wall"), ("A-DOOR", "door"), ("A-GLAZ", "window"),
    ("A-AREA-BNDY", "room"), ("A-ROOM", "room"), ("A-FLOR-STRS", "stair"), ("A-FLOR", "floor"),
    ("A-FLOR-LEVL", "annotation"), ("M-EQUIP", "equipment"), ("S-COLS", "column"),
    ("A-WALL-PATT", "annotation"), ("A-DOOR-IDEN", "annotation"), ("A-AREA-IDEN", "annotation"),
    ("XREF|A-WALL", "wall"), ("XREF$0$A-DOOR", "door"),
])
def test_default_map_roles(default_map, layer, role):
    assert lm.classify(layer, default_map)[0] == role


@pytest.mark.parametrize("layer", ["0", "Defpoints", "A-WALLS", "A-WALLET", "WALL", "A-DOORWAY"])
def test_unknown_or_lookalike_layers_stay_unmapped(default_map, layer):
    assert lm.classify(layer, default_map) == (None, None)


def test_default_map_is_valid_and_has_no_duplicates(default_map):
    patterns = [r["pattern"].upper() for r in default_map["rules"]]
    assert len(patterns) == len(set(patterns))
    assert {"wall", "door", "room"} <= {r["role"] for r in default_map["rules"]}


def test_custom_map_overrides(tmp_path):
    path = tmp_path / "map.json"
    path.write_text(json.dumps({"rules": [{"pattern": "WALL", "role": "wall"}]}))
    custom = lm.load_map(path)
    assert lm.classify("WALL-1", custom)[0] == "wall"
    assert lm.classify("A-WALL", custom)[0] is None


@pytest.mark.parametrize("bad", [
    {"rules": []}, {"rules": [{"pattern": "A", "role": "Wall"}]},
    {"rules": [{"pattern": "A", "role": "wall"}, {"pattern": "a", "role": "door"}]},
    {"rules": [{"pattern": "", "role": "wall"}]}, {"rules": "x"},
])
def test_bad_map_is_refused(tmp_path, bad):
    path = tmp_path / "map.json"
    path.write_text(json.dumps(bad))
    with pytest.raises(ValueError):
        lm.load_map(path)


def test_layers_from_three_shapes():
    assert lm.layers_from(["A-WALL"]) == ["A-WALL"]
    assert lm.layers_from({"layers": [{"name": "A-DOOR"}]}) == ["A-DOOR"]
    snap = {"segments": [{"layer": "A-WALL"}], "room_loops": [{"layer": "A-ROOM"}]}
    assert lm.layers_from(snap) == ["A-WALL", "A-ROOM"]
    with pytest.raises(ValueError):
        lm.layers_from({"x": 1})


def test_cli_makes_mapping_the_preview_accepts(tmp_path):
    import cad_layout_preview as preview
    layers = tmp_path / "layers.json"
    layers.write_text(json.dumps(["A-WALL", "A-WALL-PATT", "A-DOOR", "A-ROOM", "Defpoints"]))
    out = tmp_path / "mapping.json"
    run = subprocess.run([sys.executable, str(SCRIPTS / "cad_layer_map.py"), str(layers),
                          "--wall-type", "T1:200", "--door-type", "T2:900", "--mapping-out", str(out)],
                         capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    report = json.loads(run.stdout)
    assert report["roles"]["annotation"] == ["A-WALL-PATT"] and report["unmapped"] == ["Defpoints"]
    mapping = json.loads(out.read_text())
    assert mapping["walls"] == {"A-WALL": {"type_id": "T1", "width_mm": 200.0}}
    assert mapping["room_layers"] == ["A-ROOM"]
    preview.validate_mapping(mapping)


def test_cli_asks_for_types_and_never_overwrites(tmp_path):
    layers = tmp_path / "layers.json"
    layers.write_text(json.dumps(["A-WALL"]))
    out = tmp_path / "mapping.json"
    run = subprocess.run([sys.executable, str(SCRIPTS / "cad_layer_map.py"), str(layers), "--mapping-out", str(out)],
                         capture_output=True, text=True)
    assert run.returncode == 2 and not out.exists() and "--wall-type" in run.stderr
    out.write_text("keep")
    run = subprocess.run([sys.executable, str(SCRIPTS / "cad_layer_map.py"), str(layers),
                          "--wall-type", "T1:200", "--mapping-out", str(out)], capture_output=True, text=True)
    assert run.returncode == 2 and out.read_text() == "keep"
