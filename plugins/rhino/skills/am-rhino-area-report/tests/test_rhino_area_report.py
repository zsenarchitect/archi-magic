"""Offline tests for scripts/rhino_area_report.py (no Rhino needed). Run: py -3 -m pytest -q tests"""
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("rhino_area_report", os.path.join(HERE, "..", "scripts", "rhino_area_report.py"))
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


class Units(unittest.TestCase):
    def test_mm2_to_m2(self):
        self.assertAlmostEqual(a.to_m2(1_000_000, 0.001), 1.0)

    def test_ft2_to_m2(self):
        self.assertAlmostEqual(a.to_m2(1.0, 0.3048), 0.09290304)

    def test_m2_to_ft2(self):
        self.assertAlmostEqual(a.m2_to_ft2(1.0), 10.7639104167, places=8)

    def test_round_trip_feet(self):
        # 100 ft2 drawn in feet must report 100 ft2.
        self.assertAlmostEqual(a.m2_to_ft2(a.to_m2(100.0, 0.3048)), 100.0, places=6)


class LayerFilter(unittest.TestCase):
    def test_no_filter_selects_all(self):
        self.assertTrue(a.layer_selected("Any::Thing", []))

    def test_sublayer_selected(self):
        self.assertTrue(a.layer_selected("Plans::L1::Rooms", ["Plans::L1"]))

    def test_name_prefix_is_not_a_sublayer(self):
        self.assertFalse(a.layer_selected("Plans::L10", ["Plans::L1"]))


class Summary(unittest.TestCase):
    ITEMS = [
        {"layer": "Rooms", "group": "Office", "area": 20_000_000.0},
        {"layer": "Rooms", "group": "Office", "area": 10_000_000.0},
        {"layer": "Rooms", "group": "Lab", "area": 15_000_000.0},
        {"layer": "Core", "group": "", "area": 5_000_000.0},
    ]

    def test_groups_and_sorting(self):
        rows, _ = a.summarize(self.ITEMS, 0.001)
        self.assertEqual([(r["layer"], r["group"], r["count"]) for r in rows],
                         [("Core", "", 1), ("Rooms", "Lab", 1), ("Rooms", "Office", 2)])

    def test_values_in_m2(self):
        rows, totals = a.summarize(self.ITEMS, 0.001)
        self.assertEqual([r["area_m2"] for r in rows], [5.0, 15.0, 30.0])
        self.assertEqual(totals["area_m2"], 50.0)
        self.assertEqual(totals["count"], 4)

    def test_empty(self):
        rows, totals = a.summarize([], 1.0)
        self.assertEqual(rows, [])
        self.assertEqual(totals["area_m2"], 0)

    def test_csv_header_uses_unit_label(self):
        rows, _ = a.summarize(self.ITEMS[:1], 0.001)
        header, data = a.csv_table(rows, "mm")
        self.assertEqual(header[3], "area_mm2")
        self.assertEqual(data[0][:3], ["Rooms", "Office", 1])


# -- duplicates and nested outlines: pure functions ---------------------------

def item(ident, kind="curve", area=100.0, layer="Rooms", inside=(), centroid=(5.0, 5.0, 0.0),
         bbox=(0.0, 0.0, 0.0, 10.0, 10.0, 0.0), group=""):
    return {"id": ident, "layer": layer, "group": group, "area": area, "kind": kind,
            "centroid": centroid, "bbox": bbox, "inside": list(inside)}


def outer_and_inner(inner_area=10.0, inner_layer="Rooms"):
    return [item("o"), item("i", area=inner_area, layer=inner_layer, inside=["o"])]


def test_curve_hatch_and_surface_on_one_outline_count_once():
    items = [item("c", "curve"), item("h", "hatch"), item("s", "surface")]
    kept, dup = a.drop_duplicates(items, 0.001)
    assert [i["id"] for i in kept] == ["c"]
    assert dup == [{"kept": "c", "left_out": ["h", "s"]}]


def test_the_curve_is_kept_in_any_order():
    kept, dup = a.drop_duplicates([item("h", "hatch"), item("c", "curve")], 0.001)
    assert [i["id"] for i in kept] == ["c"]
    assert dup == [{"kept": "c", "left_out": ["h"]}]


