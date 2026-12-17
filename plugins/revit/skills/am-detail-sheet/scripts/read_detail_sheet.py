# -*- coding: utf-8 -*-
"""READ step for am-detail-sheet. Read-only (run_query).

NOT VERIFIED on a live Revit yet. The shapes follow the field report
in docs/feedback/2026-10-28-detail-section-to-sheet.md and the
am-safe-change detail-views scripts. Check the first live run
against the plan table before you trust it.

inputs: {"neighbour_number": "A-470",          (required)
         "plan_view_id": <id>}                 (optional)
Returns the facts detail_sheet_plan.py needs for its spec:
Detail-family view types, template use counts over existing Detail
views, the neighbour sheet (title block type, series/group/order
parameters when present, one reference viewport), every sheet
number, and, with plan_view_id, whether the plan template hides
the Sections category and how many plans use that template.
Floor sketch edges are read by a separate query per mark area;
this script does not scan every floor in a large model.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"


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


def type_name(element):
    # ViewFamilyType.Name raises AttributeError in IronPython.
    # Element.Name.GetValue works for it; SYMBOL_NAME_PARAM is the
    # fallback that also works on types where GetValue raises.
    try:
        return DB.Element.Name.GetValue(element)
    except Exception:
        param = element.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
        return param.AsString() if param is not None else None


neighbour_number = (inputs or {}).get("neighbour_number")
if not neighbour_number:
    raise ValueError("inputs needs neighbour_number, for example A-470.")

detail_types = []
for vft in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType):
    if vft.ViewFamily == DB.ViewFamily.Detail:
        detail_types.append({"id": eid_int(vft.Id),
                             "name": txt(type_name(vft)),
                             "family": "Detail"})

template_usage = {}
for view in DB.FilteredElementCollector(doc).OfClass(DB.ViewSection):
    if view.IsTemplate:
        continue
    try:
        is_detail = view.ViewType == DB.ViewType.Detail
    except Exception:
        is_detail = False
    if not is_detail:
        continue
    template_id = eid_int(view.ViewTemplateId)
    if template_id <= 0:
        continue
    template = doc.GetElement(view.ViewTemplateId)
    name = txt(template.Name) if template is not None else str(template_id)
    template_usage[name] = template_usage.get(name, 0) + 1

sheets = list(DB.FilteredElementCollector(doc).OfClass(DB.ViewSheet))
sheet_numbers = [s.SheetNumber for s in sheets]
neighbour = None
for sheet in sheets:
    if sheet.SheetNumber.upper() == str(neighbour_number).strip().upper():
        neighbour = sheet
        break
if neighbour is None:
    raise ValueError("Sheet %s does not exist." % neighbour_number)

title_block_type_id = None
for inst in DB.FilteredElementCollector(doc).OfCategory(
        DB.BuiltInCategory.OST_TitleBlocks).WhereElementIsNotElementType():
    if eid_int(inst.OwnerViewId) == eid_int(neighbour.Id):
        title_block_type_id = eid_int(inst.GetTypeId())
        break

reference_viewport = None
for vp in DB.FilteredElementCollector(doc).OfClass(DB.Viewport):
    if eid_int(vp.SheetId) == eid_int(neighbour.Id):
        offset = vp.LabelOffset
        reference_viewport = {
            "viewport_type_id": eid_int(vp.GetTypeId()),
            "label_offset": [offset.X, offset.Y],
            "label_line_length": vp.LabelLineLength}
        break


def sheet_param(sheet, names):
    for name in names:
        param = sheet.LookupParameter(name)
        if param is not None:
            value = param.AsString()
            if value:
                return txt(value)
            try:
                return param.AsInteger()
            except Exception:
                pass
    return None


plan_marker = None
plan_view_id = (inputs or {}).get("plan_view_id")
if plan_view_id:
    import System
    plan = doc.GetElement(DB.ElementId(System.Int64(int(plan_view_id))))
    if plan is not None and eid_int(plan.ViewTemplateId) > 0:
        template = doc.GetElement(plan.ViewTemplateId)
        sections_id = DB.ElementId(DB.BuiltInCategory.OST_Sections)
        hidden = None
        try:
            hidden = bool(template.GetCategoryHidden(sections_id))
        except Exception:
            hidden = None
        plans_using = 0
        for view in DB.FilteredElementCollector(doc).OfClass(DB.View):
            if not view.IsTemplate and \
                    eid_int(view.ViewTemplateId) == eid_int(template.Id):
                plans_using += 1
        plan_marker = {"template": txt(template.Name),
                       "sections_hidden": hidden,
                       "plans_using_template": plans_using}

result = {
    "detail_types": detail_types,
    "template_usage": [{"template": k, "count": v}
                       for k, v in sorted(template_usage.items())],
    "neighbour_sheet": {
        "number": neighbour.SheetNumber,
        "name": txt(neighbour.Name),
        "title_block_type_id": title_block_type_id,
        "series": sheet_param(neighbour, ["Sheet Series", "Series"]),
        "group": sheet_param(neighbour, ["Sheet Group", "Group"]),
        "order": sheet_param(neighbour, ["Sheet Order", "Order"]),
        "viewport_type_id": (reference_viewport or {}).get("viewport_type_id"),
        "label_offset": (reference_viewport or {}).get("label_offset"),
        "label_line_length": (reference_viewport or {}).get("label_line_length"),
    },
    "existing_sheet_numbers": sheet_numbers,
    "plan_marker": plan_marker,
    "escaped": ESCAPE,
}
