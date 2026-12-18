# -*- coding: utf-8 -*-
"""Export visible Rhino 8 geometry to am-model-viewer/1 JSON.

Run inside Rhino 8 via rhino-mcp `run_python` (CPython 3; injects `__rhino_doc__`),
or import its pure-Python functions in offline unit tests with stub Rhino objects.

Read-only: changes nothing in the Rhino document.
Writes one JSON file (schema "am-model-viewer/1", units in feet, `source.app: "rhino"`,
GUID string IDs) and prints one `AM_RESULT ` JSON summary line when run in Rhino.

Optional inputs when run in Rhino: set `INPUTS = {...}` before executing this script:
  out_path         output JSON path (default: temp dir am-model-viewer/<title>.json)
  privacy          "private" (default, local page) or "public" (stripped + read-back check)
  option_root      optional top-level layer root name to export (reuses rhino_option_export)
  categories       optional list of leaf layer/category names to include
  category_map     optional dict mapping layer full path or leaf name -> category name
  max_elements     cap on exported elements (default 5000)
  max_triangles    cap on exported triangles (default 1500000)
  max_params       cap on params per element (default 40)
  deadline_seconds soft deadline in seconds; writes partial file with truncated=true (default 240)
  include_layers   bool; include optional top-level `layers` array (default False)
  rooms            optional list of room dicts to include as top-level `rooms`
  paths            optional list of path dicts to include as top-level `paths`
                   (issue #324; each path needs "kind" and "points" in feet).
                   Curves and points on "...::Car Paths::<kind>" layers export
                   as paths by themselves (issue #318); an unknown kind stops
                   the export and lists the valid names.
  simulation       optional simulation config dict, passed through as-is
  title            optional override for source.title (recommended for public exports)
  z_min            optional stray-object crop below Z (document units; None disables)
  max_radius       optional stray-object crop outside XY radius (document units; None disables)
  center_xy        optional [x, y] center for stray-object crop (default [0.0, 0.0])
  allow_fallback_mesh  bool; mesh Breps/Extrusions/SubDs via CreateFromBrep when no render mesh (default True)
"""

import importlib.util
import json
import math
import os
import tempfile
import time

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "

SCHEMA = "am-model-viewer/1"
MAX_ELEMENTS = 5000
MAX_TRIANGLES = 1500000
MAX_PARAMS = 40
DEADLINE_SECONDS = 240.0
PRIVACY_MODES = ("private", "public")

# Keys that must never survive into a "public" export (plan PR 2 item 7, #198/#324).
PUBLIC_FORBIDDEN_KEYS = frozenset({
    "user_text",
    "usertext",
    "user_strings",
    "userstrings",
    "notes",
    "named_views",
    "namedviews",
    "materials",
    "material",
    "material_name",
    "materialname",
    "layer_path",
    "layerpath",
    "full_path",
    "fullpath",
    "object_name",
    "objectname",
})

# Known Revit category names that unlock envelope peel / walk floor-wall snapping when a
# Rhino layer leaf matches them (case-insensitive).
REVIT_CATEGORIES = {
    "walls": "Walls",
    "floors": "Floors",
    "roofs": "Roofs",
    "doors": "Doors",
    "windows": "Windows",
    "columns": "Columns",
    "structural columns": "Structural Columns",
    "structural foundations": "Structural Foundations",
    "stairs": "Stairs",
    "ramps": "Ramps",
    "curtain walls": "Curtain Walls",
    "curtain panels": "Curtain Panels",
    "curtain wall mullions": "Curtain Wall Mullions",
    "topography": "Topography",
    "toposolid": "Toposolid",
    "furniture": "Furniture",
    "generic models": "Generic Models",
}

# Pure-Python unit conversion table to feet (mirrors Rhino.RhinoMath.UnitScale(..., Feet)).
UNIT_SCALE_TO_FEET = {
    "feet": 1.0,
    "ft": 1.0,
    "inches": 1.0 / 12.0,
    "in": 1.0 / 12.0,
    "millimeters": 1.0 / 304.8,
    "mm": 1.0 / 304.8,
    "centimeters": 1.0 / 30.48,
    "cm": 1.0 / 30.48,
    "meters": 1.0 / 0.3048,
    "m": 1.0 / 0.3048,
    "kilometers": 1000.0 / 0.3048,
    "km": 1000.0 / 0.3048,
    "yards": 3.0,
    "yd": 3.0,
    "miles": 5280.0,
    "mi": 5280.0,
    "microns": 1e-6 / 0.3048,
    "decimeters": 0.1 / 0.3048,
    "dekameters": 10.0 / 0.3048,
    "hectometers": 100.0 / 0.3048,
    "none": 1.0,
    "unset": 1.0,
}


# Site traffic (issue #318): curves and points on "...::Car Paths::<kind>"
# layers. The exporter writes each one as a path with kind and points in
# feet. A public export names the layer "Car Path - <kind>". The viewer
# never draws these paths; it drives on them.
CAR_PATH_KINDS = (
    "City Road", "Site Road", "Parking", "Drop-off", "EM Self-drive",
    "Ambulance", "Loading", "Parked", "Parked Truck", "Helipad",
)


class UnknownCarPathKindError(ValueError):
    """Raised when a Car Paths layer names a kind that is not on the list."""

    def __init__(self, unknown):
        self.unknown = unknown
        super(UnknownCarPathKindError, self).__init__(
            "Unknown Car Paths kind %r. Valid kinds: %s. "
            "Rename the layer or remove it, then export again."
            % (unknown, ", ".join(CAR_PATH_KINDS))
        )


def parse_car_path_layer(full_path):
    """Return the car path kind of a layer path, or None.

    A "...::Car Paths::<kind>" layer with a kind that is not on the list
    raises UnknownCarPathKindError. That check caught a new kind a designer
    added, so it stops the export instead of dropping the curve in silence.
    """
    parts = [part.strip() for part in str(full_path or "").split("::") if part.strip()]
    if "Car Paths" not in parts:
        return None
    at = len(parts) - 1 - parts[::-1].index("Car Paths")
    kind = parts[at + 1] if at + 1 < len(parts) else ""
    if kind not in CAR_PATH_KINDS:
        raise UnknownCarPathKindError(kind)
    return kind


def _point_xyz(point, unit_scale):
    if isinstance(point, (list, tuple)) and len(point) >= 2:
        z = point[2] if len(point) > 2 else 0.0
        return [round(float(point[0]) * unit_scale, 5),
                round(float(point[1]) * unit_scale, 5),
                round(float(z) * unit_scale, 5)]
    return [round(float(point.X) * unit_scale, 5),
            round(float(point.Y) * unit_scale, 5),
            round(float(point.Z) * unit_scale, 5)]


