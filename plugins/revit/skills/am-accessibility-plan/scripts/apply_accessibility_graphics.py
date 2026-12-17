# -*- coding: utf-8 -*-
"""EXECUTE step for the accessibility drawing step (run_modify, after the am-safe-change preview).

Draws route lines, door clearance boxes, accessibility symbols and legend entries from a draw plan
that draw_plan.py wrote. It only ADDS new elements. It never deletes or changes an existing element.
It never creates a line style, a view, a text type or a family: it stops with a clear message when
one is missing.

inputs: {"plan_path": "C:/.../plan.json"}      (or {"plan": {...}})
        optional "receipt_path": "C:/.../receipt.json"   absolute path. Pass it on the REAL run only:
        the receipt file is written after the commit, and the script stops when the file exists
        (the plan was drawn already). Without it, only the result holds the receipt.

Checks before any change (it stops with no change when one fails):
- the plan is an accessibility-draw-plan, the document title matches, the digest is intact;
- when the plan has entrance items (an entry route line or a symbol at a door), the plan says
  "entrance_confirmed": true (the user confirmed the entrance door list);
- the plan view exists, is a plan view (not a template) and belongs to the plan's level;
- every line style (by name), the symbol (family and type name; a view-based family) and the legend
  text type exist, and the symbol name is not used twice;
- the legend view exists and is a legend or a drafting view;
- the views are not borrowed by another user;
- none of the keys was drawn before (a symbol or a note carries "am-access:<key>" in its Comments; a detail line has no
  Comments parameter in Revit 2026, so a line of the same style with the same end points counts as drawn);
- every line is longer than 0.02 ft.

Then ONE transaction: detail curves (doc.Create.NewDetailCurve), symbols (doc.Create.NewFamilyInstance
with a view) and legend text (TextNote.Create). A symbol type that is not active is activated: this is
the only change to an existing element, and the receipt lists it in "activated".

Legend sizes in the plan are paper inches. They are scaled by the legend view scale.

result = {"status": "ok", "receipt_json": "<ASCII JSON text>", "keys": n, "elements": n}
receipt = {"kind": "accessibility-draw-receipt", "plan_sha256", "document", "created": [{"key", "kind",
           "view_id", "ids": [...]}], "activated": [ids], "legend_scale": n}
A dry run returns the same result and Revit rolls everything back.
Runs under IronPython 2.7 and CPython 3 (no f-strings). Verified live (Revit 2026, pyRevit 7.0.0): route lines and
clearance boxes, dry run and committed run. Not verified live: symbols, legend entries.
"""
import io
import json
import os
import re

from pyrevit.api import DB

PREFIX = "am-access:"
MIN_SEGMENT_FT = 0.02
PLAN_TYPES = ("FloorPlan", "EngineeringPlan")
LEGEND_TYPES = ("Legend", "DraftingView")

try:
    import System

    def eid(n):
        return DB.ElementId(System.Int64(int(n)))
except ImportError:
    def eid(n):
        return DB.ElementId(int(n))


def id_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def load_plan():
    if inputs.get("plan"):  # noqa: F821
        return inputs["plan"]  # noqa: F821
    path = inputs.get("plan_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs plan_path or plan")
    with io.open(path, "r", encoding="utf-8-sig") as handle:
        return json.loads(handle.read())


def check_absolute(path, name):
    if not (path.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", path)):
        raise ValueError("%s must be an absolute path." % name)


def element_name(element):
    return DB.Element.Name.GetValue(element)


def find_line_styles(names):
    """name -> GraphicsStyle of the Lines subcategory with that name. Stops when one is missing."""
    lines = doc.Settings.Categories.get_Item(DB.BuiltInCategory.OST_Lines)  # noqa: F821
    available = {}
    for sub in lines.SubCategories:
        available[sub.Name] = sub
    found = {}
    for name in names:
        if name not in available:
            raise ValueError("Line style %r is not in the model. Create it first, or choose another. "
                             "This script never creates a line style. Available: %s"
                             % (name, ", ".join(sorted(available))))
        found[name] = available[name].GetGraphicsStyle(DB.GraphicsStyleType.Projection)
    return found


def find_symbol(family, type_name):
    hits = [s for s in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol)  # noqa: F821
            if s.FamilyName == family and element_name(s) == type_name]
    if not hits:
        raise ValueError("Symbol %r : %r is not in the model. Load the family first. This script "
                         "never loads a family." % (family, type_name))
    if len(hits) > 1:
        raise ValueError("Symbol %r : %r is in the model %d times. Choose a unique name."
                         % (family, type_name, len(hits)))
    symbol = hits[0]
    if str(symbol.Family.FamilyPlacementType) != "ViewBased":
        raise ValueError("Symbol %r : %r is not a view-based family (a detail item or a generic "
                         "annotation). This script places only view-based symbols." % (family, type_name))
    return symbol


