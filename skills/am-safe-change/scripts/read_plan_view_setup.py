# -*- coding: utf-8 -*-
"""READ step for the duplicate-views recipe. Read-only (run_query). Not run in Revit.

inputs: {}   (no inputs)

result = {"document", "escaped",
          "levels":     [{"id", "name", "elevation"}],             # elevation in feet
          "plan_types": [{"id", "name", "view_family"}],           # plan view types
          "templates":  [{"id", "name", "view_type"}],             # plan view templates
          "views":      [{"id", "name", "kind", "view_type", "type_id", "level_id", "template_id"}]}

`views` lists every view that is not a sheet and not a template, so the name
check sees all names. `kind` is "plan" for floor, ceiling and structural plans
and "other" for the rest.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # IronPython result encoder is ASCII-only (see read_sheets.py)
PLAN_FAMILIES = ("FloorPlan", "CeilingPlan", "StructuralPlan")


def txt(s):
    if s is None or not ESCAPE:
        return s
    out = []
    for c in s:
        if c == "\\":
            out.append("\\\\")
        elif ord(c) < 128:
            out.append(c)
        else:
            out.append("\\u%04x" % ord(c))
    return "".join(out)


def eid_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def element_name(e):
    p = e.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
    if p is not None and p.AsString():
        return p.AsString()
    try:
        return e.Name
    except AttributeError:
        pass
    for getter in ("GetValue", "__get__"):
        try:
            return getattr(DB.Element.Name, getter)(e)
        except AttributeError:
            pass
    return None


def optional_id(element_id):
    value = eid_int(element_id)
    return value if value > 0 else None


def collect(document):
    levels = []
    for lv in DB.FilteredElementCollector(document).OfClass(DB.Level):
        levels.append({"id": eid_int(lv.Id), "name": txt(element_name(lv)), "elevation": float(lv.Elevation)})
    levels.sort(key=lambda x: (x["elevation"], x["id"]))
    plan_types = []
    for vft in DB.FilteredElementCollector(document).OfClass(DB.ViewFamilyType):
        family = str(vft.ViewFamily)
        if family in PLAN_FAMILIES:
            plan_types.append({"id": eid_int(vft.Id), "name": txt(element_name(vft)), "view_family": family})
    templates, views = [], []
    for v in DB.FilteredElementCollector(document).OfClass(DB.View):
        if isinstance(v, DB.ViewSheet):
            continue
        view_type = str(v.ViewType)
        if v.IsTemplate:
            if view_type in PLAN_FAMILIES:
                templates.append({"id": eid_int(v.Id), "name": txt(element_name(v)), "view_type": view_type})
            continue
        row = {"id": eid_int(v.Id), "name": txt(element_name(v)), "kind": "other", "view_type": view_type,
               "type_id": None, "level_id": None, "template_id": optional_id(v.ViewTemplateId)}
        if isinstance(v, DB.ViewPlan) and view_type in PLAN_FAMILIES:
            row["kind"] = "plan"
            row["type_id"] = optional_id(v.GetTypeId())
            if v.GenLevel is not None:
                row["level_id"] = eid_int(v.GenLevel.Id)
        views.append(row)
    return {"document": txt(document.Title), "escaped": ESCAPE, "levels": levels,
            "plan_types": plan_types, "templates": templates, "views": views}


if "inputs" in globals():
    result = collect(doc)  # noqa: F821