def _car_path_points(geom, unit_scale, depth=0):
    """Polyline or point coordinates of one car path object, in feet."""
    if geom is None or depth > 4:
        return []
    if isinstance(geom, dict):
        raw = geom.get("points") or ([geom["location"]] if "location" in geom else [])
        return [_point_xyz(point, unit_scale) for point in raw]
    location = getattr(geom, "Location", None)
    if location is not None and hasattr(location, "X"):
        return [_point_xyz(location, unit_scale)]
    for name in ("ToPolyline", "TryGetPolyline"):
        method = getattr(geom, name, None)
        if callable(method):
            try:
                result = method()
            except Exception:
                result = None
            if isinstance(result, tuple):  # TryGetPolyline: (ok, polyline)
                result = result[1] if len(result) > 1 and result[0] else None
            points = _car_path_points(result, unit_scale, depth + 1)
            if points:
                return points
    get_points = getattr(geom, "GetPoints", None)
    if callable(get_points):
        return [_point_xyz(point, unit_scale) for point in get_points()]
    raw_points = getattr(geom, "points", None) or getattr(geom, "Points", None)
    if raw_points:
        return [_point_xyz(point, unit_scale) for point in raw_points]
    if hasattr(geom, "Count") and hasattr(geom, "__getitem__"):
        return [_point_xyz(geom[i], unit_scale) for i in range(int(geom.Count))]
    try:
        return [_point_xyz(point, unit_scale) for point in geom]
    except TypeError:
        pass
    # A curve with no polyline form: sample it in its drawn direction.
    domain = getattr(geom, "Domain", None)
    point_at = getattr(geom, "PointAt", None)
    if domain is not None and callable(point_at):
        t0, t1 = float(domain.T0), float(domain.T1)
        return [_point_xyz(point_at(t0 + (t1 - t0) * i / 24.0), unit_scale)
                for i in range(25)]
    return []


def collect_car_paths(raw_layers, objects, layer_by_index, unit_scale):
    """Paths from Car Paths layers. Unknown kinds stop the export.

    Every Car Paths layer is checked, even an empty one. Hidden objects and
    objects on hidden layers do not export, the same as elements.
    """
    for layer in raw_layers:
        parse_car_path_layer(layer.get("full_path"))
    paths = []
    for obj in objects:
        if getattr(obj, "IsDeleted", False) or getattr(obj, "IsHidden", False):
            continue
        attrs = getattr(obj, "Attributes", None)
        layer_index = int(getattr(attrs, "LayerIndex", 0)) if attrs is not None else 0
        info = layer_by_index.get(layer_index)
        if info is None or not info.get("effective_visible", True):
            continue
        kind = parse_car_path_layer(info["full_path"])
        if kind is None:
            continue
        points = _car_path_points(getattr(obj, "Geometry", None), unit_scale)
        if not points:
            continue
        paths.append({
            "id": str(getattr(obj, "Id", "")),
            "kind": kind,
            "layer": info["full_path"],
            "points": points,
        })
    return paths


# Station points read back from the model (issue #324): point objects
# on a "...::Stations" layer, or "...::Stations::<team>", export as
# paths with kind "station". The object name is the station label.
# A designer moves the point, and the next publish uses the new place.
STATION_LAYER_NAMES = ("Stations", "Station Points")


def parse_station_layer(full_path):
    """Return the team name of a Stations layer, "" for no team, or None.

    "...::Stations" gives "". "...::Stations::<team>" gives the team.
    A layer that is not a Stations layer gives None.
    """
    parts = [part.strip() for part in str(full_path or "").split("::") if part.strip()]
    for name in STATION_LAYER_NAMES:
        if name in parts:
            at = len(parts) - 1 - parts[::-1].index(name)
            return parts[at + 1] if at + 1 < len(parts) else ""
    return None


def collect_station_paths(raw_layers, objects, layer_by_index, unit_scale):
    """Station point paths from Stations layers.

    Hidden objects and objects on hidden layers do not export, the
    same as elements. One point per object: the first geometry point.
    """
    paths = []
    for obj in objects:
        if getattr(obj, "IsDeleted", False) or getattr(obj, "IsHidden", False):
            continue
        attrs = getattr(obj, "Attributes", None)
        layer_index = int(getattr(attrs, "LayerIndex", 0)) if attrs is not None else 0
        info = layer_by_index.get(layer_index)
        if info is None or not info.get("effective_visible", True):
            continue
        team = parse_station_layer(info["full_path"])
        if team is None:
            continue
        points = _car_path_points(getattr(obj, "Geometry", None), unit_scale)
        if not points:
            continue
        name = str(getattr(attrs, "Name", "") or "").strip() if attrs is not None else ""
        entry = {
            "id": str(getattr(obj, "Id", "")),
            "kind": "station",
            "layer": info["full_path"],
            "points": [points[0]],
        }
        if name:
            entry["name"] = name
        if team:
            entry["team"] = team
        paths.append(entry)
    return paths


def stall_companion_paths(stalls, layer_path=None):
    """Stall rows in exporter shape, for a companion file (issue #318).

    The generator output becomes Parked paths on the same layer path. The
    designer Imports the companion file once; Rhino merges layers by full
    path. Nothing rewrites the designer file.
    """
    layer = layer_path or "Car Path - Parked"
    if "::" in layer and parse_car_path_layer(layer) != "Parked":
        raise ValueError("stall companion layer must be a Parked layer: %r" % layer)
    out = []
    for index, stall in enumerate(stalls or []):
        entry = {
            "id": "stall-%d" % index,
            "kind": "Parked",
            "layer": layer,
            "points": [list(stall["center"])],
        }
        if stall.get("heading") is not None:
            entry["heading"] = stall["heading"]
        if stall.get("corners"):
            entry["stall"] = [list(corner) for corner in stall["corners"]]
        out.append(entry)
    return out


class PublicExportViolationError(ValueError):
    """Raised when a public export fails read-back privacy verification."""

    def __init__(self, violations):
        self.violations = list(violations)
        summary = "; ".join(self.violations[:10])
        if len(self.violations) > 10:
            summary += " (+%d more)" % (len(self.violations) - 10)
        super(PublicExportViolationError, self).__init__(
            "Public export refused after read-back check: " + summary
        )