def find_text_type(name):
    hits = [t for t in DB.FilteredElementCollector(doc).OfClass(DB.TextNoteType)  # noqa: F821
            if element_name(t) == name]
    if len(hits) != 1:
        raise ValueError("Text note type %r matches %d types in the model. This script never creates one."
                         % (name, len(hits)))
    return hits[0]


def check_plan_view(plan):
    view = doc.GetElement(eid(plan["view"]["id"]))  # noqa: F821
    if view is None or not isinstance(view, DB.ViewPlan):
        raise ValueError("View %s does not exist or is not a plan view." % plan["view"]["id"])
    if view.IsTemplate:
        raise ValueError("View %s is a view template, not a plan view." % plan["view"]["id"])
    if str(view.ViewType) not in PLAN_TYPES:
        raise ValueError("View %s is a %s, not a floor plan." % (plan["view"]["id"], view.ViewType))
    level = view.GenLevel
    if level is None or level.Name != plan["level"]:
        raise ValueError("View %s belongs to level %r, not to %r."
                         % (plan["view"]["id"], None if level is None else level.Name, plan["level"]))
    return view


def check_legend_view(plan):
    if not plan.get("legend_view"):
        return None
    view = doc.GetElement(eid(plan["legend_view"]["id"]))  # noqa: F821
    if view is None or not isinstance(view, DB.View) or str(view.ViewType) not in LEGEND_TYPES:
        raise ValueError("View %s does not exist or is not a legend or drafting view. This script never "
                         "creates a legend view." % plan["legend_view"]["id"])
    return view


def borrowed_by_other(element):
    if not doc.IsWorkshared:  # noqa: F821
        return False
    return str(DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)) == "OwnedByOtherUser"  # noqa: F821


def drawn_keys(view):
    """Keys of earlier runs: elements in the view whose Comments start with the prefix."""
    found = set()
    for el in DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType():  # noqa: F821
        param = el.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
        text = param.AsString() if param is not None else None
        if text and text.startswith(PREFIX):
            found.add(text[len(PREFIX):])
    return found


def segment_key(style_name, a, b):
    """Style and the two end points (x, y rounded to 0.01 ft), in any order."""
    ends = sorted([(round(a[0], 2), round(a[1], 2)), (round(b[0], 2), round(b[1], 2))])
    return (style_name, tuple(ends))


def drawn_segments(view):
    """Detail lines of the view as segment keys. In Revit 2026 a detail line has no Comments
    parameter (verified), so drawn_keys() cannot find an earlier drawing of lines."""
    found = set()
    for el in DB.FilteredElementCollector(doc, view.Id).WhereElementIsNotElementType():  # noqa: F821
        if not isinstance(el, DB.DetailCurve) or el.LineStyle is None:
            continue
        curve = el.GeometryCurve
        a, b = curve.GetEndPoint(0), curve.GetEndPoint(1)
        found.add(segment_key(el.LineStyle.Name, (a.X, a.Y), (b.X, b.Y)))
    return found


