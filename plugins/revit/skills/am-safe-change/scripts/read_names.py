# -*- coding: utf-8 -*-
"""READ step for the bulk names recipe. Read-only (run_query / --mode=query).

Reads the names of sheets or views in a chosen scope, with element ids and
the worksharing owner status. It also lists the names of the other views,
because Revit needs a unique name for every view.

inputs (all optional):
  {"kind": "sheets" | "views",       default "sheets"
   "ids": [123, 456],                only these elements
   "sheet_id": 789,                  views only: the views placed on this sheet
   "view_types": ["Detail", "Section"]   views only: ViewType names
   "name_contains": "text"}          keep names that contain this text (any case)

result = {"document", "escaped", "kind", "count",
          "workshared": bool,
          "items": [{"id", "name", "number", "view_type", "owner", "status"}],
          "context_names": [{"id", "name"}]}
"number" is the sheet number (sheets) or null (views). "owner" is null unless
another user owns the element. "status" is the GetCheckoutStatus name, or
"NotWorkshared". "context_names" lists every view of the model outside the
scope (views only). It is empty for sheets, because Revit allows two sheets
with the same name.
The script changes nothing. Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # IronPython result encoder is ASCII-only (see read_sheets.py)
MAX_ITEMS = 5000  # the query budget in am-revit-api-docs

try:
    inputs
except NameError:
    inputs = {}
inputs = inputs or {}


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


def int_set(values):
    if values is None:
        return None
    return set(int(v) for v in values)


def owner_of(document, element):
    """(status, owner). owner is read only for OwnedByOtherUser."""
    if not document.IsWorkshared:
        return "NotWorkshared", None
    status = str(DB.WorksharingUtils.GetCheckoutStatus(document, element.Id))
    owner = None
    if status == "OwnedByOtherUser":
        try:
            owner = DB.WorksharingUtils.GetWorksharingTooltipInfo(document, element.Id).Owner
        except Exception:
            owner = "unknown"
    return status, owner


def placed_view_ids(document, sheet_id):
    sheet = document.GetElement(DB.ElementId(sheet_id))
    if not isinstance(sheet, DB.ViewSheet):
        raise ValueError("sheet_id %s is not a sheet." % sheet_id)
    ids = set()
    for vid in sheet.GetAllViewports():
        viewport = document.GetElement(vid)
        ids.add(eid_int(viewport.ViewId))
    return ids


def read_names(document, request):
    kind = request.get("kind") or "sheets"
    if kind not in ("sheets", "views"):
        raise ValueError("kind must be sheets or views.")
    only = int_set(request.get("ids"))
    types = request.get("view_types")
    needle = (request.get("name_contains") or "").lower()
    sheet_scope = None
    if kind == "views" and request.get("sheet_id") is not None:
        sheet_scope = placed_view_ids(document, int(request["sheet_id"]))
    items, context = [], []
    if kind == "sheets":
        source = DB.FilteredElementCollector(document).OfClass(DB.ViewSheet)
    else:
        source = DB.FilteredElementCollector(document).OfClass(DB.View)
    for element in source:
        if kind == "views" and (element.IsTemplate or isinstance(element, DB.ViewSheet)
                                or str(element.ViewType) in ("ProjectBrowser", "SystemBrowser", "Internal")):
            continue
        eid = eid_int(element.Id)
        name = element.Name
        in_scope = ((only is None or eid in only)
                    and (not needle or needle in name.lower())
                    and (sheet_scope is None or eid in sheet_scope)
                    and (kind == "sheets" or not types or str(element.ViewType) in types))
        if not in_scope:
            if kind == "views":
                context.append({"id": eid, "name": txt(name)})
            continue
        if len(items) >= MAX_ITEMS:
            raise ValueError("The scope has more than %d elements. Choose a smaller scope." % MAX_ITEMS)
        status, owner = owner_of(document, element)
        items.append({"id": eid, "name": txt(name),
                      "number": txt(element.SheetNumber) if kind == "sheets" else None,
                      "view_type": str(element.ViewType) if kind == "views" else "Sheet",
                      "owner": txt(owner), "status": status})
    items.sort(key=lambda row: (row["number"] or "", row["id"]))
    return {"document": txt(document.Title), "escaped": ESCAPE, "kind": kind, "count": len(items),
            "workshared": bool(document.IsWorkshared), "items": items, "context_names": context}


if "doc" in globals():
    result = read_names(doc, inputs)  # noqa: F821
