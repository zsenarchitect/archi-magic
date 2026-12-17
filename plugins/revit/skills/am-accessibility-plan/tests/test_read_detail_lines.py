"""read_detail_lines.py (issue #430) against a small fake Revit API. Checks the Python logic only."""
import json
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import draw_plan as dp  # noqa: E402

SCRIPT = SCRIPTS / "read_detail_lines.py"


class Eid(object):
    def __init__(self, value):
        self.Value = value


class P(object):
    def __init__(self, x, y):
        self.X, self.Y = x, y


class Line(object):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def GetEndPoint(self, i):
        return self.a if i == 0 else self.b


class Arc(object):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def GetEndPoint(self, i):
        return self.a if i == 0 else self.b


class CurveElement(object):
    pass


class DetailCurve(CurveElement):
    def __init__(self, style, curve):
        self.LineStyle = NS(Name=style) if style else None
        self.GeometryCurve = curve


class ModelCurve(CurveElement):
    def __init__(self):
        self.LineStyle = NS(Name="Box")
        self.GeometryCurve = Line(P(0, 0), P(1, 1))


class View(object):
    IsTemplate = False

    def __init__(self, i, name="Level 1", view_type="FloorPlan"):
        self.Id, self.Name, self.ViewType = Eid(i), name, view_type


class ViewPlan(View):
    pass


class Collector(object):
    def __init__(self, doc, view_id=None):
        self.doc = doc
        self.items = []

    def OfClass(self, cls):
        self.items = [e for e in self.doc.items if isinstance(e, cls)]
        return self

    def __iter__(self):
        return iter(self.items)


def run(monkeypatch, elements, inputs):
    db = NS(ViewPlan=ViewPlan, View=View, CurveElement=CurveElement, DetailCurve=DetailCurve, Line=Line,
            ElementId=lambda n: Eid(n), FilteredElementCollector=lambda doc, vid=None: Collector(doc, vid))
    monkeypatch.setitem(sys.modules, "pyrevit", NS(api=NS(DB=db)))
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=db))
    doc = NS(Title="Project A", items=elements)
    doc.GetElement = lambda eid: next((e for e in elements if isinstance(e, View) and e.Id.Value == eid.Value), None)
    return runpy.run_path(str(SCRIPT), init_globals={"doc": doc, "inputs": inputs})["result"]


def boxes():
    out = []
    for x0, y0, x1, y1 in ((0, 0, 5, 4), (10, 0, 15, 4)):
        pts = [P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1)]
        out += [DetailCurve("Box", Line(pts[i], pts[(i + 1) % 4])) for i in range(4)]
    return out


def test_reads_only_straight_lines_of_the_style(monkeypatch):
    elements = [ViewPlan(1)] + boxes() + [DetailCurve("Other", Line(P(0, 0), P(1, 0))),
                                          DetailCurve(None, Line(P(0, 0), P(1, 0))),
                                          DetailCurve("Box", Arc(P(0, 0), P(1, 1))), ModelCurve()]
    out = run(monkeypatch, elements, {"view_id": 1, "style": "Box"})
    assert out["count"] == 8 and out["skipped"] == 1 and len(out["lines"]) == 8
    assert [[0.0, 0.0], [5.0, 0.0]] in out["lines"]


def test_lines_file_feeds_match(monkeypatch, tmp_path):
    target = tmp_path / "lines.json"
    out = run(monkeypatch, [ViewPlan(1)] + boxes(), {"view_name": "Level 1", "style": "Box",
                                                      "out_path": str(target)})
    assert out["lines"] == [] and out["count"] == 8
    lines = json.loads(target.read_text(encoding="utf-8"))
    boxes_found = dp.boxes_from_segments([tuple(map(tuple, ln)) for ln in lines])
    assert len(boxes_found) == 2


def test_stops_on_bad_inputs(monkeypatch):
    with pytest.raises(ValueError, match="style"):
        run(monkeypatch, [ViewPlan(1)], {"view_id": 1})
    with pytest.raises(ValueError, match="view_id or view_name"):
        run(monkeypatch, [ViewPlan(1)], {"style": "Box"})
    with pytest.raises(ValueError, match="does not exist"):
        run(monkeypatch, [ViewPlan(1)], {"view_id": 9, "style": "Box"})
    with pytest.raises(ValueError, match="2 plan views"):
        run(monkeypatch, [ViewPlan(1), ViewPlan(2)], {"view_name": "Level 1", "style": "Box"})
    with pytest.raises(ValueError, match="absolute"):
        run(monkeypatch, [ViewPlan(1)], {"view_id": 1, "style": "Box", "out_path": "lines.json"})
    # a ceiling plan with the same name is not a plan view for this read
    out = run(monkeypatch, [ViewPlan(1), ViewPlan(2, view_type="CeilingPlan")] + boxes(),
              {"view_name": "Level 1", "style": "Box"})
    assert out["view_id"] == 1
