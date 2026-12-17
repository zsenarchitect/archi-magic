# -*- coding: utf-8 -*-
"""READ-ONLY read of the detail lines of one line style in one plan view (run_query). Issue #430.

Use it to find the clearance boxes that the user drew by hand: the end points of their lines go to
lines.json, and `draw_plan.py match` groups them into boxes. It changes nothing.

inputs: {"view_id": 123,                         (the plan view; or "view_name": "Level 1")
         "style": "<Wide Lines>",                (line style name, as the model names it)
         "out_path": "C:/work/lines.json"}       (optional, absolute: writes the lines file)

Straight detail lines of that style in that view only. An arc or a spline is counted in "skipped".
result = {"document", "view_id", "style", "count", "skipped", "lines": [[[x1, y1], [x2, y2]], ...],
          "out_path": path or None}
"lines" is in model feet, the format of lines.json. Pass at most about 2000 lines (a result over
about 20000 characters: use out_path). Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json
import re

PLAN_TYPES = ("FloorPlan", "EngineeringPlan")

from pyrevit.api import DB

try:
    import System

    def eid(n):
        return DB.ElementId(System.Int64(int(n)))
except ImportError:
    def eid(n):
        return DB.ElementId(int(n))


def id_int(element_id):
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


def find_view():
    if inputs.get("view_id") is not None:  # noqa: F821
        view = doc.GetElement(eid(inputs["view_id"]))  # noqa: F821
    else:
        name = inputs.get("view_name")  # noqa: F821
        if not name:
            raise ValueError("inputs needs view_id or view_name")
        matches = [v for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan)  # noqa: F821
                   if not v.IsTemplate and v.Name == name and str(v.ViewType) in PLAN_TYPES]
        if len(matches) != 1:
            raise ValueError("%d plan views are named %r. Use view_id." % (len(matches), name))
        view = matches[0]
    if view is None or not isinstance(view, DB.View) or view.IsTemplate:
        raise ValueError("The view does not exist, or it is a view template.")
    return view


def main():
    style = inputs.get("style")  # noqa: F821
    if not style:
        raise ValueError("inputs needs style (a line style name)")
    view = find_view()
    lines, skipped = [], 0
    for el in DB.FilteredElementCollector(doc, view.Id).OfClass(DB.CurveElement):  # noqa: F821
        if not isinstance(el, DB.DetailCurve) or el.LineStyle is None or el.LineStyle.Name != style:
            continue
        curve = el.GeometryCurve
        if not isinstance(curve, DB.Line):
            skipped += 1
            continue
        a, b = curve.GetEndPoint(0), curve.GetEndPoint(1)
        lines.append([[round(a.X, 4), round(a.Y, 4)], [round(b.X, 4), round(b.Y, 4)]])
    lines.sort()
    out_path = inputs.get("out_path")  # noqa: F821
    if out_path:
        if not (out_path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", out_path)):
            raise ValueError("out_path must be an absolute path.")
        text = json.dumps(lines)
        with io.open(out_path, "w", encoding="utf-8") as handle:
            handle.write(text if isinstance(text, type(u"")) else text.decode("ascii"))
    return {"document": doc.Title, "view_id": id_int(view.Id), "style": style,  # noqa: F821
            "count": len(lines), "skipped": skipped, "out_path": out_path or None,
            "lines": [] if out_path else lines}


result = main()