def _load_option_export_helpers():
    """Import visibility/color/stray helpers from rhino_option_export.py when available."""
    here = globals().get("__file__")
    if here:
        candidate = os.path.normpath(
            os.path.join(
                os.path.dirname(os.path.abspath(here)),
                "..",
                "..",
                "am-rhino-model-health",
                "scripts",
                "rhino_option_export.py",
            )
        )
        if os.path.isfile(candidate):
            try:
                spec = importlib.util.spec_from_file_location("_am_rhino_option_export", candidate)
                if spec is not None and spec.loader is not None:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    return (
                        mod.effective_layer_visibility,
                        mod.remap_near_black_color,
                        mod.filter_stray_objects,
                    )
            except Exception:
                pass

    def _effective_layer_visibility(layers):
        by_id = {}
        for lay in layers or []:
            lid = str(lay.get("id") if lay.get("id") is not None else lay.get("full_path") or lay.get("name"))
            by_id[lid] = lay
        memo = {}

        def is_vis(lid, seen=None):
            if lid in memo:
                return memo[lid]
            if seen is None:
                seen = set()
            if lid in seen:
                return False
            seen.add(lid)
            lay = by_id.get(lid)
            if lay is None or not bool(lay.get("visible", True)):
                memo[lid] = False
                return False
            pid = lay.get("parent_id")
            if pid is not None and str(pid) != "" and str(pid) in by_id:
                res = is_vis(str(pid), seen)
                memo[lid] = res
                return res
            memo[lid] = True
            return True

        return dict((lid, is_vis(lid)) for lid in by_id)

    def _remap_near_black_color(rgb, threshold=25, fallback=(200, 200, 200)):
        if not rgb or len(rgb) < 3:
            return list(fallback)
        r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
        if r <= threshold and g <= threshold and b <= threshold:
            return [int(fallback[0]), int(fallback[1]), int(fallback[2])]
        return [r, g, b]

    def _filter_stray_objects(objects, z_min=-100.0, center_xy=(0.0, 0.0), max_radius=1500.0):
        cx, cy = float(center_xy[0]), float(center_xy[1])
        kept = []
        dropped = []
        dropped_z = 0
        dropped_r = 0
        for obj in objects or []:
            bbox = obj.get("bbox")
            if not bbox or len(bbox) < 2:
                kept.append(obj)
                continue
            bmin, bmax = bbox[0], bbox[1]
            min_z = float(bmin[2])
            ox = 0.5 * (float(bmin[0]) + float(bmax[0]))
            oy = 0.5 * (float(bmin[1]) + float(bmax[1]))
            dist_xy = math.hypot(ox - cx, oy - cy)
            if z_min is not None and min_z < float(z_min):
                dropped_z += 1
                dropped.append({"id": obj.get("id"), "reason": "below_z_min", "min_z": round(min_z, 2)})
                continue
            if max_radius is not None and dist_xy > float(max_radius):
                dropped_r += 1
                dropped.append({"id": obj.get("id"), "reason": "outside_radius", "distance_xy": round(dist_xy, 2)})
                continue
            kept.append(obj)
        return {
            "kept": kept,
            "dropped": dropped,
            "dropped_below_z": dropped_z,
            "dropped_outside_radius": dropped_r,
        }

    return _effective_layer_visibility, _remap_near_black_color, _filter_stray_objects


effective_layer_visibility, remap_near_black_color, filter_stray_objects = _load_option_export_helpers()


def unit_scale_to_feet(unit_system):
    """Return scale factor that converts one Rhino document unit to decimal feet."""
    if unit_system is None:
        return 1.0
    name = getattr(unit_system, "name", None)
    text = str(name if name is not None else unit_system).strip()
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    key = text.lower()
    if key in UNIT_SCALE_TO_FEET:
        return UNIT_SCALE_TO_FEET[key]
    raise ValueError("Unsupported Rhino unit system: %s" % text)


def resolve_unit_scale(doc, rhino_module=None):
    """Resolve unit scale to feet via RhinoMath.UnitScale when available, else pure table."""
    unit_sys = getattr(doc, "ModelUnitSystem", None)
    if rhino_module is not None and unit_sys is not None:
        rmath = getattr(rhino_module, "RhinoMath", None)
        usys = getattr(rhino_module, "UnitSystem", None)
        if rmath is not None and usys is not None and hasattr(usys, "Feet"):
            try:
                scale = float(rmath.UnitScale(unit_sys, usys.Feet))
                if math.isfinite(scale) and scale > 0:
                    return scale
            except Exception:
                pass
    return unit_scale_to_feet(unit_sys)


def layer_leaf_name(full_path):
    """Return the leaf layer name from a Rhino '::'-delimited layer path."""
    parts = [p.strip() for p in str(full_path or "").split("::") if p.strip()]
    return parts[-1] if parts else "Default"


def layer_root_name(full_path):
    """Return the top-level root layer name from a Rhino layer path."""
    parts = [p.strip() for p in str(full_path or "").split("::") if p.strip()]
    return parts[0] if parts else ""


def resolve_category(full_path, category_map=None):
    """Map a Rhino layer path to a viewer category (leaf name by default, Revit names matched)."""
    leaf = layer_leaf_name(full_path)
    if category_map:
        if full_path in category_map:
            return str(category_map[full_path])
        if leaf in category_map:
            return str(category_map[leaf])
        low_full = str(full_path or "").lower()
        low_leaf = leaf.lower()
        for k, v in category_map.items():
            kl = str(k).lower()
            if kl == low_full or kl == low_leaf:
                return str(v)
    return REVIT_CATEGORIES.get(leaf.lower(), leaf)


def _matrix_from_transform(xform):
    """Normalize a Rhino Transform or 4x4 nested sequence to a 4x4 float list, or None."""
    if xform is None:
        return None
    if hasattr(xform, "M00") and hasattr(xform, "M33"):
        return [
            [float(xform.M00), float(xform.M01), float(xform.M02), float(xform.M03)],
            [float(xform.M10), float(xform.M11), float(xform.M12), float(xform.M13)],
            [float(xform.M20), float(xform.M21), float(xform.M22), float(xform.M23)],
            [float(xform.M30), float(xform.M31), float(xform.M32), float(xform.M33)],
        ]
    if isinstance(xform, (list, tuple)) and len(xform) == 4 and isinstance(xform[0], (list, tuple)):
        return [[float(c) for c in row] for row in xform]
    return None


