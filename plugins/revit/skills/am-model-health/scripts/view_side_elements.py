# -*- coding: utf-8 -*-
"""The one allow-list for the internal elements that Revit adds with a new view.

Revit 2026 adds internal elements with each new view: a camera, a section
box, sun settings, a viewport on no sheet, a work plane grid, a sketch
plane and an extent element (live checks, issues #143, #149, #164). A scope
check that allows only the approved elements must allow these too, with a
bound. Every script that creates a view uses this module. Do not copy the
list into a script.

The bound stays tight: a model element, an element owned by another view,
or a count over the limit still fails.

Pure computation. Runs under CPython 3 and IronPython 2.7: no f-strings, no
type annotations. No Revit imports. The am-issue-board skill holds a
byte-identical copy (scripts/lib/shared-files.ps1); edit this file only.
"""
from __future__ import print_function

# About nine side elements per new view were seen live (Revit 2026.5). The
# limit keeps a margin and still stops a run that adds model elements.
ADDED_PER_VIEW = 12
# Internal elements that a batch may change, in total (issue #143: one).
MODIFIED_PER_BATCH = 2

ELEMENT = "Autodesk.Revit.DB.Element"
SKETCH_PLANE = "Autodesk.Revit.DB.SketchPlane"
SUN_SETTINGS = "Autodesk.Revit.DB.SunAndShadowSettings"
VIEWPORT = "Autodesk.Revit.DB.Viewport"
ELEVATION_MARKER = "Autodesk.Revit.DB.ElevationMarker"

# One row per side-element kind: category name, BuiltInCategory names,
# category id as text (None when no live check recorded it), the element
# classes that may carry it, and the owner rule. The owner rule is "new"
# (a new view owns it), "none" (no owner view), "either", or "any" (the
# elevation marker sits in a host view, so its owner is that host).
# "Views" and "Sheets" name the planned view and its sheet. They are in the
# table for the name-only checks; the fact check takes them only when the
# caller names them in allow_categories.
CATEGORIES = (
    {"name": "Cameras", "built_in": ("OST_Cameras",), "id": None,
     "classes": (ELEMENT,), "owner": "either"},
    {"name": "Section Boxes", "built_in": ("OST_SectionBox",), "id": None,
     "classes": (ELEMENT,), "owner": "either"},
    {"name": "Sun Path", "built_in": ("OST_SunPath",), "id": "-2009609",
     "classes": (ELEMENT, SUN_SETTINGS), "owner": "new"},
    {"name": "Viewports", "built_in": ("OST_Viewports",), "id": "-2000510",
     "classes": (VIEWPORT,), "owner": "none"},
    {"name": "Work Plane Grid",
     "built_in": ("OST_WorkPlaneGrid", "OST_IOSWorkPlaneGrid"), "id": "-2000055",
     "classes": (ELEMENT,), "owner": "either"},
    {"name": "Elevations", "built_in": ("OST_Elev",), "id": None,
     "classes": (ELEMENT, ELEVATION_MARKER), "owner": "any"},
    # Each elevation also adds one OST_Viewers element. Its shown name is "Views" too (live, issue #593).
    {"name": "Views", "built_in": ("OST_Views", "OST_Viewers"), "id": None,
     "classes": (), "owner": "none"},
    {"name": "Sheets", "built_in": ("OST_Sheets",), "id": None,
     "classes": (), "owner": "none"},
)
CATEGORY_NAMES = tuple(row["name"] for row in CATEGORIES)
BUILT_IN_NAMES = tuple(name for row in CATEGORIES for name in row["built_in"])

# Per new view, for the checks that see category names and counts only
# (detail_preview). A category with no row here is bounded by the total.
NAME_LIMITS_PER_VIEW = {
    "Viewports": 1,        # the hidden viewport on no sheet
    "(no category)": 2,    # the sketch plane and the extent element
    "Sun Path": 2,         # two were seen live for one elevation
    "Work Plane Grid": 1,
}


def built_in_ids(enum):
    """{category name: [id text, ...]} for category_ids, from DB.BuiltInCategory.

    Every name of a row counts: one row can hold more than one category.
    """
    ids = {}
    for row in CATEGORIES:
        for name in row["built_in"]:
            value = getattr(enum, name, None)
            if value is not None:
                ids.setdefault(row["name"], []).append(str(int(value)))
    return ids


def _row_for_id(category_id):
    for row in CATEGORIES:
        if row["id"] is not None and row["id"] == category_id:
            return row
    return None


def _row_for_name(name):
    for row in CATEGORIES:
        if row["name"] == name:
            return row
    return None


