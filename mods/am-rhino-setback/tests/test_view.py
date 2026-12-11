# -*- coding: utf-8 -*-
import math

import pytest


@pytest.fixture
def v(parts):
    return parts["view"]


class _V(object):
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = float(x), float(y), float(z)

    def xyz(self):
        return (self.X, self.Y, self.Z)


class _FakeViewport(object):
    """Copies the RhinoViewport calls the game makes. SetViewProjection with
    updateTargetLocation=True puts a new target on the line of sight, as Rhino does."""

    def __init__(self, target=(0, 0, 0)):
        self.CameraLocation = _V(-300, -520, 420)
        self.CameraTarget = _V(*target)
        self.CameraDirection = _V(300, 520, -420)
        self.CameraUp = _V(0, 0, 1)
        self.calls = []

    def info(self):
        return (self.CameraLocation, self.CameraDirection, self.CameraUp)

    def SetViewProjection(self, info, update_target):
        self.calls.append(("SetViewProjection", update_target))
        self.CameraLocation, self.CameraDirection, self.CameraUp = info
        if update_target:
            loc, d = self.CameraLocation, self.CameraDirection
            self.CameraTarget = _V(loc.X + 3 * d.X, loc.Y + 3 * d.Y, loc.Z + 3 * d.Z)

    def SetCameraTarget(self, t, update_location):
        self.calls.append(("SetCameraTarget", update_location))
        assert update_location is False
        loc = self.CameraLocation
        self.CameraTarget = t
        self.CameraDirection = _V(t.X - loc.X, t.Y - loc.Y, t.Z - loc.Z)

    def SetCameraDirection(self, d, update_target):
        self.calls.append(("SetCameraDirection", update_target))
        assert update_target is False
        self.CameraDirection = d

    def move(self, target, location, up=(0, 0, 1)):
        """The game moves the camera, as SetCameraLocations does."""
        self.CameraTarget = _V(*target)
        self.CameraLocation = _V(*location)
        self.CameraDirection = _V(target[0] - location[0], target[1] - location[1],
                                  target[2] - location[2])
        self.CameraUp = _V(*up)


@pytest.mark.parametrize("target", [(0, 0, 0), (40, -15, 7)])
def test_restore_view_after_many_scale_switches(v, target):
    vp = _FakeViewport(target)
    before = (vp.CameraTarget.xyz(), vp.CameraLocation.xyz(), vp.CameraDirection.xyz(),
              vp.CameraUp.xyz())
    saved = v.save_view(vp, vp.info())
    for i in range(5):
        t, loc = v.plan_camera(16, 16)                    # parallel
        vp.move(t, loc, (0, 0.2, 1))
        t, loc = v.chase_camera(100 + i, 50, 0.3 * i)     # perspective
        vp.move(t, loc)
        t, loc = v.eye_camera(100 + i, 50, 0.5 * i, 0.1)  # perspective
        vp.move(t, loc)
    err = v.restore_view(vp, saved)
    after = (vp.CameraTarget.xyz(), vp.CameraLocation.xyz(), vp.CameraDirection.xyz(),
             vp.CameraUp.xyz())
    assert after == before
    assert err == {"target": 0.0, "location": 0.0, "direction": 0.0, "up": 0.0}
    assert ("SetViewProjection", True) not in vp.calls


def test_ray_ground_and_pick_in_mm_document(v):
    origin_m, dir_m = (100.0, 50.0, 40.0), (0.3, 0.4, -0.5)
    hit_m = v.ray_ground(origin_m, dir_m)
    origin_mm = tuple(c * 1000.0 for c in origin_m)
    hit_mm = v.ray_ground(origin_mm, dir_m)
    hit_mm_m = (hit_mm[0] / 1000.0, hit_mm[1] / 1000.0)
    assert hit_mm_m == pytest.approx(hit_m)
    assert v.plot_at(hit_mm_m[0], hit_mm_m[1], 16, 16) == v.plot_at(hit_m[0], hit_m[1], 16, 16)
    assert v.plot_at(hit_m[0], hit_m[1], 16, 16) == (4, 2)   # (124, 82) m


def test_ray_ground_refuses_upward_rays(v):
    assert v.ray_ground((0, 0, 10), (1, 0, 0.5)) is None
    assert v.ray_ground((0, 0, 10), (1, 0, 0)) is None
    assert v.ray_ground((0, 0, -5), (0, 0, -1)) is None    # ground is behind the ray
    assert v.ray_ground((5, 6, 10), (0, 0, -1)) == (5.0, 6.0)


def test_screen_to_client_with_dpi_scale(v):
    rect = (100, 50, 600, 400)
    assert v.screen_to_client((400, 250), rect, 1.5) == (300, 200)
    assert v.screen_to_client((50, 50), rect, 1.5) is None
    assert v.screen_to_client((700, 250), rect, 1.5) is None   # right edge is outside
    assert v.screen_to_client((100, 50), rect, 1.5) == (0, 0)


def test_plot_at_bounds(v):
    assert v.plot_at(0, 0, 16, 16) == (0, 0)
    assert v.plot_at(29.9, 30.0, 16, 16) == (0, 1)
    assert v.plot_at(479.9, 479.9, 16, 16) == (15, 15)
    assert v.plot_at(480.0, 10, 16, 16) is None
    assert v.plot_at(-0.1, 10, 16, 16) is None
    assert v.plot_at(10, -0.1, 16, 16) is None


def test_chase_camera_is_behind_the_car(v):
    t, loc = v.chase_camera(100.0, 50.0, math.pi / 2)    # car heads north
    assert loc == pytest.approx((100.0, 38.0, 5.0))
    assert t == pytest.approx((100.0, 70.0, 0.0))


def test_eye_camera_is_at_eye_height(v):
    t, loc = v.eye_camera(10.0, 20.0, 0.0, 0.0)
    assert loc == (10.0, 20.0, 1.6)
    assert t == pytest.approx((20.0, 20.0, 1.6))
    assert v.LENS_PERSPECTIVE == 24.0


def test_plan_camera_is_centred_and_scaled(v):
    t, loc = v.plan_camera(16, 16)
    assert t == (240.0, 240.0, 0.0)
    assert loc == (-60.0, -280.0, 420.0)
    t2, loc2 = v.plan_camera(32, 32)
    assert loc2[2] == 840.0 and t2 == (480.0, 480.0, 0.0)


def test_view_has_no_rhino_import(v):
    assert not hasattr(v, "Rhino") and not hasattr(v, "sc")