def compose_transforms(parent_m, child_xform):
    """Return 4x4 matrix parent_m * child_m (either may be None)."""
    child_m = _matrix_from_transform(child_xform)
    if parent_m is None:
        return child_m
    if child_m is None:
        return parent_m
    out = [[0.0, 0.0, 0.0, 0.0] for _ in range(4)]
    for r in range(4):
        for c in range(4):
            out[r][c] = sum(parent_m[r][k] * child_m[k][c] for k in range(4))
    return out


def apply_matrix(m, x, y, z):
    """Apply a 4x4 affine matrix to (x, y, z)."""
    if m is None:
        return (float(x), float(y), float(z))
    nx = m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3]
    ny = m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3]
    nz = m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3]
    w = m[3][0] * x + m[3][1] * y + m[3][2] * z + m[3][3]
    if w not in (0.0, 1.0):
        nx, ny, nz = nx / w, ny / w, nz / w
    return (nx, ny, nz)


class MeshBuilder(object):
    """Accumulates deduplicated triangle meshes in feet."""

    def __init__(self, unit_scale=1.0):
        self.unit_scale = float(unit_scale)
        self.vertices = []
        self.indices = []
        self._lookup = {}

    def add_vertex(self, x, y, z, matrix=None):
        tx, ty, tz = apply_matrix(matrix, float(x), float(y), float(z))
        sx = round(tx * self.unit_scale, 5)
        sy = round(ty * self.unit_scale, 5)
        sz = round(tz * self.unit_scale, 5)
        key = (sx, sy, sz)
        idx = self._lookup.get(key)
        if idx is None:
            idx = len(self.vertices) // 3
            self._lookup[key] = idx
            self.vertices.extend(key)
        return idx

    def _add_triangle(self, ia, ib, ic):
        if ia == ib or ib == ic or ia == ic:
            return
        self.indices.extend((ia, ib, ic))

    def add_mesh(self, mesh, matrix=None):
        if mesh is None:
            return
        if isinstance(mesh, dict):
            raw_verts = mesh.get("vertices") or []
            raw_faces = mesh.get("faces") or []
            if raw_verts and isinstance(raw_verts[0], (int, float)):
                # Flat [x, y, z, ...] vertices + triangle indices
                pts = [
                    (raw_verts[i], raw_verts[i + 1], raw_verts[i + 2])
                    for i in range(0, len(raw_verts) - 2, 3)
                ]
                vmap = [self.add_vertex(p[0], p[1], p[2], matrix) for p in pts]
                raw_idx = mesh.get("indices") or []
                for i in range(0, len(raw_idx) - 2, 3):
                    a, b, c = int(raw_idx[i]), int(raw_idx[i + 1]), int(raw_idx[i + 2])
                    if 0 <= a < len(vmap) and 0 <= b < len(vmap) and 0 <= c < len(vmap):
                        self._add_triangle(vmap[a], vmap[b], vmap[c])
                return
            vmap = [self.add_vertex(p[0], p[1], p[2], matrix) for p in raw_verts]
            for f in raw_faces:
                if len(f) >= 3:
                    a, b, c = int(f[0]), int(f[1]), int(f[2])
                    if 0 <= a < len(vmap) and 0 <= b < len(vmap) and 0 <= c < len(vmap):
                        self._add_triangle(vmap[a], vmap[b], vmap[c])
                if len(f) >= 4 and int(f[3]) != int(f[2]):
                    a, c, d = int(f[0]), int(f[2]), int(f[3])
                    if 0 <= a < len(vmap) and 0 <= c < len(vmap) and 0 <= d < len(vmap):
                        self._add_triangle(vmap[a], vmap[c], vmap[d])
            return

        verts = getattr(mesh, "Vertices", None)
        faces = getattr(mesh, "Faces", None)
        if verts is None or faces is None:
            return
        vmap = []
        for v in verts:
            if hasattr(v, "X"):
                vmap.append(self.add_vertex(v.X, v.Y, v.Z, matrix))
            else:
                vmap.append(self.add_vertex(v[0], v[1], v[2], matrix))
        n = len(vmap)
        for f in faces:
            if hasattr(f, "A"):
                a, b, c = int(f.A), int(f.B), int(f.C)
                d = int(getattr(f, "D", c))
                is_quad = bool(getattr(f, "IsQuad", c != d))
            else:
                a, b, c = int(f[0]), int(f[1]), int(f[2])
                is_quad = len(f) >= 4 and int(f[3]) != c
                d = int(f[3]) if is_quad else c
            if 0 <= a < n and 0 <= b < n and 0 <= c < n:
                self._add_triangle(vmap[a], vmap[b], vmap[c])
            if is_quad and 0 <= a < n and 0 <= c < n and 0 <= d < n:
                self._add_triangle(vmap[a], vmap[c], vmap[d])

    def triangle_count(self):
        return len(self.indices) // 3


def _rgb_from_color(color):
    """Extract [r, g, b] ints (0..255) from a Rhino/System.Drawing.Color or sequence."""
    if color is None:
        return None
    if isinstance(color, (list, tuple)) and len(color) >= 3:
        return [int(color[0]), int(color[1]), int(color[2])]
    if hasattr(color, "R") and hasattr(color, "G") and hasattr(color, "B"):
        return [int(color.R), int(color.G), int(color.B)]
    if hasattr(color, "Red") and hasattr(color, "Green") and hasattr(color, "Blue"):
        return [int(color.Red), int(color.Green), int(color.Blue)]
    return None


def _get_user_strings(attrs):
    """Read Rhino object user text as a dict[str, str]."""
    out = {}
    if attrs is None:
        return out
    getter = getattr(attrs, "GetUserStrings", None)
    if callable(getter):
        raw = getter()
        if raw is None:
            return out
        if isinstance(raw, dict):
            for k, v in raw.items():
                if k is not None and v is not None:
                    out[str(k)] = str(v)
            return out
        keys = getattr(raw, "AllKeys", None)
        if keys is not None:
            for k in keys:
                val = raw.Get(k) if hasattr(raw, "Get") else raw[k]
                if k is not None and val is not None:
                    out[str(k)] = str(val)
            return out
        try:
            for k in raw:
                out[str(k)] = str(raw[k])
        except Exception:
            pass
    elif hasattr(attrs, "UserStrings") and isinstance(attrs.UserStrings, dict):
        for k, v in attrs.UserStrings.items():
            if k is not None and v is not None:
                out[str(k)] = str(v)
    return out


