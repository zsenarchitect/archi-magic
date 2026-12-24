# -*- coding: utf-8 -*-
"""READ step for the MEP system assignment recipe (issue #186). Read-only (run_query).

inputs: {"element_ids": [123, 456]}   rigid ducts and pipes. Omit it to read all of them.

The script stops above 500 runs, so it never returns a partial list.
result = {"document", "escaped", "system_types": [{"id", "domain", "name"}],
          "elements": [{"id", "category", "system_type", "system", "connected",
                        "in_group", "status"}]}
"system_type" and "system" are element ids, or null. "connected" is true when
one physical connector has a connection, null when Revit gives no connectors.
Runs under IronPython 2.7 and CPython 3 (no f-strings). It opens no transaction.
"""
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # IronPython result encoder is ASCII-only (see read_sheets.py)
MAX_RUNS = 500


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


try:
    import System

    def eid(n):
        return DB.ElementId(System.Int64(int(n)))
except ImportError:
    def eid(n):
        return DB.ElementId(int(n))


def type_name(element):
    try:
        return element.Name
    except AttributeError:  # IronPython hides Element.Name on some types
        return DB.Element.Name.GetValue(element)


def connected_state(element):
    found = None
    for connector in element.ConnectorManager.Connectors:
        if str(connector.ConnectorType) in ("Logical", "Reference"):
            continue
        if connector.IsConnected:
            return True
        found = False
    return found


def run_row(document, element):
    if isinstance(element, DB.Mechanical.Duct):
        category, built_in = "Ducts", DB.BuiltInCategory.OST_DuctCurves
        parameter = DB.BuiltInParameter.RBS_DUCT_SYSTEM_TYPE_PARAM
    elif isinstance(element, DB.Plumbing.Pipe):
        category, built_in = "Pipes", DB.BuiltInCategory.OST_PipeCurves
        parameter = DB.BuiltInParameter.RBS_PIPING_SYSTEM_TYPE_PARAM
    else:
        return None
    if element.Category is None or element.Category.Id.Value != int(built_in):
        return None  # for example a duct or pipe placeholder
    value = element.get_Parameter(parameter)
    type_id = value.AsElementId().Value if value is not None else -1
    system = element.MEPSystem
    status = "NotOwned"
    if document.IsWorkshared:
        status = str(DB.WorksharingUtils.GetCheckoutStatus(document, element.Id))
    return {"id": int(element.Id.Value), "category": category,
            "system_type": int(type_id) if type_id > 0 else None,
            "system": int(system.Id.Value) if system is not None else None,
            "connected": connected_state(element),
            "in_group": element.GroupId.Value > 0, "status": status}


def read(document, element_ids=None):
    if element_ids is not None:
        if not 1 <= len(element_ids) <= MAX_RUNS:
            raise ValueError("Supply 1 to %d element ids." % MAX_RUNS)
        runs = [run_row(document, document.GetElement(eid(n))) for n in element_ids]
        if None in runs:
            raise ValueError("Each id must be a rigid duct or pipe. Flex runs are out of scope.")
    else:
        runs = []
        for cls in (DB.Mechanical.Duct, DB.Plumbing.Pipe):
            for element in DB.FilteredElementCollector(document).OfClass(cls).WhereElementIsNotElementType():
                row = run_row(document, element)
                if row is None:
                    continue
                if len(runs) == MAX_RUNS:
                    raise ValueError("More than %d ducts and pipes. Supply element_ids." % MAX_RUNS)
                runs.append(row)
    types = []
    for domain, cls in (("Ducts", DB.Mechanical.MechanicalSystemType), ("Pipes", DB.Plumbing.PipingSystemType)):
        for element in DB.FilteredElementCollector(document).OfClass(cls):
            types.append({"id": int(element.Id.Value), "domain": domain, "name": txt(type_name(element))})
    return {"document": txt(document.Title), "escaped": ESCAPE, "system_types": types, "elements": runs}


if "inputs" in globals():
    result = read(doc, inputs.get("element_ids"))  # noqa: F821
