# -*- coding: utf-8 -*-
"""READ-ONLY read-back of the graphics that apply_accessibility_graphics.py drew (run_query).

inputs: {"receipt_path": "C:/.../receipt.json"}   or   {"ids": [123, 456]}
Run it after the real run (Keep or Discard). It reads each element by id and returns, for each:
  id, exists, class (DetailCurve, FamilyInstance or TextNote), view_id, key (from Comments),
  style (line style name, "family : type" for a symbol, text type name for a note),
  xy (model points in feet), uv (the same points in the frame of the owner view), text.
draw_plan.py verify compares this with the plan.

result = {"status": "ok", "verification_json": "<ASCII JSON text>"}
Runs under IronPython 2.7 and CPython 3 (no f-strings). Verified live (Revit 2026, pyRevit 7.0.0) for detail lines.
A detail line has no Comments parameter, so its "key" is null. Not verified live: symbols and text notes.
"""
import io
import json

from pyrevit.api import DB

PREFIX = "am-access:"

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


def wanted_ids():
    if inputs.get("ids"):  # noqa: F821
        return [int(i) for i in inputs["ids"]]  # noqa: F821
    path = inputs.get("receipt_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs receipt_path or ids")
    with io.open(path, "r", encoding="utf-8-sig") as handle:
        receipt = json.loads(handle.read())
    return [int(i) for row in receipt.get("created") or [] for i in row.get("ids") or []]


def to_uv(view, p):
    o, r, u = view.Origin, view.RightDirection, view.UpDirection
    d = (p.X - o.X, p.Y - o.Y, p.Z - o.Z)
    return [round(d[0] * r.X + d[1] * r.Y + d[2] * r.Z, 4), round(d[0] * u.X + d[1] * u.Y + d[2] * u.Z, 4)]


def read_one(i):
    el = doc.GetElement(eid(i))  # noqa: F821
    if el is None:
        return {"id": i, "exists": False}
    row = {"id": i, "exists": True, "class": type(el).__name__, "view_id": None, "key": None,
           "style": None, "xy": [], "uv": [], "text": None}
    owner = el.OwnerViewId
    view = doc.GetElement(owner) if owner is not None else None  # noqa: F821
    if view is not None:
        row["view_id"] = id_int(view.Id)
    param = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    text = param.AsString() if param is not None else None
    if text and text.startswith(PREFIX):
        row["key"] = text[len(PREFIX):]
    points = []
    if isinstance(el, DB.DetailCurve):
        row["class"] = "DetailCurve"
        row["style"] = el.LineStyle.Name
        curve = el.GeometryCurve
        points = [curve.GetEndPoint(0), curve.GetEndPoint(1)]
    elif isinstance(el, DB.TextNote):
        row["class"] = "TextNote"
        row["style"] = DB.Element.Name.GetValue(doc.GetElement(el.GetTypeId()))  # noqa: F821
        row["text"] = el.Text.rstrip("\r")
        points = [el.Coord]
    elif isinstance(el, DB.FamilyInstance):
        row["class"] = "FamilyInstance"
        symbol = el.Symbol
        row["style"] = "%s : %s" % (symbol.FamilyName, DB.Element.Name.GetValue(symbol))
        points = [el.Location.Point]
    row["xy"] = [[round(p.X, 4), round(p.Y, 4)] for p in points]
    if view is not None:
        row["uv"] = [to_uv(view, p) for p in points]
    return row


def main():
    rows = [read_one(i) for i in wanted_ids()]
    payload = {"kind": "accessibility-draw-readback", "document": doc.Title, "rows": rows}  # noqa: F821
    return {"status": "ok", "verification_json": json.dumps(payload)}


result = main()