def _get_material_info(doc, obj, layer_info):
    """Return (material_name_or_empty, rgb_or_None) for private mode."""
    attrs = getattr(obj, "Attributes", None)
    mat = None
    mat_idx = getattr(attrs, "MaterialIndex", -1) if attrs is not None else -1
    materials = getattr(doc, "Materials", None)
    if materials is not None and isinstance(mat_idx, int) and mat_idx >= 0:
        try:
            mat = materials[mat_idx]
        except Exception:
            mat = None
    if mat is None and layer_info is not None:
        l_mat_idx = layer_info.get("render_material_index", -1)
        if materials is not None and isinstance(l_mat_idx, int) and l_mat_idx >= 0:
            try:
                mat = materials[l_mat_idx]
            except Exception:
                mat = None
    mat_name = ""
    rgb = None
    if mat is not None:
        mat_name = str(getattr(mat, "Name", "") or "").strip()
        rgb = _rgb_from_color(getattr(mat, "DiffuseColor", None))
    if rgb is None and layer_info is not None and layer_info.get("color") is not None:
        rgb = remap_near_black_color(layer_info["color"])
    elif rgb is not None:
        rgb = remap_near_black_color(rgb)
    return mat_name, rgb


def _mesh_from_brep(brep, rhino_module=None):
    """Convert a Brep to a list of Rhino meshes via Mesh.CreateFromBrep."""
    if brep is None:
        return []
    if rhino_module is not None:
        geom_mod = getattr(rhino_module, "Geometry", None)
        mesh_cls = getattr(geom_mod, "Mesh", None) if geom_mod is not None else None
        mp_cls = getattr(geom_mod, "MeshingParameters", None) if geom_mod is not None else None
        if mesh_cls is not None and hasattr(mesh_cls, "CreateFromBrep"):
            mp = getattr(mp_cls, "Default", None) if mp_cls is not None else None
            if callable(mp):
                mp = mp()
            try:
                res = mesh_cls.CreateFromBrep(brep, mp)
                return list(res) if res else []
            except Exception:
                return []
    creator = getattr(brep, "CreateMeshes", None) or getattr(brep, "to_meshes", None)
    if callable(creator):
        res = creator()
        return list(res) if res else []
    return []


def _extract_meshes(obj, builder, rhino_module=None, matrix=None,
                    allow_fallback_mesh=True, depth=0, max_depth=16):
    """Walk one Rhino object (Mesh, Brep, Extrusion, SubD, or InstanceObject) into builder."""
    if obj is None or depth > max_depth:
        return False

    # Block instance: walk definition objects with composed instance transform.
    idef = getattr(obj, "InstanceDefinition", None)
    if idef is not None and hasattr(obj, "InstanceXform"):
        child_matrix = compose_transforms(matrix, obj.InstanceXform)
        get_objs = getattr(idef, "GetObjects", None)
        children = list(get_objs()) if callable(get_objs) else []
        any_added = False
        for child in children:
            if _extract_meshes(
                child,
                builder,
                rhino_module=rhino_module,
                matrix=child_matrix,
                allow_fallback_mesh=allow_fallback_mesh,
                depth=depth + 1,
                max_depth=max_depth,
            ):
                any_added = True
        return any_added

    geom = getattr(obj, "Geometry", None)
    if geom is None:
        return False

    # Direct mesh geometry.
    if (isinstance(geom, dict) and ("vertices" in geom)) or (
        hasattr(geom, "Vertices") and hasattr(geom, "Faces")
    ):
        before = builder.triangle_count()
        builder.add_mesh(geom, matrix)
        return builder.triangle_count() > before

    # Try saved render meshes first.
    render_type = None
    if rhino_module is not None:
        geom_mod = getattr(rhino_module, "Geometry", None)
        mesh_type = getattr(geom_mod, "MeshType", None) if geom_mod is not None else None
        render_type = getattr(mesh_type, "Render", None) if mesh_type is not None else None

    render_meshes = []
    for owner in (obj, geom):
        gm = getattr(owner, "GetMeshes", None)
        if callable(gm):
            try:
                got = gm(render_type) if render_type is not None else gm()
            except TypeError:
                got = gm()
            if got:
                render_meshes = [m for m in got if m is not None]
                if render_meshes:
                    break

    if render_meshes:
        before = builder.triangle_count()
        for m in render_meshes:
            builder.add_mesh(m, matrix)
        return builder.triangle_count() > before

    if not allow_fallback_mesh:
        return False

    # Brep directly, or Extrusion / SubD converted via ToBrep().
    brep = None
    to_brep = getattr(geom, "ToBrep", None)
    if callable(to_brep):
        try:
            brep = to_brep()
        except TypeError:
            try:
                brep = to_brep(True)
            except Exception:
                brep = None
    elif hasattr(geom, "Faces") or hasattr(geom, "CreateMeshes") or hasattr(geom, "to_meshes"):
        brep = geom

    if brep is None:
        return False

    meshes = _mesh_from_brep(brep, rhino_module=rhino_module)
    if not meshes:
        return False
    before = builder.triangle_count()
    for m in meshes:
        builder.add_mesh(m, matrix)
    return builder.triangle_count() > before


def _object_bbox(obj):
    """Return [[minx, miny, minz], [maxx, maxy, maxz]] in document units, or None."""
    geom = getattr(obj, "Geometry", None)
    if geom is None:
        return None
    get_bb = getattr(geom, "GetBoundingBox", None)
    if not callable(get_bb):
        return None
    try:
        bb = get_bb(True)
    except TypeError:
        bb = get_bb()
    if bb is None or (hasattr(bb, "IsValid") and not bb.IsValid):
        return None
    bmin = getattr(bb, "Min", None)
    bmax = getattr(bb, "Max", None)
    if bmin is not None and bmax is not None:
        return [[float(bmin.X), float(bmin.Y), float(bmin.Z)], [float(bmax.X), float(bmax.Y), float(bmax.Z)]]
    return None


def _read_layers(doc):
    """Extract active layer metadata and parent-aware visibility map."""
    raw_layers = []
    by_index = {}
    for lay in getattr(doc, "Layers", []) or []:
        if getattr(lay, "IsDeleted", False):
            continue
        lid = str(getattr(lay, "Id", getattr(lay, "Index", "")))
        pid = getattr(lay, "ParentLayerId", None)
        pid_str = str(pid) if pid is not None else ""
        if pid_str in ("", "00000000-0000-0000-0000-000000000000"):
            pid_str = None
        full_path = str(getattr(lay, "FullPath", None) or getattr(lay, "Name", "") or "Default")
        rgb = _rgb_from_color(getattr(lay, "Color", None))
        entry = {
            "id": lid,
            "index": int(getattr(lay, "Index", len(raw_layers))),
            "name": layer_leaf_name(full_path),
            "full_path": full_path,
            "parent_id": pid_str,
            "visible": bool(getattr(lay, "IsVisible", True)),
            "color": rgb,
            "render_material_index": int(getattr(lay, "RenderMaterialIndex", -1)),
        }
        raw_layers.append(entry)
        by_index[entry["index"]] = entry

    vis_map = effective_layer_visibility(raw_layers)
    for entry in raw_layers:
        entry["effective_visible"] = bool(vis_map.get(entry["id"], False))
    return raw_layers, by_index