def test_a_duplicate_gives_its_group_to_an_outline_with_none():
    kept, _ = a.drop_duplicates([item("c"), item("h", "hatch", group="101")], 0.001)
    assert kept[0]["group"] == "101"


def test_equal_rooms_at_two_places_are_not_duplicates():
    other = item("d", centroid=(25.0, 5.0, 0.0), bbox=(20.0, 0.0, 0.0, 30.0, 10.0, 0.0))
    kept, dup = a.drop_duplicates([item("c"), other], 0.001)
    assert len(kept) == 2 and dup == []


def test_same_outline_on_two_layers_is_not_a_duplicate():
    kept, dup = a.drop_duplicates([item("c"), item("d", layer="Floors")], 0.001)
    assert len(kept) == 2 and dup == []


def test_nested_outline_is_reported_and_total_waits():
    nested = a.find_nested(outer_and_inner())
    assert nested == [{"outer": "o", "inner": ["i"]}]
    assert a.total_status(None, nested, [], []) == "ask_nested"
    assert a.total_status("separate", nested, [], []) == "ok"
    assert a.total_status("subtract", nested, [], []) == "ok"


def test_subtract_takes_the_inner_area_from_the_outer():
    items = outer_and_inner()
    out = a.apply_nested(items, a.find_nested(items), "subtract")
    assert [(i["id"], i["area"]) for i in out] == [("o", 90.0)]
    assert items[0]["area"] == 100.0


def test_separate_keeps_both_rows():
    items = outer_and_inner()
    out = a.apply_nested(items, a.find_nested(items), "separate")
    assert [(i["id"], i["area"]) for i in out] == [("o", 100.0), ("i", 10.0)]


def test_three_deep_subtracts_each_area_once():
    items = [item("a"), item("b", area=40.0, inside=["a"]), item("c", area=10.0, inside=["a", "b"])]
    nested = a.find_nested(items)
    assert nested == [{"outer": "a", "inner": ["b"]}, {"outer": "b", "inner": ["c"]}]
    out = a.apply_nested(items, nested, "subtract")
    assert [(i["id"], i["area"]) for i in out] == [("a", 60.0), ("c", 10.0)]
    assert sum(i["area"] for i in out) == 70.0


def test_find_nested_and_subtract_stay_in_one_layer():
    items = outer_and_inner(inner_layer="Floors")
    assert a.find_nested(items) == []
    assert a.across_layers(items) == [{"outer_layer": "Rooms", "inner_layer": "Floors", "count": 1}]
    assert len(a.apply_nested(items, [], "subtract")) == 2


# -- main with a small stand-in for Rhino (rectangles only) -------------------

def _meets(r, s):
    return (min(r[2], s[2]) - max(r[0], s[0]), min(r[3], s[3]) - max(r[1], s[1]))


def _within(r, s):
    return r[0] >= s[0] and r[1] >= s[1] and r[2] <= s[2] and r[3] <= s[3]


class Plane:
    def __init__(self, z):
        self.Origin = z
        self.Normal = types.SimpleNamespace(IsParallelTo=lambda other: 1)

    def DistanceTo(self, z):
        return z - self.Origin

    def ClosestPoint(self, point):
        return types.SimpleNamespace(X=point.X, Y=point.Y, Z=self.Origin)


