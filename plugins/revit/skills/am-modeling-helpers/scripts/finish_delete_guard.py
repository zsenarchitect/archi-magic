# -*- coding: utf-8 -*-
"""Delete guard for ceilings and floors (issue #416).

This file holds the pure logic of a FailuresProcessing guard. It never
imports Revit at module level, so tests can run it with fake objects.
It runs under IronPython 2.7 and CPython 3 (no f-strings).

A large wall move can raise an Error such as "Can't make Extrusion." or
"Ceiling sketch is invalid.". The default resolution of that Error is
"Delete Element(s)". find_protected() tells you which ceilings or floors
that resolution would delete. The extension startup.py shows a dialog
when the list is not empty (see recipes/ceiling-floor-wall-tie.md).

Not verified in Revit. Check each API with lookup_revit_api first.
"""
from __future__ import print_function

PROTECTED_TOKENS = ("OST_Ceilings", "OST_Floors")


def _id_value(element_id):
    """Return the integer of an ElementId (Revit 2024 and later, or older)."""
    for name in ("Value", "IntegerValue"):
        value = getattr(element_id, name, None)
        if value is not None:
            return int(value)
    return int(element_id)


def _category_token(element):
    """Return a language-independent category token such as "OST_Ceilings"."""
    category = getattr(element, "Category", None)
    if category is None:
        return None
    token = getattr(category, "BuiltInCategory", None)
    if token is not None:
        return str(token)
    return None


def _revit_enums():
    """Return (error severity, delete resolution type) from the Revit API."""
    from Autodesk.Revit.DB import FailureResolutionType, FailureSeverity
    return FailureSeverity.Error, FailureResolutionType.DeleteElements


def _description(message):
    getter = getattr(message, "GetDescriptionText", None)
    return str(getter()) if getter else ""


def find_protected(doc, failures_accessor, protected_tokens=PROTECTED_TOKENS,
                   error_severity=None, delete_resolution=None):
    """List the protected elements that a Delete Element(s) resolution would delete.

    doc: the Revit document (only doc.GetElement(id) is used).
    failures_accessor: the object from args.GetFailuresAccessor().
    Returns a list of dicts: {"id": int, "category": str, "message": str}.
    The list is empty when nothing protected is at risk.
    error_severity and delete_resolution come from the Revit API unless you
    pass them (tests pass fake values).
    """
    if error_severity is None or delete_resolution is None:
        error_severity, delete_resolution = _revit_enums()
    found = []
    seen = set()
    for message in failures_accessor.GetFailureMessages():
        if message.GetSeverity() != error_severity:
            continue
        if not message.HasResolutionOfType(delete_resolution):
            continue
        for element_id in message.GetFailingElementIds():
            number = _id_value(element_id)
            if number in seen:
                continue
            element = doc.GetElement(element_id)
            if element is None:
                continue
            token = _category_token(element)
            if token in protected_tokens:
                seen.add(number)
                found.append({"id": number, "category": token,
                              "message": _description(message)})
    return found


def summarize(protected):
    """Return one plain-words line for the dialog. Counts only, no names."""
    if not protected:
        return ""
    ceilings = len([p for p in protected if p["category"] == "OST_Ceilings"])
    floors = len([p for p in protected if p["category"] == "OST_Floors"])
    return ("Revit wants to delete %d ceiling(s) and %d floor(s) to fix an error."
            % (ceilings, floors))