def _collect_doc_private_tokens(doc, raw_layers, objects):
    """Collect raw private strings from the source document for public read-back checks."""
    tokens = set()
    doc_notes = getattr(doc, "Notes", None)
    if isinstance(doc_notes, str) and doc_notes.strip():
        tokens.add(doc_notes.strip())

    named_views = getattr(doc, "NamedViews", None)
    if named_views is not None:
        for nv in named_views:
            n = str(getattr(nv, "Name", "") or "").strip()
            if n:
                tokens.add(n)

    materials = getattr(doc, "Materials", None)
    if materials is not None:
        for mat in materials:
            n = str(getattr(mat, "Name", "") or "").strip()
            if n:
                tokens.add(n)

    for lay in raw_layers:
        fp = lay.get("full_path") or ""
        if "::" in fp:
            tokens.add(fp)

    for obj in objects:
        attrs = getattr(obj, "Attributes", None)
        oname = str(getattr(attrs, "Name", "") or "").strip() if attrs is not None else ""
        if oname:
            tokens.add(oname)
        for k, v in _get_user_strings(attrs).items():
            if k.strip():
                tokens.add(k.strip())
            if v.strip():
                tokens.add(v.strip())
    return tokens


def _scan_forbidden_keys(node, path, violations):
    if isinstance(node, dict):
        for k, v in node.items():
            kl = str(k).lower()
            cur = "%s.%s" % (path, k) if path else str(k)
            if kl in PUBLIC_FORBIDDEN_KEYS:
                violations.append("forbidden private key '%s'" % cur)
            _scan_forbidden_keys(v, cur, violations)
    elif isinstance(node, list):
        for i, item in enumerate(node):
            _scan_forbidden_keys(item, "%s[%d]" % (path, i), violations)


def verify_public_export(data_or_path, forbidden_tokens=None, allowed_tokens=None):
    """Verify a public export contains zero private user text, object names, materials, notes, or paths.

    Accepts a file path (read back from disk) or a parsed dict.
    Raises PublicExportViolationError if any private data survives.
    """
    if isinstance(data_or_path, (str, os.PathLike)):
        with open(str(data_or_path), "r", encoding="utf-8") as fh:
            raw_text = fh.read()
        data = json.loads(raw_text)
    elif isinstance(data_or_path, dict):
        data = data_or_path
        raw_text = json.dumps(data, ensure_ascii=False)
    else:
        raise PublicExportViolationError(["invalid public export input"])

    violations = []
    if not isinstance(data, dict):
        raise PublicExportViolationError(["export root is not a JSON object"])

    _scan_forbidden_keys(data, "", violations)

    annotations = data.get("annotations") or []
    if annotations:
        violations.append("public export must not contain annotations/notes (%d found)" % len(annotations))

    for idx, el in enumerate(data.get("elements") or []):
        if not isinstance(el, dict):
            violations.append("elements[%d] is not an object" % idx)
            continue
        cat = str(el.get("category") or "")
        if "::" in cat:
            violations.append("elements[%d].category contains full layer path '%s'" % (idx, cat))
        el_layer = str(el.get("layer") or "")
        if "::" in el_layer:
            violations.append("elements[%d].layer contains full layer path '%s'" % (idx, el_layer))
        for field_name in ("name", "family", "type"):
            val = el.get(field_name)
            if val:
                violations.append("elements[%d].%s must be empty in public mode" % (idx, field_name))
        params = el.get("params")
        if params:
            violations.append("elements[%d].params must be empty in public mode" % idx)

    for idx, path in enumerate(data.get("paths") or []):
        if isinstance(path, dict):
            for field_name in ("name", "layer"):
                val = str(path.get(field_name) or "")
                if "::" in val:
                    violations.append("paths[%d].%s contains full layer path '%s'" % (idx, field_name, val))

    for idx, lay in enumerate(data.get("layers") or []):
        if isinstance(lay, dict):
            lname = str(lay.get("name") or "")
            if "::" in lname:
                violations.append("layers[%d].name contains full layer path '%s'" % (idx, lname))

    if forbidden_tokens:
        raw_lower = raw_text.lower()
        allowed_lower = set(str(a).strip().lower() for a in (allowed_tokens or []) if a and str(a).strip())
        for tok in sorted(set(str(t).strip() for t in forbidden_tokens if t and str(t).strip())):
            if tok.lower() in allowed_lower:
                continue
            if tok in raw_text or (len(tok) >= 4 and tok.lower() in raw_lower):
                violations.append("raw private text leaked into public export")
                break

    if violations:
        raise PublicExportViolationError(violations)
    return True


def _build_private_params(full_path, obj_name, mat_name, user_strings, max_params):
    """Assemble capped params dict for private exports."""
    out = {}

    def put(k, v):
        if len(out) >= max_params:
            return
        if v is None or v == "":
            return
        out[str(k)] = v

    put("Layer Path", full_path)
    put("Object Name", obj_name)
    put("Material", mat_name)
    for k in sorted(user_strings.keys()):
        if len(out) >= max_params:
            break
        put(k, user_strings[k])
    return out


def _enumerate_doc_objects(doc, rhino_module=None):
    """Read all objects in the Rhino document (read-only)."""
    objs_table = getattr(doc, "Objects", None)
    if objs_table is None:
        return []
    get_list = getattr(objs_table, "GetObjectList", None)
    if callable(get_list):
        if rhino_module is not None:
            doc_mod = getattr(rhino_module, "DocObjects", None)
            settings_cls = getattr(doc_mod, "ObjectEnumeratorSettings", None) if doc_mod is not None else None
            if settings_cls is not None:
                settings = settings_cls()
                settings.HiddenObjects = True
                settings.LockedObjects = True
                return list(get_list(settings))
        try:
            return list(get_list(None))
        except TypeError:
            return list(get_list())
    return list(objs_table)