class Curve:
    IsClosed = True

    def __init__(self, x0, y0, x1, y1, z=0.0):
        self.rect, self.z = (x0, y0, x1, y1), z

    @property
    def area(self):
        return (self.rect[2] - self.rect[0]) * (self.rect[3] - self.rect[1])

    @property
    def centroid(self):
        return (self.rect[0] + self.rect[2]) / 2.0, (self.rect[1] + self.rect[3]) / 2.0

    def IsPlanar(self, tol):
        return True

    def TryGetPlane(self, tol):
        return True, Plane(self.z)

    def GetBoundingBox(self, accurate):
        p = lambda x, y: types.SimpleNamespace(X=x, Y=y, Z=self.z)
        return types.SimpleNamespace(Min=p(*self.rect[:2]), Max=p(*self.rect[2:]))

    def Contains(self, point, plane, tol):
        x0, y0, x1, y1 = self.rect
        if x0 < point.X < x1 and y0 < point.Y < y1:
            return "Inside"
        return "Coincident" if x0 <= point.X <= x1 and y0 <= point.Y <= y1 else "Outside"

    @staticmethod
    def PlanarClosedCurveRelationship(one, two, plane, tol):
        w, h = _meets(one.rect, two.rect)
        if w < 0 or h < 0:
            return "Disjoint"
        # as in Rhino, outlines that touch or coincide count as intersecting
        if _within(one.rect, two.rect) and not any(p == q for p, q in zip(one.rect, two.rect)):
            return "AInsideB"
        if _within(two.rect, one.rect) and not any(p == q for p, q in zip(one.rect, two.rect)):
            return "BInsideA"
        return "MutualIntersection"

    @staticmethod
    def CreateBooleanIntersection(one, two, tol):
        w, h = _meets(one.rect, two.rect)
        if w <= 0 or h <= 0 or isinstance(one, Ell) or isinstance(two, Ell):
            return []  # for an Ell: Rhino gives no region
        r, s = one.rect, two.rect
        return [Curve(max(r[0], s[0]), max(r[1], s[1]), min(r[2], s[2]), min(r[3], s[3]), one.z)]


class Ell(Curve):
    """An L: a rectangle less its upper right corner, from (cut_x, cut_y)."""

    def __init__(self, x0, y0, x1, y1, cut_x, cut_y):
        super().__init__(x0, y0, x1, y1)
        self.cut = Curve(cut_x, cut_y, x1, y1)

    @property
    def area(self):
        return Curve.area.fget(self) - self.cut.area

    @property
    def centroid(self):
        whole = Curve.area.fget(self)
        return tuple((whole * p - self.cut.area * q) / self.area
                     for p, q in zip(Curve.centroid.fget(self), self.cut.centroid))

    def Contains(self, point, plane, tol):
        x0, y0, x1, y1 = self.rect
        in_cut = point.X >= self.cut.rect[0] and point.Y >= self.cut.rect[1]
        return "Inside" if x0 < point.X < x1 and y0 < point.Y < y1 and not in_cut else "Outside"


class Face:
    def __init__(self, outer, holes):
        self.OuterLoop = types.SimpleNamespace(To3dCurve=lambda: outer)
        self.Loops = [types.SimpleNamespace(LoopType="Outer", To3dCurve=lambda: outer)] + [
            types.SimpleNamespace(LoopType="Inner", To3dCurve=lambda h=h: h) for h in holes]

    def IsPlanar(self, tol):
        return True


class Brep:
    def __init__(self, outer, holes=()):
        self.outer, self.holes = outer, list(holes)
        self.Faces = FaceList([Face(outer, self.holes)])


class FaceList(list):
    Count = property(len)


class Extrusion:
    pass


class Hatch:
    def __init__(self, outer, holes=()):
        self.outer, self.holes = outer, list(holes)

    def Get3dCurves(self, outer):
        return [self.outer] if outer else self.holes


class Other:
    pass


def _properties(g):
    if isinstance(g, Curve):
        area = g.area
        curve = g
    else:
        area = g.outer.area - sum(h.area for h in g.holes)
        curve = g.outer
    x, y = curve.centroid
    return types.SimpleNamespace(Area=area, Centroid=types.SimpleNamespace(X=x, Y=y, Z=curve.z))


