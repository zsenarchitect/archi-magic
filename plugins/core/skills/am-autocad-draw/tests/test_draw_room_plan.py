"""Tests for draw_room_plan.py. No AutoCAD needed: ezdxf only."""

import hashlib
import json
import os
import sys

import ezdxf
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import draw_room_plan


def write_spec(tmp_path, spec):
    path = tmp_path / "room.json"
    path.write_text(json.dumps(spec), encoding="utf-8")
    return str(path)


def room_spec(**over):
    spec = {
        "room": {"name": "Room A", "width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
        "doors": [{"wall": "south", "offset_mm": 900, "width_mm": 900, "swing": "left"}],
        "windows": [{"wall": "north", "offset_mm": 1200, "width_mm": 1500, "sill_mm": 900}],
    }
    spec.update(over)
    return spec


def draw(tmp_path, spec):
    out = str(tmp_path / "plan.dxf")
    rc = draw_room_plan.main(["--spec", write_spec(tmp_path, spec), "--out", out])
    assert rc == 0
    return out


def read(out):
    return ezdxf.readfile(out).modelspace()


def layer_counts(msp):
    counts = {}
    for entity in msp:
        counts[entity.dxf.layer] = counts.get(entity.dxf.layer, 0) + 1
    return counts


def test_draws_dimensioned_room(tmp_path):
    out = draw(tmp_path, room_spec())
    doc = ezdxf.readfile(out)
    assert doc.units == ezdxf.units.MM
    msp = doc.modelspace()
    counts = layer_counts(msp)
    assert counts["A-WALL"] == 12
    assert counts["A-DOOR"] == 2
    assert counts["A-GLAZ"] == 2
    assert counts["A-ANNO-DIMS"] == 4
    assert counts["A-ANNO-TEXT"] == 2
    measures = sorted(e.get_measurement() for e in msp.query("DIMENSION"))
    assert measures == [3600.0, 3600.0, 4500.0, 4500.0]
    texts = [e.dxf.text for e in msp.query("TEXT")]
    assert "Room A" in texts
    assert "13.12 m2" in texts


def test_door_gap_has_no_wall_line(tmp_path):
    out = draw(tmp_path, room_spec())
    msp = read(out)
    for line in msp.query('LINE[layer=="A-WALL"]'):
        start, end = line.dxf.start, line.dxf.end
        if abs(start.y) < 0.01 and abs(end.y) < 0.01:
            low, high = min(start.x, end.x), max(start.x, end.x)
            assert high <= 900 or low >= 1800, "wall line crosses the door opening"


def test_window_glass_lines_span_the_opening(tmp_path):
    out = draw(tmp_path, room_spec())
    msp = read(out)
    glass = list(msp.query('LINE[layer=="A-GLAZ"]'))
    assert len(glass) == 2
    for line in glass:
        start, end = line.dxf.start, line.dxf.end
        assert (round(start.x), round(end.x)) == (1200, 2700)
        assert 3400 < start.y < 3600


def test_room_without_openings(tmp_path):
    out = draw(tmp_path, {"room": {"width_mm": 3000, "length_mm": 3000, "wall_mm": 100}})
    msp = read(out)
    counts = layer_counts(msp)
    assert counts["A-WALL"] == 8
    assert counts.get("A-DOOR", 0) == 0
    assert counts.get("A-GLAZ", 0) == 0
    assert counts["A-ANNO-DIMS"] == 4


def test_door_on_east_wall_swing_right(tmp_path):
    spec = room_spec(doors=[{"wall": "east", "offset_mm": 500, "width_mm": 900, "swing": "right"}], windows=[])
    out = draw(tmp_path, spec)
    msp = read(out)
    arcs = list(msp.query('ARC[layer=="A-DOOR"]'))
    assert len(arcs) == 1
    assert arcs[0].dxf.radius == 900
    leaves = list(msp.query('LINE[layer=="A-DOOR"]'))
    assert len(leaves) == 1


def test_refuses_to_overwrite(tmp_path, capsys):
    spec_path = write_spec(tmp_path, room_spec())
    out = str(tmp_path / "plan.dxf")
    assert draw_room_plan.main(["--spec", spec_path, "--out", out]) == 0
    with open(out, "rb") as handle:
        before = hashlib.sha256(handle.read()).hexdigest()
    assert draw_room_plan.main(["--spec", spec_path, "--out", out]) == 3
    with open(out, "rb") as handle:
        after = hashlib.sha256(handle.read()).hexdigest()
    assert before == after
    assert "will not overwrite" in capsys.readouterr().err


def test_rejects_dwg_output(tmp_path):
    spec_path = write_spec(tmp_path, room_spec())
    out = str(tmp_path / "plan.dwg")
    assert draw_room_plan.main(["--spec", spec_path, "--out", out]) == 2
    assert not os.path.exists(out)


@pytest.mark.parametrize("bad", [
    {"room": {"width_mm": -100, "length_mm": 3600, "wall_mm": 200}},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 2000}},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
     "doors": [{"wall": "south", "offset_mm": 0, "width_mm": 5000, "swing": "left"}]},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
     "doors": [{"wall": "south", "offset_mm": 4000, "width_mm": 900, "swing": "left"}]},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
     "doors": [{"wall": "south", "offset_mm": 900, "width_mm": 900, "swing": "left"}],
     "windows": [{"wall": "south", "offset_mm": 1500, "width_mm": 900, "sill_mm": 900}]},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200}, "surprise": True},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
     "doors": [{"wall": "up", "offset_mm": 900, "width_mm": 900, "swing": "left"}]},
    {"room": {"width_mm": 4500, "length_mm": 3600, "wall_mm": 200},
     "doors": [{"wall": "south", "offset_mm": 900, "width_mm": 900, "swing": "sideways"}]},
])
def test_rejects_bad_specs(tmp_path, bad):
    spec_path = write_spec(tmp_path, bad)
    out = str(tmp_path / "plan.dxf")
    assert draw_room_plan.main(["--spec", spec_path, "--out", out]) == 2
    assert not os.path.exists(out)


def test_spec_file_unchanged(tmp_path):
    spec_path = write_spec(tmp_path, room_spec())
    with open(spec_path, "rb") as handle:
        before = hashlib.sha256(handle.read()).hexdigest()
    draw(tmp_path, room_spec())
    with open(spec_path, "rb") as handle:
        after = hashlib.sha256(handle.read()).hexdigest()
    assert before == after


def test_preview_reports_measured_area(tmp_path, capsys):
    spec_path = write_spec(tmp_path, room_spec())
    out = str(tmp_path / "plan.dxf")
    assert draw_room_plan.main(["--spec", spec_path, "--out", out]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["room"]["area_m2"] == 13.12
    assert preview["openings"] == {"doors": 1, "windows": 1}
    assert preview["counts"]["A-WALL"] == 12
    assert preview["bounds"]["min"] == [-600, -600]
    assert preview["bounds"]["max"] == [5100.0, 4200.0]