def _active_view_name(doc):
    views = getattr(doc, "Views", None)
    active = getattr(views, "ActiveView", None) if views is not None else None
    vp = getattr(active, "ActiveViewport", None) if active is not None else None
    name = getattr(vp, "Name", None) if vp is not None else None
    return str(name) if name else "Perspective"


def build_rhino_export(
    doc,
    privacy="private",
    option_root=None,
    categories=None,
    category_map=None,
    max_elements=MAX_ELEMENTS,
    max_triangles=MAX_TRIANGLES,
    max_params=MAX_PARAMS,
    deadline_seconds=DEADLINE_SECONDS,
    include_layers=False,
    rooms=None,
    paths=None,
    simulation=None,
    title=None,
    z_min=None,
    max_radius=None,
    center_xy=(0.0, 0.0),
    allow_fallback_mesh=True,
    rhino_module=None,
    clock=None,
):
    """Build an am-model-viewer/1 JSON dict from a Rhino document (or stub doc).

    Returns (data_dict, summary_dict, private_tokens_set).
    """
    privacy_mode = str(privacy or "private").strip().lower()
    if privacy_mode not in PRIVACY_MODES:
        raise ValueError("privacy must be 'private' or 'public', got %r" % privacy)

    now_fn = clock if callable(clock) else time.monotonic
    start_t = float(now_fn())

    unit_scale = resolve_unit_scale(doc, rhino_module=rhino_module)
    raw_layers, layer_by_index = _read_layers(doc)
    all_objects = _enumerate_doc_objects(doc, rhino_module=rhino_module)
    private_tokens = _collect_doc_private_tokens(doc, raw_layers, all_objects)

    wanted_cats = set(str(c).lower() for c in (categories or []) if c)
    skipped = {
        "hidden": 0,
        "filtered": 0,
        "stray": 0,
        "no_geometry": 0,
        "errors": 0,
        "over_element_cap": 0,
        "over_triangle_cap": 0,
        "deadline": 0,
    }

    # Optional stray-object crop reusing rhino_option_export.filter_stray_objects.
    stray_ids = set()
    if z_min is not None or max_radius is not None:
        bbox_records = []
        for obj in all_objects:
            bb = _object_bbox(obj)
            if bb is not None:
                bbox_records.append({"id": str(getattr(obj, "Id", "")), "bbox": bb})
        crop = filter_stray_objects(
            bbox_records,
            z_min=z_min if z_min is not None else -1e18,
            center_xy=center_xy,
            max_radius=max_radius,
        )
        stray_ids = set(str(d["id"]) for d in crop.get("dropped") or [])

    # Car Paths curves and points become paths, never elements. An unknown
    # kind stops the export here, before any file is written.
    car_paths = collect_car_paths(raw_layers, all_objects, layer_by_index, unit_scale)
    station_paths = collect_station_paths(
        raw_layers, all_objects, layer_by_index, unit_scale)

    elements = []
    seen_ids = set()
    triangles = 0
    truncated = False
    exported_layer_indices = set()

    for idx, obj in enumerate(all_objects):
        if deadline_seconds is not None and (float(now_fn()) - start_t) >= float(deadline_seconds):
            skipped["deadline"] += len(all_objects) - idx
            truncated = True
            break

        if getattr(obj, "IsDeleted", False) or getattr(obj, "IsHidden", False):
            skipped["hidden"] += 1
            continue

        attrs = getattr(obj, "Attributes", None)
        l_idx = int(getattr(attrs, "LayerIndex", 0)) if attrs is not None else 0
        linfo = layer_by_index.get(l_idx)
        if linfo is not None and not linfo.get("effective_visible", True):
            skipped["hidden"] += 1
            continue

        full_path = linfo["full_path"] if linfo is not None else "Default"
        if parse_car_path_layer(full_path) is not None:
            continue  # a car path: the viewer drives on it, never draws it
        if parse_station_layer(full_path) is not None:
            continue  # a station point: the simulation reads it back
        if option_root and layer_root_name(full_path) != str(option_root):
            skipped["filtered"] += 1
            continue

        category = resolve_category(full_path, category_map=category_map)
        if wanted_cats and category.lower() not in wanted_cats:
            skipped["filtered"] += 1
            continue

        obj_id = str(getattr(obj, "Id", ""))
        if not obj_id or obj_id.lower() in seen_ids:
            skipped["errors"] += 1
            continue

        if obj_id in stray_ids:
            skipped["stray"] += 1
            continue

        if len(elements) >= int(max_elements):
            skipped["over_element_cap"] += 1
            continue

        try:
            builder = MeshBuilder(unit_scale=unit_scale)
            _extract_meshes(
                obj,
                builder,
                rhino_module=rhino_module,
                matrix=None,
                allow_fallback_mesh=allow_fallback_mesh,
            )
            tri_count = builder.triangle_count()
            if tri_count == 0:
                skipped["no_geometry"] += 1
                continue
            if triangles + tri_count > int(max_triangles):
                skipped["over_triangle_cap"] += 1
                continue

            if privacy_mode == "public":
                entry = {
                    "id": obj_id,
                    "category": layer_leaf_name(category),
                    "layer": layer_leaf_name(full_path),
                    "name": "",
                    "family": "",
                    "type": "",
                    "level": "",
                    "params": {},
                    "mesh": {"vertices": builder.vertices, "indices": builder.indices},
                }
            else:
                obj_name = str(getattr(attrs, "Name", "") or "").strip() if attrs is not None else ""
                mat_name, rgb = _get_material_info(doc, obj, linfo)
                user_strings = _get_user_strings(attrs)
                idef = getattr(obj, "InstanceDefinition", None)
                family = str(getattr(idef, "Name", "") or "") if idef is not None else ""
                obj_type = str(getattr(obj, "ObjectType", "") or "")
                if "." in obj_type:
                    obj_type = obj_type.rsplit(".", 1)[-1]
                entry = {
                    "id": obj_id,
                    "category": category,
                    "layer": full_path,
                    "name": obj_name,
                    "family": family,
                    "type": obj_type,
                    "level": "",
                    "params": _build_private_params(
                        full_path, obj_name, mat_name, user_strings, int(max_params)
                    ),
                    "mesh": {"vertices": builder.vertices, "indices": builder.indices},
                }
                if rgb is not None:
                    entry["color"] = rgb

            elements.append(entry)
            seen_ids.add(obj_id.lower())
            triangles += tri_count
            if linfo is not None:
                exported_layer_indices.add(linfo["index"])
        except Exception:
            skipped["errors"] += 1

    if privacy_mode == "public":
        src_title = str(title).strip() if title else "Model"
        src_view = "3D View"
        annotations = []
    else:
        raw_doc_name = str(getattr(doc, "Name", "") or "").strip()
        src_title = str(title).strip() if title else (raw_doc_name or "Rhino model")
        src_view = _active_view_name(doc)
        annotations = [{"text": "Origin", "position": [0, 0, 0]}]

    data = {
        "schema": SCHEMA,
        "units": "ft",
        "source": {
            "title": src_title,
            "view": src_view,
            "generator": "export_rhino_json.py",
            "app": "rhino",
        },
        "elements": elements,
        "annotations": annotations,
    }
    if truncated:
        data["truncated"] = True

    if include_layers:
        if privacy_mode == "public":
            leaf_names = sorted(
                set(
                    layer_leaf_name(linfo["name"])
                    for linfo in raw_layers
                    if linfo["index"] in exported_layer_indices
                )
            )
            data["layers"] = [{"name": n} for n in leaf_names]
        else:
            data["layers"] = [
                {
                    "id": linfo["id"],
                    "name": linfo["name"],
                    "full_path": linfo["full_path"],
                    "visible": bool(linfo["effective_visible"]),
                    "color": remap_near_black_color(linfo["color"]) if linfo["color"] else None,
                }
                for linfo in raw_layers
                if linfo["index"] in exported_layer_indices
            ]

    if rooms is not None:
        data["rooms"] = list(rooms)

    all_paths = car_paths + station_paths + list(paths or [])
    if all_paths:
        if privacy_mode == "public":
            # Keep the route, drop the words: a public path keeps id, kind,
            # points and closed, and a leaf layer name only. A car path
            # keeps its public layer name and its numeric heading and stall.
            clean_paths = []
            for path in all_paths:
                if not isinstance(path, dict):
                    continue
                clean = {k: path[k] for k in
                         ("id", "kind", "points", "closed", "heading", "stall")
                         if k in path}
                if path.get("kind") in CAR_PATH_KINDS:
                    clean["layer"] = "Car Path - " + str(path["kind"])
                elif path.get("kind") == "station":
                    # Keep the point, drop the words: no name, no team.
                    clean["layer"] = "Stations"
                elif path.get("layer"):
                    clean["layer"] = layer_leaf_name(str(path["layer"]))
                clean_paths.append(clean)
            data["paths"] = clean_paths
        else:
            data["paths"] = all_paths

    if simulation is not None:
        data["simulation"] = dict(simulation)

    summary = {
        "status": "ok",
        "app": "rhino",
        "privacy": privacy_mode,
        "elements": len(elements),
        "layered": sum(1 for el in elements if el.get("layer")),
        "paths": len(data.get("paths") or []),
        "car_paths": len(car_paths),
        "station_paths": len(station_paths),
        "triangles": triangles,
        "truncated": truncated,
        "unit_scale_to_feet": round(unit_scale, 8),
        "skipped": skipped,
    }
    return data, summary, private_tokens