def run_main(objects, **inputs):
    """objects: (id, layer, geometry[, ObjectType])."""
    layers = sorted({o[1] for o in objects})
    rhino_objects = [types.SimpleNamespace(
        Id=o[0], Geometry=o[2], ObjectType=o[3] if len(o) > 3 else "Curve",
        Attributes=types.SimpleNamespace(LayerIndex=layers.index(o[1]), GetUserString=lambda key: ""))
        for o in objects]
    doc = types.SimpleNamespace(
        ModelUnitSystem="Meters", ModelAbsoluteTolerance=0.001, Name="test.3dm",
        Layers=[types.SimpleNamespace(FullPath=n) for n in layers],
        Objects=types.SimpleNamespace(GetObjectList=lambda settings: [
            o for o in rhino_objects  # as in Rhino, lights are listed only on request
            if o.ObjectType != "Light" or getattr(settings, "IncludeLights", False)]))
    rhino = types.ModuleType("Rhino")
    rhino.DocObjects = types.SimpleNamespace(ObjectEnumeratorSettings=types.SimpleNamespace)
    rhino.Geometry = types.SimpleNamespace(
        Curve=Curve, Brep=Brep, Extrusion=Extrusion, Hatch=Hatch,
        AreaMassProperties=types.SimpleNamespace(Compute=_properties),
        RegionContainment=types.SimpleNamespace(
            Disjoint="Disjoint", MutualIntersection="MutualIntersection",
            AInsideB="AInsideB", BInsideA="BInsideA"),
        BrepLoopType=types.SimpleNamespace(Inner="Inner"),
        Point3d=lambda x, y, z: types.SimpleNamespace(X=x, Y=y, Z=z),
        PointContainment=types.SimpleNamespace(Inside="Inside"))
    rhino.RhinoMath = types.SimpleNamespace(UnitScale=lambda one, two: 1.0)
    rhino.UnitSystem = types.SimpleNamespace(Meters="Meters")
    with mock.patch.dict(sys.modules, {"Rhino": rhino}), mock.patch.object(a, "INPUTS", inputs):
        return a.main(doc)


ROOM = Curve(1, 1, 3, 3)          # area 4
FLOOR = Curve(0, 0, 10, 10)       # area 100


def test_a_room_inside_a_floor_outline_on_another_layer_asks():
    objects = [("f", "Floors", FLOOR), ("r", "Rooms", ROOM)]
    r = run_main(objects)
    assert r["total_status"] == "ask_nested"
    assert r["totals"] is None and r["rows"] is None and r["csv_rows"] is None
    assert r["across_layers"] == [{"outer_layer": "Floors", "inner_layer": "Rooms", "count": 1}]
    assert r["basis"] == "Sum of closed planar outlines, planar faces and hatches. This is not a floor area."
    separate = run_main(objects, nested="separate")
    assert (separate["total_status"], separate["totals"]["area_m2"]) == ("ok", 104.0)
    subtract = run_main(objects, nested="subtract")
    assert subtract["totals"] is None and subtract["total_status"] == "ask_nested"
    assert [(x["layer"], x["area_m2"]) for x in subtract["rows"]] == [("Floors", 100.0), ("Rooms", 4.0)]


def test_an_unknown_nested_value_does_not_decide():
    r = run_main([("f", "A", FLOOR), ("r", "A", ROOM)], nested="yes")
    assert r["total_status"] == "ask_nested" and r["totals"] is None
    assert r["nested"] == [{"outer": "f", "inner": ["r"]}]


def test_a_room_that_shares_an_edge_with_the_floor_is_still_nested():
    r = run_main([("f", "A", FLOOR), ("r", "A", Curve(0, 0, 4, 4))])
    assert r["nested"] == [{"outer": "f", "inner": ["r"]}]


def test_rooms_side_by_side_are_not_nested():
    r = run_main([("a", "A", Curve(0, 0, 5, 5)), ("b", "A", Curve(5, 0, 10, 5))])
    assert (r["total_status"], r["totals"]["area_m2"], r["nested"]) == ("ok", 50.0, [])


def test_a_room_drawn_as_curve_and_hatch_is_one_hole():
    r = run_main([("f", "A", FLOOR), ("r", "A", ROOM), ("h", "A", Hatch(ROOM))], nested="subtract")
    assert r["duplicates"] == [{"kept": "r", "left_out": ["h"]}]
    assert r["nested"] == [{"outer": "f", "inner": ["r"]}]
    assert (r["totals"]["count"], r["totals"]["area_m2"]) == (1, 96.0)


def test_outlines_on_two_levels_are_not_nested():
    r = run_main([("f", "A", FLOOR), ("r", "A", Curve(1, 1, 3, 3, z=4.0))])
    assert (r["total_status"], r["nested"], r["totals"]["area_m2"]) == ("ok", [], 104.0)


