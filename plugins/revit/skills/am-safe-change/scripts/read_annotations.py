# -*- coding: utf-8 -*-
"""READ step for the delete-annotations recipe. Read-only (run_query). Not run in Revit.

inputs: {"views": ["Plan A", "Plan B"],   # exact view names, or
         "view_template": "Template A",   # the name of a view template (both may be given)
         "out_path": "C:/work/annotations.read.json"}   # optional: write the full result here

result = {"document", "escaped": bool,
          "views": [{"id", "name", "on_sheet": bool}],
          "tags": [{"id", "view_id", "category", "class", "text", "host_ids": [...]}]}

It reads the independent tags that are owned by the chosen views. It filters by
OwnerViewId first and reads the text second. Text notes and detail items are not read.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # the IronPython result encoder is ASCII-only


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


def chosen_views(document, names, template_name):
    wanted = set(names or [])
    views = []
    for v in DB.FilteredElementCollector(document).OfClass(DB.View):
        if v.IsTemplate:
            continue
        template = document.GetElement(v.ViewTemplateId) if eid_int(v.ViewTemplateId) != -1 else None
        if v.Name in wanted or (template_name and template is not None and template.Name == template_name):
            views.append(v)
    return views


def host_ids(tag):
    try:
        return [eid_int(i) for i in tag.GetTaggedLocalElementIds()]
    except Exception:
        return []


def collect(document, names, template_name):
    views = chosen_views(document, names, template_name)
    on_sheet = set(eid_int(vp.ViewId) for vp in DB.FilteredElementCollector(document).OfClass(DB.Viewport))
    tags = []
    for v in views:
        ids = DB.FilteredElementCollector(document, v.Id).OfClass(DB.IndependentTag).ToElements()
        for t in ids:
            if eid_int(t.OwnerViewId) != eid_int(v.Id):
                continue
            tags.append({"id": eid_int(t.Id), "view_id": eid_int(v.Id),
                         "category": txt(t.Category.Name if t.Category else None),
                         "class": "IndependentTag", "text": txt(t.TagText), "host_ids": host_ids(t)})
    return {"document": txt(document.Title), "escaped": ESCAPE,
            "views": [{"id": eid_int(v.Id), "name": txt(v.Name), "on_sheet": eid_int(v.Id) in on_sheet}
                      for v in views],
            "tags": tags}


def run(document, args):
    full = collect(document, args.get("views"), args.get("view_template"))
    out_path = args.get("out_path")
    if out_path:
        with io.open(out_path, "w", encoding="utf-8") as f:
            f.write(json.dumps(full, indent=1, ensure_ascii=True) + "\n")
        return {"document": full["document"], "views": len(full["views"]), "tags": len(full["tags"]),
                "out_path": out_path, "written": True}
    return full


if "inputs" in globals():
    result = run(doc, inputs)  # noqa: F821