def _default_output_path(doc, privacy="private", title=None):
    folder = os.path.join(tempfile.gettempdir(), "am-model-viewer")
    if not os.path.isdir(folder):
        os.makedirs(folder)
    if privacy == "public":
        raw_name = str(title or "rhino-public").strip()
    else:
        raw_name = str(title or getattr(doc, "Name", "") or "rhino-model").strip()
    if raw_name.lower().endswith(".3dm"):
        raw_name = raw_name[:-4]
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in raw_name).strip() or "rhino-model"
    return os.path.join(folder, safe + ".json")


def export_rhino_doc(doc, out_path=None, privacy="private", **kwargs):
    """Export a Rhino document to JSON on disk and verify public exports on read-back."""
    data, summary, private_tokens = build_rhino_export(doc, privacy=privacy, **kwargs)
    path = out_path or _default_output_path(doc, privacy=privacy, title=kwargs.get("title"))
    parent = os.path.dirname(os.path.abspath(path))
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)

    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)

    if str(privacy).strip().lower() == "public":
        raw_layers, _ = _read_layers(doc)
        allowed = set(layer_leaf_name(l["name"]) for l in raw_layers)
        allowed.update(REVIT_CATEGORIES.values())
        if kwargs.get("category_map"):
            allowed.update(str(v) for v in kwargs["category_map"].values())
        for path_entry in kwargs.get("paths") or []:
            if isinstance(path_entry, dict) and path_entry.get("kind"):
                allowed.add(str(path_entry["kind"]))
        allowed.update(CAR_PATH_KINDS)
        allowed.update("Car Path - " + kind for kind in CAR_PATH_KINDS)
        try:
            verify_public_export(path, forbidden_tokens=private_tokens, allowed_tokens=allowed)
        except PublicExportViolationError:
            try:
                os.unlink(path)
            except OSError:
                pass
            raise

    summary["path"] = path
    return summary


def main(doc):
    import Rhino  # imported only when running inside Rhino

    return export_rhino_doc(
        doc,
        out_path=INPUTS.get("out_path"),
        privacy=INPUTS.get("privacy", "private"),
        option_root=INPUTS.get("option_root"),
        categories=INPUTS.get("categories"),
        category_map=INPUTS.get("category_map"),
        max_elements=int(INPUTS.get("max_elements", MAX_ELEMENTS)),
        max_triangles=int(INPUTS.get("max_triangles", MAX_TRIANGLES)),
        max_params=int(INPUTS.get("max_params", MAX_PARAMS)),
        deadline_seconds=float(INPUTS.get("deadline_seconds", DEADLINE_SECONDS)),
        include_layers=bool(INPUTS.get("include_layers", False)),
        rooms=INPUTS.get("rooms"),
        paths=INPUTS.get("paths"),
        simulation=INPUTS.get("simulation"),
        title=INPUTS.get("title"),
        z_min=INPUTS.get("z_min"),
        max_radius=INPUTS.get("max_radius"),
        center_xy=INPUTS.get("center_xy", (0.0, 0.0)),
        allow_fallback_mesh=bool(INPUTS.get("allow_fallback_mesh", True)),
        rhino_module=Rhino,
    )


if "__rhino_doc__" in globals() and os.environ.get("AM_EXPORT_SKIP_RUN") != "1":
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))
    except Exception as ex:
        import traceback
        print(RESULT_PREFIX + json.dumps({
            "status": "error",
            "error": "%s: %s" % (type(ex).__name__, ex),
            "traceback": traceback.format_exc(),
        }))