def test_blocks_meshes_subd_and_other_types_are_counted_in_not_read():
    r = run_main([("1", "A", Other(), "InstanceReference"), ("2", "A", Other(), "InstanceReference"),
                  ("3", "A", Other(), "Mesh"), ("4", "A", Other(), "SubD")])
    assert r["not_read"] == {"InstanceReference": 2, "Mesh": 1, "SubD": 1}


def test_an_outline_in_the_hole_of_a_surface_is_not_taken_twice():
    hole = Curve(4, 4, 6, 6)
    for inner in (Curve(4.5, 4.5, 5.5, 5.5), hole):
        r = run_main([("s", "A", Brep(FLOOR, [hole])), ("i", "A", inner)], nested="subtract")
        assert r["nested"] == []
        assert r["totals"]["area_m2"] == 96.0 + inner.area


def test_one_outline_with_two_areas_gives_no_total():
    # An outline curve plus a hatch with a hole on the same outline: a sum counts the floor twice.
    hole = Curve(4, 4, 6, 6)
    objects = [("c", "A", FLOOR), ("h", "A", Hatch(FLOOR, [hole])), ("i", "A", hole)]
    for inputs in ({}, {"nested": "subtract"}):
        r = run_main(objects, **inputs)
        assert r["total_status"] == "ask_nested"
        assert r["totals"] is None and r["rows"] is None
        assert r["same_outline"] == [{"ids": ["c", "h"], "layers": ["A", "A"]}]


def test_one_outline_on_two_layers_gives_no_total_until_the_user_decides():
    objects = [("c", "Rooms", ROOM), ("h", "Fill", Hatch(ROOM))]
    r = run_main(objects)
    assert r["total_status"] == "ask_nested" and r["totals"] is None
    assert r["same_outline"] == [{"ids": ["c", "h"], "layers": ["Rooms", "Fill"]}]
    assert run_main(objects, nested="subtract")["totals"] is None
    assert run_main(objects, nested="separate")["totals"]["area_m2"] == 8.0


# -- outlines that cross, or go around a hole ---------------------------------

def test_an_outline_around_a_hole_of_its_parent_gives_no_subtract_total():
    hole, room = Curve(4, 4, 6, 6), Curve(1, 1, 9, 9)
    objects = [("s", "A", Brep(FLOOR, [hole])), ("r", "A", room)]
    for inputs in ({}, {"nested": "subtract"}):
        r = run_main(objects, **inputs)
        assert r["total_status"] == "ask_nested"
        assert r["totals"] is None and r["rows"] is None and r["csv_rows"] is None
        assert r["nested"] == [{"outer": "s", "inner": ["r"]}]
        assert r["overlaps"] == [{"ids": ["s", "r"], "layers": ["A", "A"], "kind": "around_hole",
                                  "shared_area_doc_units": 4.0}]
    separate = run_main(objects, nested="separate")
    assert (separate["total_status"], separate["totals"]["area_m2"]) == ("ok", 160.0)


CROSSING = [("f", "A", FLOOR), ("a", "A", Curve(1, 1, 9, 7)), ("b", "A", Curve(2, 2, 9.5, 9))]
CROSS_AB = {"ids": ["a", "b"], "layers": ["A", "A"], "kind": "cross", "shared_area_doc_units": 35.0}


def test_crossing_rooms_give_no_subtract_total():
    r = run_main(CROSSING, nested="subtract")
    assert r["total_status"] == "ask_nested"
    assert r["totals"] is None and r["rows"] is None
    assert r["overlaps"] == [CROSS_AB]


def test_separate_adds_crossing_rooms_and_still_lists_them():
    r = run_main(CROSSING, nested="separate")
    assert (r["total_status"], r["totals"]["area_m2"]) == ("ok", 200.5)
    assert r["overlaps"] == [CROSS_AB]


def test_a_room_that_crosses_the_floor_edge_asks():
    r = run_main([("f", "A", FLOOR), ("r", "A", Curve(8, 1, 12, 3))])
    assert r["total_status"] == "ask_nested" and r["totals"] is None and r["rows"] is None
    assert r["nested"] == []
    assert r["overlaps"] == [{"ids": ["f", "r"], "layers": ["A", "A"], "kind": "cross",
                              "shared_area_doc_units": 4.0}]


