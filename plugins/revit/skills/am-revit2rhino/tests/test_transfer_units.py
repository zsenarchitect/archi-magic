"""Offline tests for scripts/transfer_units.py (no Revit or Rhino needed)."""
import importlib.util
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "scripts", "transfer_units.py")
spec = importlib.util.spec_from_file_location("transfer_units", PATH)
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)


def test_feet_to_mm_is_304_8():
    assert u.feet_to("Millimeters") == pytest.approx(304.8)


def test_to_feet_and_back_is_identity():
    for name in u.METERS_PER_UNIT:
        assert u.feet_to(name) * u.to_feet(name) == pytest.approx(1.0)


@pytest.mark.parametrize("alias,name", [("mm", "Millimeters"), ("FT", "Feet"), ("UnitSystem.Meters", "Meters"),
                                        ("metres", "Meters"), (" Inches ", "Inches")])
def test_aliases(alias, name):
    assert u.unit_name(alias) == name


@pytest.mark.parametrize("bad", [None, "", "None", "CustomUnits", "furlongs", "UnitSystem.None"])
def test_unknown_unit_is_never_guessed(bad):
    with pytest.raises(u.UnknownUnitError):
        u.unit_name(bad)


def test_dwg_export_unit_names():
    assert u.dwg_export_unit("mm") == "Millimeter"
    assert u.dwg_export_unit("Feet") == "Foot"
    with pytest.raises(u.UnknownUnitError):
        u.dwg_export_unit("Kilometers")


def test_scale_points_scales_once():
    assert u.scale_points([1, 2, 3], 304.8) == pytest.approx([304.8, 609.6, 914.4])


def test_check_scale_ok_within_tolerance():
    assert u.check_scale(1000.0, 1010.0)["status"] == "ok"


@pytest.mark.parametrize("ratio,written,read", [(304.8, "Feet", "Millimeters"), (12.0, "Feet", "Inches"),
                                                 (1 / 304.8, "Millimeters", "Feet"), (1000.0, "Meters", "Millimeters")])
def test_check_scale_finds_unit_errors(ratio, written, read):
    r = u.check_scale(10.0, 10.0 * ratio)
    assert r["status"] == "unit_mismatch"
    assert r["unit_ratio"] == pytest.approx(ratio)
    assert (r["likely"]["written_as"], r["likely"]["read_as"]) == (written, read)


def test_check_scale_unknown_ratio_is_not_guessed():
    assert u.check_scale(10.0, 37.0)["status"] == "unknown_scale"


def test_check_scale_no_geometry():
    assert u.check_scale(0, 5)["status"] == "no_geometry"


def test_bbox_diagonal():
    assert u.bbox_diagonal([0, 0, 0], [3, 4, 12]) == pytest.approx(13.0)


def test_target_status(tmp_path):
    target = str(tmp_path / "model.3dm")
    assert u.target_status(target) == "new"
    open(target, "w").close()
    assert u.target_status(target) == "existing"
    open(u.lock_path(target), "w").close()
    assert u.target_status(target) == "locked"


def test_target_status_windows_path_with_fake_exists():
    seen = set(["C:/work/a.3dm.rhl"])
    assert u.target_status("C:/work/a.3dm", exists=lambda p: p in seen) == "locked"


@pytest.mark.parametrize("bad", ["model.3dm", "C:/work/model.dwg", "", None])
def test_target_status_refuses_bad_paths(bad):
    with pytest.raises(ValueError):
        u.target_status(bad)


def test_backup_path():
    assert u.backup_path("C:/work/a.3dm", "2026-12-02-1430") == "C:/work/a-backup-2026-12-02-1430.3dm"


def test_cli_factor_and_error():
    out = subprocess.run([sys.executable, PATH, "factor", "--from", "ft", "--to", "m"],
                         capture_output=True, text=True)
    assert out.returncode == 0
    assert json.loads(out.stdout)["factor"] == pytest.approx(0.3048)
    bad = subprocess.run([sys.executable, PATH, "factor", "--from", "ft", "--to", "None"],
                         capture_output=True, text=True)
    assert bad.returncode == 2
    assert json.loads(bad.stdout)["status"] == "error"


def test_copy_in_am_rhino2revit_matches():
    import filecmp
    copy = os.path.join(HERE, "..", "..", "am-rhino2revit", "scripts", "transfer_units.py")
    if not os.path.exists(copy):
        pytest.skip("am-rhino2revit is not next to this skill")
    assert filecmp.cmp(PATH, copy, shallow=False)
