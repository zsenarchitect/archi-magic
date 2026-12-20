# -*- coding: utf-8 -*-
"""EXECUTE step for am-detail-sheet (run_modify, dry run then real).

NOT VERIFIED on a live Revit yet. First live run: use a disposable
model copy, dry run first, and compare every row with the plan.

inputs: {"plan_path": "C:/.../plan.json", "template_name": "...",
         "apply_plan_marker_filter": false}
Replays one detail_sheet_plan.py plan in ONE transaction, through
the am-safe-change gate (preview, confirm, dry run, Keep/Discard):
1. create_detail_view per mark: ViewSection.CreateDetail with the
   planned box (BasisZ = look), then assert the look direction at
   once. A flipped view stops the run and rolls everything back.
2. Name and template per view. The template is the user's pick
   from the plan's top 3; pass its exact name.
3. New sheet from the neighbour title block type, next free
   number, series/group/order copied when the parameters exist.
4. Viewports: Create, copy the neighbour viewport type with
   ChangeTypeId, Regenerate (the box size changes with the title),
   then SetBoxCenter. Label settings copied from the neighbour.
5. Detail numbers through the temporary unique values first,
   because Revit refuses duplicate numbers on one sheet.
6. Optional plan-marker filter, only when the user agreed after
   the blast-radius warning: a filter on the Sections category,
   rule Sheet Number does not equal the new sheet, hidden, on the
   named template. Needs inputs plan_template_name.
The sheet is NOT opened here: opening is a UI step after Keep
(ui.request_view_change by sheet name, never sheet number).
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json
import sys

import System
from pyrevit.api import DB

ESCAPE = sys.platform == "cli"


def eid(value):
    return DB.ElementId(System.Int64(int(value)))


def eid_int(element_id):
    try:
        return int(element_id.Value)
    except AttributeError:
        return int(element_id.IntegerValue)


def txt(value):
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    if ESCAPE:
        return text.encode("unicode_escape").decode("ascii")
    return text


def xyz(values):
    return DB.XYZ(float(values[0]), float(values[1]), float(values[2]))


def detail_number_param(viewport):
    try:
        param = viewport.get_Parameter(
            DB.BuiltInParameter.VIEWPORT_DETAIL_NUMBER)
    except Exception:
        param = None
    if param is None:
        param = viewport.LookupParameter("Detail Number")
    return param


def set_detail_number(viewport, value):
    param = detail_number_param(viewport)
    if param is None:
        raise ValueError("The new viewport has no Detail Number parameter.")
    try:
        param.Set(str(value))
    except Exception:
        param.Set(int(value))


def create_detail_view(origin_box, type_id, look, name):
    """CreateDetail plus the look-direction assert. CreateDetail
    reads BasisZ as the look-into direction; the new view's
    ViewDirection points to the viewer, so it must equal -look.
    Revit silently flipped a detail in the field report; this
    assert is the guard."""
    transform = DB.Transform.Identity
    transform.Origin = xyz(origin_box["origin"])
    transform.BasisX = xyz(origin_box["basis_x"])
    transform.BasisY = xyz(origin_box["basis_y"])
    transform.BasisZ = xyz(origin_box["basis_z"])
    box = DB.BoundingBoxXYZ()
    box.Transform = transform
    box.Min = xyz(origin_box["min"])
    box.Max = xyz(origin_box["max"])
    view = DB.ViewSection.CreateDetail(doc, eid(type_id), box)
    direction = view.ViewDirection
    dot = -(direction.X * look[0] + direction.Y * look[1] +
            direction.Z * look[2])
    if dot < 1.0 - 1e-6:
        raise ValueError(
            "Detail %s looks the wrong way (ViewDirection %s, planned "
            "look %s). Nothing changed." % (
                txt(name),
                [round(direction.X, 6), round(direction.Y, 6),
                 round(direction.Z, 6)], look))
    return view


with io.open(inputs["plan_path"], "r", encoding="utf-8-sig") as fh:
    plan = json.loads(fh.read())
if plan.get("blocked"):
    raise ValueError("The plan is BLOCKED. Resolve its errors first.")
marks = plan.get("marks") or []
viewports = plan.get("viewports") or []
if not marks or len(marks) != len(viewports):
    raise ValueError("The plan marks and viewports do not line up.")
sheet_plan = plan["sheet"]
if not sheet_plan.get("title_block_type_id"):
    raise ValueError("The plan has no neighbour title block type.")
detail_type = plan.get("detail_type") or {}
if not detail_type.get("id"):
    raise ValueError("The plan has no Detail-family view type.")

# Stale-state guards, before anything changes.
for sheet in DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet):
    if sheet.SheetNumber.upper() == str(sheet_plan["number"]).upper():
        raise ValueError("Sheet number %s is now taken. Re-plan."
                         % sheet_plan["number"])
view_names = set()
for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
    try:
        view_names.add(view.Name)
    except Exception:
        pass
for mark in marks:
    if mark["name"] in view_names:
        raise ValueError("A view named %s already exists." % txt(mark["name"]))
    view_names.add(mark["name"])

template = None
template_name = inputs.get("template_name")
if template_name:
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
        if view.IsTemplate and view.Name == template_name:
            template = view
            break
    if template is None:
        raise ValueError("Template %s does not exist." % txt(template_name))

t = DB.Transaction(doc, "New detail sheet %s" % sheet_plan["number"])
t.Start()
rows = []
try:
    new_views = []
    for mark in marks:
        view = create_detail_view(mark["box"], detail_type["id"],
                                  mark["look"], mark["name"])
        view.Name = mark["name"]
        if template is not None:
            view.ViewTemplateId = template.Id
        new_views.append(view)

    sheet = DB.ViewSheet.Create(doc, eid(sheet_plan["title_block_type_id"]))
    sheet.SheetNumber = str(sheet_plan["number"])
    if sheet_plan.get("name"):
        sheet.Name = sheet_plan["name"]
    for key, names in (("series", ["Sheet Series", "Series"]),
                       ("group", ["Sheet Group", "Group"]),
                       ("order", ["Sheet Order", "Order"])):
        value = sheet_plan.get(key)
        if value is None:
            continue
        for name in names:
            param = sheet.LookupParameter(name)
            if param is not None and not param.IsReadOnly:
                try:
                    param.Set(str(value))
                except Exception:
                    try:
                        param.Set(int(value))
                    except Exception:
                        pass
                break

    placed = []
    for view, vp_plan in zip(new_views, viewports):
        cx, cy = vp_plan["center"][0], vp_plan["center"][1]
        vp = DB.Viewport.Create(doc, sheet.Id, view.Id, DB.XYZ(cx, cy, 0))
        if vp_plan.get("viewport_type_id"):
            vp.ChangeTypeId(eid(vp_plan["viewport_type_id"]))
            doc.Regenerate()
        if vp_plan.get("label_offset"):
            vp.LabelOffset = DB.XYZ(vp_plan["label_offset"][0],
                                    vp_plan["label_offset"][1], 0)
        if vp_plan.get("label_line_length") is not None:
            vp.LabelLineLength = float(vp_plan["label_line_length"])
        vp.SetBoxCenter(DB.XYZ(cx, cy, 0))
        placed.append(vp)

    # Temporary unique numbers first, then the final numbers.
    for vp, vp_plan in zip(placed, viewports):
        set_detail_number(vp, vp_plan["temp_number"])
    doc.Regenerate()
    for vp, vp_plan in zip(placed, viewports):
        set_detail_number(vp, vp_plan["detail_number"])
    doc.Regenerate()

    for view, vp, vp_plan in zip(new_views, placed, viewports):
        center = vp.BoxCenter
        rows.append({"view_name": txt(view.Name),
                     "detail_number": vp_plan["detail_number"],
                     "center": [center.X, center.Y],
                     "view_direction": [view.ViewDirection.X,
                                        view.ViewDirection.Y,
                                        view.ViewDirection.Z]})

    filter_applied = False
    if inputs.get("apply_plan_marker_filter"):
        proposal = plan.get("plan_marker_filter")
        if not proposal:
            raise ValueError("No plan-marker filter in the plan.")
        plan_template = None
        for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
            if view.IsTemplate and view.Name == proposal["template"]:
                plan_template = view
                break
        if plan_template is None:
            raise ValueError("Plan template %s does not exist."
                             % txt(proposal["template"]))
        # Sections category, not the markers' Views category: Views
        # offers only Workset and the rule is refused there.
        categories = System.Collections.Generic.List[DB.ElementId]()
        categories.Add(DB.ElementId(DB.BuiltInCategory.OST_Sections))
        sheet_param = DB.ParameterValueProvider(
            DB.ElementId(DB.BuiltInParameter.SHEET_NUMBER))
        # There is no FilterStringNotEquals evaluator: equals, inverted.
        rule = DB.FilterStringRule(
            sheet_param, DB.FilterStringEquals(),
            str(sheet_plan["number"]))
        filt = DB.ParameterFilterElement.Create(
            doc, "Hide section markers except %s" % sheet_plan["number"],
            categories, DB.ElementParameterFilter(rule, True))
        plan_template.AddFilter(filt.Id)
        plan_template.SetFilterVisibility(filt.Id, False)
        filter_applied = True

    t.Commit()
except Exception:
    if t.HasStarted() and not t.HasEnded():
        t.RollBack()
    raise

result = {"sheet_number": sheet_plan["number"],
          "sheet_name": txt(sheet.Name),
          "rows": rows, "plan_marker_filter_applied": filter_applied,
          "next_steps": ["Capture the sheet by its name, not its number.",
                         "Open the new sheet in Revit.",
                         "Tell the user nothing was synchronised "
                         "with central."],
          "partial": False, "escaped": ESCAPE}
