#! python3
# view.py - camera save and restore, camera math for the three scales, picking math.
# Pure Python. No Rhino import: viewports are passed in (duck-typed). All lengths in metres
# unless a function says otherwise.
import math

# Must equal city.CELL (a plot is 30 x 30 m). A test checks that they match.
CELL = 30.0

LENS_PERSPECTIVE = 24.0   # 35 mm lens length for the street and ground views
EYE_H = 1.6               # eye height on foot, metres
CHASE_BACK = 12.0         # chase camera: metres behind the car
CHASE_UP = 5.0            # chase camera: metres above the road
CHASE_AHEAD = 20.0        # chase camera: looks this far ahead
EYE_LOOK = 10.0           # foot camera: target distance along the view direction


# ---- save and restore the camera (the viewport is passed in) --------------------------------
def save_view(vp, info):
    """Remember the camera before the game takes over the view. `info` is
    Rhino.DocObjects.ViewportInfo(vp). The target is kept as a separate value, because
    the ViewportInfo restore alone does not bring the target back."""
    return {"info": info, "target": vp.CameraTarget, "location": vp.CameraLocation,
            "direction": vp.CameraDirection, "up": vp.CameraUp}


def _gap(a, b):
    return math.sqrt((a.X - b.X) ** 2 + (a.Y - b.Y) ** 2 + (a.Z - b.Z) ** 2)


def _turn(a, b):
    """Angle in radians between two vectors (0 when one of them has no length)."""
    la = math.sqrt(a.X * a.X + a.Y * a.Y + a.Z * a.Z)
    lb = math.sqrt(b.X * b.X + b.Y * b.Y + b.Z * b.Z)
    if la == 0 or lb == 0:
        return 0.0
    c = (a.X * b.X + a.Y * b.Y + a.Z * b.Z) / (la * lb)
    return math.acos(max(-1.0, min(1.0, c)))


def restore_view(vp, saved, tol=1e-6):
    """Put the camera back as save_view found it, then read it back.
    Returns the remaining errors: target and location in model units, direction and up in
    radians. All are 0 when the restore is exact."""
    # updateTargetLocation must be False. With True, Rhino puts a new target on the line of
    # sight: the picture stays the same, but the orbit pivot moves (seen after a game run).
    vp.SetViewProjection(saved["info"], False)
    if _gap(vp.CameraTarget, saved["target"]) > tol:
        vp.SetCameraTarget(saved["target"], False)
    if _turn(vp.CameraDirection, saved["direction"]) > tol:
        vp.SetCameraDirection(saved["direction"], False)
    if _turn(vp.CameraUp, saved["up"]) > tol:
        vp.CameraUp = saved["up"]
    return {"target": _gap(vp.CameraTarget, saved["target"]),
            "location": _gap(vp.CameraLocation, saved["location"]),
            "direction": _turn(vp.CameraDirection, saved["direction"]),
            "up": _turn(vp.CameraUp, saved["up"])}


# ---- camera math (metres, plain tuples) ------------------------------------------------------
def plan_camera(w, h):
    """Parallel plan view of a w x h plot city. Returns (target, location). The offsets are
    the old 16 x 16 city numbers (-300, -520, 420 from the centre), scaled to the bounds."""
    cx, cy = w * CELL / 2.0, h * CELL / 2.0
    k = max(w, h) / 16.0
    return (cx, cy, 0.0), (cx - 300.0 * k, cy - 520.0 * k, 420.0 * k)


def chase_camera(x, y, heading):
    """Street view: 12 m behind the car, 5 m up, looking at a point 20 m ahead on the road.
    heading is in radians, 0 = +X."""
    c, s = math.cos(heading), math.sin(heading)
    target = (x + c * CHASE_AHEAD, y + s * CHASE_AHEAD, 0.0)
    location = (x - c * CHASE_BACK, y - s * CHASE_BACK, CHASE_UP)
    return target, location


def eye_camera(x, y, yaw, pitch):
    """Ground view: eye at 1.6 m, target 10 m along the view direction."""
    cp = math.cos(pitch)
    d = (cp * math.cos(yaw), cp * math.sin(yaw), math.sin(pitch))
    target = (x + d[0] * EYE_LOOK, y + d[1] * EYE_LOOK, EYE_H + d[2] * EYE_LOOK)
    return target, (x, y, EYE_H)


# ---- picking math ----------------------------------------------------------------------------
def ray_ground(origin, direction):
    """Where a ray meets the ground plane z = 0. Returns (x, y), or None when the ray
    points up or runs level. Works in any unit: the answer has the unit of the input."""
    dz = direction[2]
    if dz >= -1e-12:
        return None
    t = -origin[2] / dz
    if t < 0:
        return None
    return origin[0] + direction[0] * t, origin[1] + direction[1] * t


def screen_to_client(cursor_xy, view_rect, dpi_scale):
    """Physical cursor pixels -> viewport client pixels. view_rect is (left, top, width,
    height) in physical pixels. Returns None when the cursor is outside the view.
    Client pixels are physical too, so dpi_scale does not scale them; it is checked only
    so a bad value (0 or less) fails loudly instead of giving a wrong pick."""
    if not dpi_scale or dpi_scale <= 0:
        raise ValueError("dpi_scale must be positive")
    left, top, width, height = view_rect
    cx, cy = cursor_xy[0] - left, cursor_xy[1] - top
    if cx < 0 or cy < 0 or cx >= width or cy >= height:
        return None
    return cx, cy


def plot_at(x, y, w, h):
    """Plot (column, row) at a point in metres. None outside the w x h city."""
    c, r = int(math.floor(x / CELL)), int(math.floor(y / CELL))
    if c < 0 or r < 0 or c >= w or r >= h:
        return None
    return c, r
