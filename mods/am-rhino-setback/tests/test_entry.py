# -*- coding: utf-8 -*-
import os
import sys

import pytest

GAME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "game")


def test_load_parts_drops_stale_modules(entry):
    stale = object()
    sys.modules["am_setback_geom"] = stale
    entry.load_parts(GAME)
    assert sys.modules.get("am_setback_geom") is not stale


def test_load_parts_skips_missing_parts(entry, tmp_path):
    assert entry.load_parts(str(tmp_path)) == {}


def test_load_parts_registers_before_exec(entry, tmp_path):
    parts_dir = tmp_path / "parts"
    parts_dir.mkdir()
    (parts_dir / "geom.py").write_text("#! python3\nX = 1\n")
    (parts_dir / "species.py").write_text(
        "#! python3\nimport am_setback_geom as geom\nY = geom.X + 1\n")
    loaded = entry.load_parts(str(tmp_path))
    assert loaded["species"].Y == 2
    assert sys.modules["am_setback_geom"] is loaded["geom"]


def test_game_dir_needs_file(entry):
    with pytest.raises(RuntimeError):
        entry.game_dir({})
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "x.py")
    assert entry.game_dir({"__file__": p}) == os.path.dirname(p)


def test_constants(entry):
    assert entry.TITLE == "SETBACK"
    assert entry.RESULT_PREFIX == "AM_RESULT "
    assert entry.PART_ORDER[0] == "geom" and entry.PART_ORDER[-1] == "game"
    assert entry.INPUTS == {}
