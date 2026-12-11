#! python3
# -*- coding: utf-8 -*-
"""Setback: an original game that runs inside the Rhino 8 viewport.

Part of the archi-magic mod am-rhino-setback. This file holds the constants and the part
loader. The game code lives in game/parts/<name>.py. Rhino is imported only inside functions.
"""
import importlib.util
import os
import sys

TITLE = "SETBACK"
RESULT_PREFIX = "AM_RESULT "
STICKY_KEY = "am_rhino_setback.conduit"
PART_ORDER = ("geom", "species", "city", "view", "hud", "world", "monsters", "car", "foot", "game")
INPUTS = globals().get("INPUTS") or {}


def game_dir(ns):
    """Return the folder of ns["__file__"]."""
    path = ns.get("__file__") if ns else None
    if not path:
        raise RuntimeError("setback.py needs __file__ in its namespace. "
                           "Run the file from disk, or pass \"__file__\" in ns.")
    return os.path.dirname(os.path.abspath(path))


def load_parts(folder, names=PART_ORDER):
    """Load parts/<name>.py in order as module am_setback_<name>. Missing files are skipped."""
    for key in [k for k in sys.modules if k.startswith("am_setback_")]:
        sys.modules.pop(key, None)
    loaded = {}
    parts_dir = os.path.join(folder, "parts")
    for name in names:
        path = os.path.join(parts_dir, name + ".py")
        if not os.path.isfile(path):
            continue
        mod_name = "am_setback_" + name
        spec = importlib.util.spec_from_file_location(mod_name, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        try:
            spec.loader.exec_module(mod)
        except BaseException:
            sys.modules.pop(mod_name, None)
            raise
        loaded[name] = mod
    return loaded


if __name__ == "__main__":
    # Task 12 fills this block. Every print here must go through RESULT_PREFIX.
    pass
