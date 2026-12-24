"""The one allow-list for the internal elements of a new view (issue #593).

A stray model element, an element owned by another view, and a count over
the limit must still fail. The am-issue-board copy must match the source.
"""
import os
import sys

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts")
sys.path.insert(0, os.path.abspath(SCRIPTS))
import view_side_elements as side  # noqa: E402

ELEMENT = "Autodesk.Revit.DB.Element"
VIEWS = {"100"}


def fact(kind=ELEMENT, category_id=None, owner="-1", **extra):
    row = {"class": kind, "category_id": category_id, "owner_id": owner}
    row.update(extra)
    return row


def test_live_seen_side_elements_pass():
    # Issue #143: the kinds a view duplicate adds, with their owners.
    assert side.is_side_element(fact(), VIEWS)
    assert side.is_side_element(
        fact("Autodesk.Revit.DB.SketchPlane", owner="100"), VIEWS)
    assert side.is_side_element(
        fact("Autodesk.Revit.DB.SunAndShadowSettings", "-2009609", "100"), VIEWS)
    assert side.is_side_element(fact(category_id="-2009609", owner="100"), VIEWS)
    assert side.is_side_element(fact(category_id="-2000055"), VIEWS)
    assert side.is_side_element(
        fact("Autodesk.Revit.DB.Viewport", "-2000510", sheet_id="-1"), VIEWS)
    # Issues #149 and #164: camera and section box, by category id from
    # BuiltInCategory (no live check recorded the ids).
    ids = {"Cameras": ["-2000001"], "Section Boxes": ["-2000002"]}
    assert side.is_side_element(fact(category_id="-2000001", owner="100"),
                                VIEWS, category_ids=ids)
    assert side.is_side_element(fact(category_id="-2000002"), VIEWS,
                                category_ids=ids)


def test_an_elevation_viewer_counts_as_a_view():
    # Issue #593, live on Revit 2026.3: each elevation adds one OST_Viewers element with no owner view.
    class BuiltIn(object):
        OST_Views = -2000279
        OST_Viewers = -2000278

    ids = side.built_in_ids(BuiltIn)
    assert ids == {"Views": ["-2000279", "-2000278"]}
    viewer = fact(category_id="-2000278")
    assert side.is_side_element(viewer, VIEWS, allow_categories=("Views",), category_ids=ids)
    assert not side.is_side_element(viewer, VIEWS, category_ids=ids)
    assert not side.is_side_element(fact(category_id="-2000278", owner="555"), VIEWS,
                                    allow_categories=("Views",), category_ids=ids)


def test_a_stray_model_element_still_fails():
    # A wall: a model category and a model class.
    assert not side.is_side_element(
        fact("Autodesk.Revit.DB.Wall", "-2000011"), VIEWS)
    assert not side.is_side_element(fact(category_id="-2000011"), VIEWS)
    assert not side.is_side_element(fact("Autodesk.Revit.DB.Wall"), VIEWS)
    # A model element that a new view owns is still a model element.
    assert not side.is_side_element(
        fact("Autodesk.Revit.DB.Wall", "-2000011", "100",
             category_type="Model"), VIEWS)
    assert not side.is_side_category("Walls")


def test_an_element_owned_by_another_view_still_fails():
    assert not side.is_side_element(
        fact("Autodesk.Revit.DB.SketchPlane", owner="555"), VIEWS)
    assert not side.is_side_element(
        fact(category_id="-2009609", owner="555"), VIEWS)
    assert not side.is_side_element(fact(category_id="-2009609"), VIEWS)
    # A viewport on a sheet is a placed viewport, not a side element.
    assert not side.is_side_element(
        fact("Autodesk.Revit.DB.Viewport", "-2000510", sheet_id="900"), VIEWS)
    # A second view element passes only when the caller allows it.
    view_fact = fact("Autodesk.Revit.DB.ViewPlan", category_name="Views")
    assert not side.is_side_element(view_fact, VIEWS)
    assert side.is_side_element(view_fact, VIEWS, allow_categories=("Views",))


def test_modified_side_elements_are_narrow():
    assert side.is_side_element(fact(), VIEWS, modified=True)
    assert side.is_side_element({"class": "Family"}, VIEWS, modified=True)
    assert not side.is_side_element(
        fact(category_id="-2000011"), VIEWS, modified=True)
    assert not side.is_side_element(
        fact("Autodesk.Revit.DB.Wall"), VIEWS, modified=True)


def test_the_count_is_bounded_per_view():
    assert side.within_limit([None] * side.ADDED_PER_VIEW, [], 1)
    assert not side.within_limit([None] * (side.ADDED_PER_VIEW + 1), [], 1)
    assert side.within_limit([None] * (2 * side.ADDED_PER_VIEW), [], 2)
    assert not side.within_limit([], [None] * (side.MODIFIED_PER_BATCH + 1), 3)
    facts = dict((str(i), fact()) for i in range(side.ADDED_PER_VIEW + 1))
    assert side.problems(list(facts), facts.get, VIEWS)
    assert side.problems(["missing"], facts.get, VIEWS)


def test_name_only_checks_use_the_same_list():
    for name in ("Cameras", "Section Boxes", "Sun Path", "Viewports",
                 "Work Plane Grid", None, "", "(no category)"):
        assert side.is_side_category(name), name
    assert not side.is_side_category("Views")
    assert side.is_side_category("Views", ("Views",))
    assert side.NAME_LIMITS_PER_VIEW["Viewports"] == 1
    assert side.NAME_LIMITS_PER_VIEW["(no category)"] == 2


def test_the_issue_board_copy_matches_the_source():
    root = os.path.abspath(os.path.join(SCRIPTS, "..", "..", "..", "..", ".."))
    source = os.path.join(root, "plugins", "revit", "skills", "am-safe-change", "scripts",
                          "view_side_elements.py")
    copy = os.path.join(root, "plugins", "revit", "skills", "am-issue-board", "scripts",
                        "view_side_elements.py")
    with open(source, "rb") as handle:
        source_bytes = handle.read()
    with open(copy, "rb") as handle:
        assert handle.read() == source_bytes