def _owner_ok(rule, owner, view_ids):
    if rule == "any":
        return True
    if rule == "new":
        return owner in view_ids
    if rule == "none":
        return owner == "-1"
    return owner == "-1" or owner in view_ids


def is_side_element(fact, view_ids, modified=False, allow_categories=(),
                    category_ids=None):
    """True for one internal element that Revit adds or changes with a new view.

    fact: {"class": full .NET class name or None, "category_id": text or
    None, "category_name": text or None, "owner_id": text, "sheet_id":
    text or None (viewports), "category_type": text or None}. A caller
    gives the fields it can read; the class, category and owner rules all
    apply to the fields that are present.
    view_ids: the ids of the new views, as text.
    modified: True for a changed element. Only the uncategorized internal
    element and the owner Family element of a family preview pass.
    allow_categories: category names the caller also accepts as side
    elements (for example "Views" when Revit adds a second view element).
    category_ids: the result of built_in_ids(DB.BuiltInCategory), for the
    kinds whose id no live check recorded.
    """
    kind = fact.get("class")
    category_id = fact.get("category_id")
    owner = fact.get("owner_id")
    if modified:
        if kind in ("Family", "Autodesk.Revit.DB.Family"):
            return True
        return kind in (ELEMENT, None) and category_id is None \
            and not fact.get("category_name") and owner == "-1"
    row = _row_for_id(category_id) if category_id is not None else None
    if row is None and fact.get("category_name"):
        row = _row_for_name(fact["category_name"])
    if row is None and category_id is not None and category_ids:
        for name, values in category_ids.items():
            if category_id in values:
                row = _row_for_name(name)
                break
    if category_id is None and not fact.get("category_name"):
        # The sketch plane and the extent element have no category.
        return kind in (ELEMENT, SKETCH_PLANE, None) \
            and _owner_ok("either", owner, view_ids)
    if row is None:
        # An internal or annotation element of a new view, for example the
        # work plane grid under a category id that no check recorded. A
        # model element has a model category and still fails.
        return fact.get("category_type") in ("Internal", "Annotation") \
            and _owner_ok("either", owner, view_ids)
    if row["name"] in ("Views", "Sheets") and row["name"] not in allow_categories:
        return False
    if row["classes"] and kind is not None and kind not in row["classes"]:
        return False
    if row["name"] == "Viewports" and fact.get("sheet_id") not in (None, "-1"):
        return False
    return _owner_ok(row["owner"], owner, view_ids)


def is_side_category(name, allow_categories=()):
    """True for a category name that a new view may add (name-only checks)."""
    if name in (None, "", "(no category)"):
        return True
    for row in CATEGORIES:
        if row["name"].lower() == name.lower():
            if row["name"] in ("Views", "Sheets"):
                return row["name"] in allow_categories
            return True
    return False


def is_side_row(row, modified=False):
    """True for one changes row of a saved pyRevit run record.

    A row has the short class name, the category name and no owner view, so
    this check is weaker than is_side_element. Use it only for an offline
    check of a run whose script already made the full check in Revit.
    """
    kind = row.get("class")
    name = row.get("category")
    if not name:
        return kind == "Element" or (kind == "SketchPlane" and not modified)
    known = _row_for_name(name)
    return not modified and known is not None \
        and kind in [item.split(".")[-1] for item in known["classes"]]


def within_limit(added, modified, view_count, modified_limit=None):
    """True when the side-element counts stay inside the bound.

    added and modified are counts or collections. At most ADDED_PER_VIEW
    added side elements pass for each new view. Changed side elements pass
    up to modified_limit (MODIFIED_PER_BATCH by default).
    """
    if modified_limit is None:
        modified_limit = MODIFIED_PER_BATCH
    return len(added) <= ADDED_PER_VIEW * view_count \
        and len(modified) <= modified_limit


def problems(extras, describe, view_ids, allow_categories=(), category_ids=None):
    """Scope problems for added ids that the preview did not list.

    describe(id_text) returns a fact for is_side_element, or None when the
    element is gone. At most ADDED_PER_VIEW extras pass for each new view.
    """
    found = []
    if len(extras) > ADDED_PER_VIEW * len(view_ids):
        found.append("Revit reported %s extra added ids, the limit is %s."
                     % (len(extras), ADDED_PER_VIEW * len(view_ids)))
    unexpected = 0
    for item in extras:
        fact = describe(item)
        if fact is None or not is_side_element(
                fact, view_ids, allow_categories=allow_categories,
                category_ids=category_ids):
            unexpected += 1
    if unexpected:
        found.append("Revit added %s extra element(s) that no new view owns "
                     "and that are not helper kinds." % unexpected)
    return found