def test_rooms_that_share_an_edge_keep_the_plain_sum():
    objects = [("a", "A", Curve(0, 0, 5, 5)), ("b", "A", Curve(5, 0, 10, 5))]
    for inputs in ({}, {"nested": "subtract"}):
        r = run_main(objects, **inputs)
        assert (r["total_status"], r["totals"]["area_m2"], r["overlaps"]) == ("ok", 50.0, [])


def test_crossing_on_two_layers_keeps_the_layer_rows_with_subtract():
    r = run_main([("a", "A", Curve(0, 0, 4, 4)), ("b", "B", Curve(2, 0, 6, 4))], nested="subtract")
    assert r["total_status"] == "ask_nested" and r["totals"] is None
    assert [(x["layer"], x["area_m2"]) for x in r["rows"]] == [("A", 16.0), ("B", 16.0)]


def test_no_common_region_from_rhino_is_unclear():
    with mock.patch.object(Curve, "CreateBooleanIntersection", staticmethod(lambda one, two, tol: [])):
        r = run_main([("f", "A", FLOOR), ("r", "A", Curve(0, 0, 4, 4))], nested="subtract")
    assert r["total_status"] == "ask_nested" and r["totals"] is None and r["rows"] is None
    assert r["overlaps"] == [{"ids": ["f", "r"], "layers": ["A", "A"], "kind": "unclear",
                              "shared_area_doc_units": None}]


def test_subtract_never_gives_a_negative_area():
    # Rhino gives no common region and no centre is inside: the pair is not found.
    objects = [("f", "A", FLOOR), ("a", "A", Curve(0, 0, 10, 7)), ("b", "A", Curve(0, 4, 10, 10))]
    nested_only = [{"outer": "f", "inner": ["a", "b"]}]
    real = Curve.CreateBooleanIntersection

    def no_region_between_rooms(one, two, tol):
        return [] if {one.area, two.area} == {70, 60} else real(one, two, tol)

    with mock.patch.object(Curve, "CreateBooleanIntersection", staticmethod(no_region_between_rooms)):
        r = run_main(objects, nested="subtract")
    assert r["nested"] == nested_only and r["overlaps"] == []
    assert r["total_status"] == "ask_nested"
    assert r["totals"] is None and r["rows"] is None and r["csv_rows"] is None


def test_a_light_is_counted_in_not_read():
    r = run_main([("1", "A", Other(), "Light")])
    assert r["not_read"] == {"Light": 1}


def test_an_l_shaped_neighbour_is_not_unclear():
    # The centre of the L is outside the L and inside the room. They share only edges.
    objects = [("l", "A", Ell(0, 0, 10, 10, 2, 2)), ("r", "A", Curve(2, 2, 10, 10))]
    for inputs in ({}, {"nested": "subtract"}):
        r = run_main(objects, **inputs)
        assert (r["total_status"], r["totals"]["area_m2"], r["overlaps"]) == ("ok", 100.0, [])


def test_an_l_shape_with_no_common_region_is_probed_inside_itself():
    # A point in the lower left of the L is in the room, so the two do overlap.
    r = run_main([("l", "A", Ell(0, 0, 10, 10, 2, 2)), ("r", "A", Curve(-5, -5, 2, 1))])
    assert r["total_status"] == "ask_nested"
    assert [x["kind"] for x in r["overlaps"]] == ["unclear"]


def test_a_shaft_that_both_faces_cut_is_not_around_a_hole():
    shaft = Curve(4, 4, 6, 6)
    for child_hole in (shaft, Curve(3, 3, 7, 7)):  # the same hole, then a larger one
        objects = [("f", "A", Brep(FLOOR, [shaft])),
                   ("c", "A", Hatch(Curve(1, 1, 9, 9), [child_hole]))]
        r = run_main(objects, nested="subtract")
        # floor 100 - 4 = 96; the corridor is at depth 1, so it has no row and its area
        # (64 - its hole) comes off the floor: 96 - 60 = 36, or 96 - 48 = 48
        assert (r["total_status"], r["overlaps"]) == ("ok", [])
        assert r["totals"]["area_m2"] == 96.0 - (64.0 - child_hole.area)


if __name__ == "__main__":
    unittest.main()
