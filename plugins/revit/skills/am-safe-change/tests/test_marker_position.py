"""An Revit 2026 ElevationMarker has a plain Location with no Point (live check, issue #160)."""
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "probe_room_views.py"


class XYZ(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z

    def DistanceTo(self, other):
        return ((self.X - other.X) ** 2 + (self.Y - other.Y) ** 2 + (self.Z - other.Z) ** 2) ** 0.5


class LocationPoint(object):
    pass


@pytest.fixture
def marker_position(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=NS(LocationPoint=LocationPoint, XYZ=XYZ)))
    monkeypatch.setitem(sys.modules, "read_room_finish_boundaries", NS())
    monkeypatch.setitem(sys.modules, "read_room_view_audit", NS())
    return runpy.run_path(str(SCRIPT))["marker_position"]


ROOM = NS(IsPointInRoom=lambda point: True)


def marker(box):
    return NS(Location=object(), get_BoundingBox=lambda view: box if view == "plan" else None)


def test_plain_location_uses_the_marker_box_in_its_plan_view(marker_position):
    box = NS(Min=XYZ(2, 3, 0), Max=XYZ(8, 9, 0))
    assert marker_position(marker(box), XYZ(5, 6, 0), ROOM, "plan").X == 5


def test_plain_location_without_a_box_is_refused(marker_position):
    with pytest.raises(ValueError):
        marker_position(marker(None), XYZ(5, 6, 0), ROOM, "plan")


def test_a_reviewed_point_outside_the_marker_box_is_refused(marker_position):
    box = NS(Min=XYZ(20, 3, 0), Max=XYZ(28, 9, 0))
    with pytest.raises(ValueError):
        marker_position(marker(box), XYZ(5, 6, 0), ROOM, "plan")


class Pt(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z


class Line(object):
    def __init__(self, a, b):
        self.a, self.b = a, b

    def GetEndPoint(self, index):
        return (self.a, self.b)[index]


class Loop(list):
    def Dispose(self):
        pass


class Loops(list):
    @property
    def Count(self):
        return len(self)


def test_read_crop_converts_the_world_crop_shape_to_crop_coordinates(monkeypatch):
    """Live check (issue #160): GetCropShape is in world coordinates, the reviewed crop in crop-box coordinates."""
    monkeypatch.setitem(sys.modules, "pyrevit.api", NS(DB=NS(Line=Line, LocationPoint=LocationPoint, XYZ=XYZ)))
    monkeypatch.setitem(sys.modules, "read_room_finish_boundaries", NS())
    monkeypatch.setitem(sys.modules, "read_room_view_audit", NS())
    read_crop = runpy.run_path(str(SCRIPT))["read_crop"]
    # The crop plane is x = 56 in the world. Crop-box x = world y, crop-box y = world z.
    to_crop = NS(OfPoint=lambda p: Pt(p.Y, p.Z, p.X - 56))
    world = [((56, 1, 0), (56, 1, 9)), ((56, 1, 9), (56, 5, 9)), ((56, 5, 9), (56, 5, 0)), ((56, 5, 0), (56, 1, 0))]
    loop = Loop(Line(Pt(*a), Pt(*b)) for a, b in world)
    manager = NS(Split=False, ShapeSet=False, GetCropShape=lambda: Loops([loop]), Dispose=lambda: None)
    view = NS(GetCropRegionShapeManager=lambda: manager, CropBox=NS(Transform=NS(Inverse=to_crop)))
    assert read_crop(view, [1, 0], [5, 9]) == [[1, 0], [1, 9], [5, 0], [5, 9]]
