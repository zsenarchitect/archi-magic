"""CPython (pythonnet) refuses System.Int64("123"). The room readers must pass an int (live check, issue #160)."""
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "read_room_finish_boundaries.py"


def strict_int64(value):
    if not isinstance(value, int):
        raise TypeError("an integer is required")
    return value


def test_native_element_accepts_a_numeric_text_id(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=NS(ElementId=lambda value: NS(Value=value))))
    monkeypatch.setitem(sys.modules, "System", NS(Int64=strict_int64))
    monkeypatch.setitem(sys.modules, "System.Collections.Generic", NS(List=list))
    module = runpy.run_path(str(SCRIPT))
    document = NS(GetElement=lambda item: item.Value)
    assert module["native_element"](document, "318026") == 318026
    assert module["native_element"](document, 318026) == 318026
