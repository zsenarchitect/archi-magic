# -*- coding: utf-8 -*-
import importlib.util
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
GAME_DIR = os.path.normpath(os.path.join(HERE, "..", "game"))
ENTRY_PATH = os.path.join(GAME_DIR, "setback.py")


@pytest.fixture
def entry():
    spec = importlib.util.spec_from_file_location("am_setback_entry", ENTRY_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def parts(entry):
    return entry.load_parts(GAME_DIR)
