# -*- coding: utf-8 -*-
import json
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.normpath(os.path.join(HERE, ".."))
GAME = os.path.join(MOD, "game")


def game_files():
    out = []
    for root, _dirs, files in os.walk(GAME):
        for name in files:
            if name.endswith(".py"):
                out.append(os.path.join(root, name))
    return sorted(out)


@pytest.mark.parametrize("path", game_files())
def test_every_game_file_is_ascii(path):
    with open(path, "rb") as f:
        data = f.read()
    assert [i for i, ch in enumerate(data) if ch > 127] == []


@pytest.mark.parametrize("path", game_files())
def test_every_game_file_starts_with_python3_line(path):
    with open(path, "r") as f:
        assert f.readline().strip() == "#! python3"


def test_game_files_were_found():
    assert os.path.join(GAME, "setback.py") in game_files()


def test_no_rhino_import_at_module_level(entry, parts):
    for mod in [entry] + list(parts.values()):
        assert "Rhino" not in mod.__dict__, mod.__name__
        assert "scriptcontext" not in mod.__dict__, mod.__name__


def test_mod_has_nothing_that_runs_on_its_own():
    for folder in ("hooks", "skills", "agents"):
        assert not os.path.exists(os.path.join(MOD, folder)), folder
    with open(os.path.join(MOD, ".claude-plugin", "plugin.json"), "r") as f:
        manifest = json.load(f)
    for key in ("hooks", "mcpServers", "agents", "skills", "version"):
        assert key not in manifest, key