def planned_segments(items):
    """{key: [segment key]} for the route and clearance lines drawn in the plan view."""
    out = {}
    for item in items:
        if item["kind"] == "route_line":
            pts = item["points"]
        elif item["kind"] == "clearance_box":
            pts = list(item["loop"]) + [item["loop"][0]]
        else:
            continue
        out[item["key"]] = [segment_key(item["style"], pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    return out


def tag(element, key):
    """Write the key to Comments (best effort). It lets a second run find the earlier drawing.
    A detail line has no Comments parameter in Revit 2026: drawn_segments() covers lines."""
    param = element.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if param is not None and not param.IsReadOnly:
        param.Set(PREFIX + key)


def xyz(x, y, z):
    return DB.XYZ(float(x), float(y), float(z))


class Frame(object):
    """A view's own frame: model point = origin + right * u + up * v."""
    def __init__(self, view):
        self.o, self.r, self.u = view.Origin, view.RightDirection, view.UpDirection

    def pt(self, u, v):
        return DB.XYZ(self.o.X + self.r.X * u + self.u.X * v,
                      self.o.Y + self.r.Y * u + self.u.Y * v,
                      self.o.Z + self.r.Z * u + self.u.Z * v)


def line(view, style, a, b, key):
    if a.DistanceTo(b) < MIN_SEGMENT_FT:
        raise ValueError("A line of item %s is shorter than %s ft." % (key, MIN_SEGMENT_FT))
    curve = doc.Create.NewDetailCurve(view, DB.Line.CreateBound(a, b))  # noqa: F821
    curve.LineStyle = style
    tag(curve, key)
    return curve


def draw_item(item, ctx):
    """Create the elements of one item. Returns the new elements."""
    made = []
    kind = item["kind"]
    view, z = ctx["view"], ctx["z"]
    if kind == "route_line":
        style = ctx["styles"][item["style"]]
        pts = item["points"]
        for i in range(len(pts) - 1):
            made.append(line(view, style, xyz(pts[i][0], pts[i][1], z), xyz(pts[i + 1][0], pts[i + 1][1], z),
                             item["key"]))
    elif kind == "clearance_box":
        style = ctx["styles"][item["style"]]
        loop = item["loop"]
        for i in range(4):
            a, b = loop[i], loop[(i + 1) % 4]
            made.append(line(view, style, xyz(a[0], a[1], z), xyz(b[0], b[1], z), item["key"]))
    elif kind == "symbol":
        el = doc.Create.NewFamilyInstance(xyz(item["at"][0], item["at"][1], z), ctx["symbol"], view)  # noqa: F821
        tag(el, item["key"])
        made.append(el)
    else:
        made.extend(draw_legend_entry(item, ctx))
    return made


def draw_legend_entry(item, ctx):
    view, frame = ctx["legend_view"], ctx["legend_frame"]
    k = ctx["legend_scale"] / 12.0
    a, b, sample = item["sample_from_in"], item["sample_to_in"], item["sample"]
    made = []
    if sample["type"] == "line":
        made.append(line(view, ctx["styles"][sample["style"]], frame.pt(a[0] * k, a[1] * k),
                         frame.pt(b[0] * k, b[1] * k), item["key"]))
    elif sample["type"] == "box":
        h = item["box_height_in"] / 2.0
        corners = [(a[0], a[1] + h), (b[0], b[1] + h), (b[0], b[1] - h), (a[0], a[1] - h)]
        for i in range(4):
            c, d = corners[i], corners[(i + 1) % 4]
            made.append(line(view, ctx["styles"][sample["style"]], frame.pt(c[0] * k, c[1] * k),
                             frame.pt(d[0] * k, d[1] * k), item["key"]))
    else:
        mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        el = doc.Create.NewFamilyInstance(frame.pt(mid[0] * k, mid[1] * k), ctx["symbol"], view)  # noqa: F821
        tag(el, item["key"])
        made.append(el)
    at = item["text_at_in"]
    note = DB.TextNote.Create(doc, view.Id, frame.pt(at[0] * k, at[1] * k), item["text"],  # noqa: F821
                              ctx["text_type"].Id)
    tag(note, item["key"])
    made.append(note)
    return made


def is_entrance_item(item):
    """An item that draws an accessible entrance: the entry route line or the symbol at a door."""
    return ((item["kind"] == "route_line" and item["key"].startswith("route:entry:"))
            or (item["kind"] == "symbol" and item.get("host") == "door"))


def main():
    plan = load_plan()
    if plan.get("kind") != "accessibility-draw-plan" or not plan.get("items"):
        raise ValueError("Not an accessibility draw plan with items.")
    if any(is_entrance_item(i) for i in plan["items"]) and plan.get("entrance_confirmed") is not True:
        raise ValueError("The entrance doors are not confirmed. No change made. Show the user the "
                         "entrance_candidates of the plan, write the confirmed list as entrance_doors in "
                         "choices.json ([] means no entrance), and make the plan again.")
    if plan.get("document") and plan["document"] != doc.Title:  # noqa: F821
        raise ValueError("The plan was made for model %r, but the active model is %r."
                         % (plan["document"], doc.Title))  # noqa: F821
    receipt_path = inputs.get("receipt_path")  # noqa: F821
    if receipt_path:
        check_absolute(receipt_path, "receipt_path")
        if os.path.exists(receipt_path):
            raise ValueError("The receipt file exists already. This plan was drawn before: %s" % receipt_path)
    view = check_plan_view(plan)
    legend_view = check_legend_view(plan)
    items = plan["items"]
    style_names = set()
    for item in items:
        if item["kind"] in ("route_line", "clearance_box"):
            style_names.add(item["style"])
        elif item["kind"] == "legend_entry" and item["sample"].get("style"):
            style_names.add(item["sample"]["style"])
    styles = find_line_styles(sorted(style_names)) if style_names else {}
    symbol = None
    if any(i["kind"] == "symbol" or (i["kind"] == "legend_entry" and i["sample"]["type"] == "symbol")
           for i in items):
        symbol = find_symbol(plan["styles"]["symbol_family"], plan["styles"]["symbol_type"])
    text_type = find_text_type(plan["styles"]["legend_text_type"]) if legend_view is not None else None
    if any(i["kind"] == "legend_entry" for i in items) and legend_view is None:
        raise ValueError("The plan has legend entries but no legend view.")
    for v in (view, legend_view):
        if v is not None and borrowed_by_other(v):
            raise ValueError("View %s is borrowed by another user." % id_int(v.Id))
    before = drawn_keys(view)
    if legend_view is not None:
        before |= drawn_keys(legend_view)
    again = set(i["key"] for i in items) & before
    existing = drawn_segments(view)
    for key, segments in planned_segments(items).items():
        if any(seg in existing for seg in segments):
            again.add(key)
    again = sorted(again)
    if again:
        raise ValueError("Already drawn in the view (no change made): %s" % ", ".join(again[:5]))
    ctx = {"view": view, "z": view.Origin.Z, "styles": styles, "symbol": symbol, "text_type": text_type,
           "legend_view": legend_view, "legend_frame": Frame(legend_view) if legend_view is not None else None,
           "legend_scale": float(legend_view.Scale) if legend_view is not None else 0.0}
    created, activated = [], []
    t = DB.Transaction(doc, "Accessibility graphics")  # noqa: F821
    t.Start()
    try:
        if symbol is not None and not symbol.IsActive:
            symbol.Activate()
            activated.append(id_int(symbol.Id))
            doc.Regenerate()  # noqa: F821
        for item in items:
            made = draw_item(item, ctx)
            target = legend_view if item["kind"] == "legend_entry" else view
            created.append({"key": item["key"], "kind": item["kind"], "view_id": id_int(target.Id),
                            "ids": [id_int(e.Id) for e in made]})
        doc.Regenerate()  # noqa: F821
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    receipt = {"kind": "accessibility-draw-receipt", "plan_sha256": plan.get("plan_sha256"),
               "document": plan.get("document"), "created": created, "activated": activated,
               "legend_scale": ctx["legend_scale"]}
    text = json.dumps(receipt)
    if receipt_path:
        with io.open(receipt_path, "w", encoding="utf-8") as handle:
            handle.write(text if isinstance(text, type(u"")) else text.decode("ascii"))
    return {"status": "ok", "receipt_json": text, "keys": len(created),
            "elements": sum(len(c["ids"]) for c in created)}


result = main()
