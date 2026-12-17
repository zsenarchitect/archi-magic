#!/usr/bin/env python3
"""Build a simple architectural model in Blender from a JSON spec, headless.

Two layers, on purpose:

1. Pure Python (standard library only, no Blender): validate the spec,
   expand it into a flat list of primitives (boxes, cylinders, roof
   meshes), generate the bpy script as text, find the Blender program,
   and read exported .glb/.gltf/.obj files back to verify them.
2. Blender itself: the generated script runs inside Blender with
   ``blender --background --factory-startup --python <script> -- <job>``
   and does the modeling and the export. A second generated script
   inspects .blend/.fbx files, which plain Python cannot read.

This script never overwrites a file. Every output (model, generated
script, report) is refused when it already exists. Exports are staged
in a temporary folder, verified there, and only then moved into place.

Units are metres everywhere. Blender works in metres by default.

Usage:
    python blender_model.py plan    --spec model.json
    python blender_model.py build   --spec model.json --out model.glb
                                    [--out model.blend] [--report report.json]
    python blender_model.py build   --spec model.json --out model.glb
                                    --dry-run --script-out build_model.py
    python blender_model.py inspect --file model.obj [--report report.json]

Exit codes: 0 done, 2 bad spec or bad arguments, 3 output file exists,
4 Blender not found, 5 Blender run or verification failed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile

SPEC_KEYS = {"name", "materials", "objects"}
MATERIAL_KEYS = {"base_color", "roughness", "metallic", "alpha"}
OBJECT_KEYS = {
    "box": {"name", "kind", "location", "size", "rotation_z_deg", "material"},
    "massing": {"name", "kind", "location", "size", "rotation_z_deg", "material"},
    "slab": {"name", "kind", "location", "size", "rotation_z_deg", "material"},
    "wall": {"name", "kind", "from", "to", "height", "thickness",
             "openings", "material"},
    "roof": {"name", "kind", "location", "size", "height", "roof_type",
             "ridge_axis", "rotation_z_deg", "material"},
    "column": {"name", "kind", "location", "radius", "height", "material"},
    "terrain": {"name", "kind", "origin", "cell_size", "heights",
                "z_offset", "material"},
}
OPENING_KEYS = {"offset", "width", "height", "sill"}
EXPORT_FORMATS = {".blend": "blend", ".glb": "glb", ".gltf": "gltf",
                  ".fbx": "fbx", ".obj": "obj"}
MAX_OBJECTS = 500
MAX_TERRAIN_DIM = 257  # grid points per side; 257 x 257 is 65k vertices
MAX_NAME = 60  # Blender cuts names at 63 bytes; stay under it.
VERIFY_TOL = 0.02  # metres, plus 1 percent of the size


class SpecError(ValueError):
    """A named spec problem, for example ``objects[0].size``."""


class ExistsError_(Exception):
    """An output file already exists; this skill never overwrites."""


class BlenderNotFound(Exception):
    """No Blender program was found on this computer."""


class RunError(Exception):
    """The Blender run or the read-back verification failed."""


def fail(message):
    raise SpecError(message)


def _number(value, path, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        fail(path + ": give a number.")
    if not math.isfinite(value) or value < low or value > high:
        fail(path + ": give a number from " + str(low) + " to "
             + str(high) + ".")
    return float(value)


def _vec(value, path, count, low, high):
    if not isinstance(value, list) or len(value) != count:
        fail(path + ": give a list of " + str(count) + " numbers.")
    return [_number(item, path + "[" + str(i) + "]", low, high)
            for i, item in enumerate(value)]


def _check_keys(obj, allowed, path):
    if not isinstance(obj, dict):
        fail(path + ": give an object.")
    for key in sorted(obj):
        if key not in allowed:
            fail(path + "." + key + ": unknown key. Allowed keys: "
                 + ", ".join(sorted(allowed)) + ".")


def _name(value, path):
    if not isinstance(value, str) or not value.strip():
        fail(path + ": give a name (text, not empty).")
    if len(value) > MAX_NAME:
        fail(path + ": keep the name at " + str(MAX_NAME)
             + " characters or less.")
    if any(ord(ch) < 32 for ch in value):
        fail(path + ": the name must not hold control characters.")
    return value


# ---------------------------------------------------------------- spec check

def validate_spec(spec):
    """Check the whole spec. Return a cleaned copy with defaults filled."""
    _check_keys(spec, SPEC_KEYS, "spec")
    out = {"name": "Model", "materials": {}, "objects": []}
    if "name" in spec:
        out["name"] = _name(spec["name"], "name")

    materials = spec.get("materials", {})
    if not isinstance(materials, dict):
        fail("materials: give an object of name to material.")
    for mat_name in sorted(materials):
        _name(mat_name, "materials key")
        mat = materials[mat_name]
        path = "materials." + mat_name
        _check_keys(mat, MATERIAL_KEYS, path)
        color = mat.get("base_color", [0.8, 0.8, 0.8])
        if not isinstance(color, list) or len(color) not in (3, 4):
            fail(path + ".base_color: give [red, green, blue] or "
                 "[red, green, blue, alpha], each from 0 to 1.")
        color = [_number(c, path + ".base_color[" + str(i) + "]", 0, 1)
                 for i, c in enumerate(color)]
        alpha = _number(mat.get("alpha", color[3] if len(color) == 4 else 1.0),
                        path + ".alpha", 0, 1)
        out["materials"][mat_name] = {
            "base_color": color[:3] + [alpha],
            "roughness": _number(mat.get("roughness", 0.8),
                                 path + ".roughness", 0, 1),
            "metallic": _number(mat.get("metallic", 0.0),
                                path + ".metallic", 0, 1),
            "alpha": alpha,
        }

    objects = spec.get("objects")
    if not isinstance(objects, list) or not objects:
        fail("objects: give a list with at least one object.")
    if len(objects) > MAX_OBJECTS:
        fail("objects: give at most " + str(MAX_OBJECTS) + " objects.")
    seen = set()
    for i, obj in enumerate(objects):
        path = "objects[" + str(i) + "]"
        if not isinstance(obj, dict):
            fail(path + ": give an object.")
        kind = obj.get("kind")
        if kind not in OBJECT_KEYS:
            fail(path + ".kind: give one of "
                 + ", ".join(sorted(OBJECT_KEYS)) + ".")
        _check_keys(obj, OBJECT_KEYS[kind], path)
        name = _name(obj.get("name"), path + ".name")
        if name in seen:
            fail(path + ".name: the name '" + name + "' is used twice.")
        seen.add(name)
        clean = {"name": name, "kind": kind}
        material = obj.get("material")
        if material is not None:
            if material not in out["materials"]:
                fail(path + ".material: no material named '"
                     + str(material) + "'. Define it under materials.")
            clean["material"] = material
        if kind in ("box", "massing", "slab"):
            clean["location"] = _vec(obj.get("location"), path + ".location",
                                     3, -10000, 10000)
            clean["size"] = _vec(obj.get("size"), path + ".size",
                                 3, 0.001, 1000)
            clean["rotation_z_deg"] = _number(
                obj.get("rotation_z_deg", 0), path + ".rotation_z_deg",
                -360, 360)
        elif kind == "column":
            clean["location"] = _vec(obj.get("location"), path + ".location",
                                     3, -10000, 10000)
            clean["radius"] = _number(obj.get("radius"), path + ".radius",
                                      0.001, 100)
            clean["height"] = _number(obj.get("height"), path + ".height",
                                      0.001, 1000)
        elif kind == "wall":
            clean["from"] = _vec(obj.get("from"), path + ".from",
                                 3, -10000, 10000)
            clean["to"] = _vec(obj.get("to"), path + ".to", 3, -10000, 10000)
            dx = clean["to"][0] - clean["from"][0]
            dy = clean["to"][1] - clean["from"][1]
            length = math.hypot(dx, dy)
            if length < 0.01:
                fail(path + ": the wall is shorter than 0.01 m. "
                     "Move 'from' and 'to' apart.")
            if abs(clean["to"][2] - clean["from"][2]) > 1e-9:
                fail(path + ": 'from' and 'to' must sit at the same height. "
                     "Sloped walls are not supported.")
            clean["height"] = _number(obj.get("height"), path + ".height",
                                      0.001, 1000)
            clean["thickness"] = _number(obj.get("thickness"),
                                         path + ".thickness", 0.001, 10)
            openings = obj.get("openings", [])
            if not isinstance(openings, list):
                fail(path + ".openings: give a list.")
            clean_openings = []
            for j, opening in enumerate(openings):
                opath = path + ".openings[" + str(j) + "]"
                _check_keys(opening, OPENING_KEYS, opath)
                item = {
                    "offset": _number(opening.get("offset"),
                                      opath + ".offset", 0, 10000),
                    "width": _number(opening.get("width"),
                                     opath + ".width", 0.001, 1000),
                    "height": _number(opening.get("height"),
                                      opath + ".height", 0.001, 1000),
                    "sill": _number(opening.get("sill", 0),
                                    opath + ".sill", 0, 1000),
                }
                if item["offset"] + item["width"] > length + 1e-9:
                    fail(opath + ": the opening ends past the wall end ("
                         + format(length, ".3f") + " m).")
                if item["sill"] + item["height"] > clean["height"] + 1e-9:
                    fail(opath + ": sill + height is more than the wall "
                         "height (" + format(clean["height"], ".3f") + " m).")
                clean_openings.append(item)
            clean_openings.sort(key=lambda item: item["offset"])
            for prev, cur in zip(clean_openings, clean_openings[1:]):
                if cur["offset"] < prev["offset"] + prev["width"] - 1e-9:
                    fail(path + ".openings: two openings overlap on this "
                         "wall. Move one of them.")
            clean["openings"] = clean_openings
        elif kind == "roof":
            clean["location"] = _vec(obj.get("location"), path + ".location",
                                     3, -10000, 10000)
            clean["size"] = _vec(obj.get("size"), path + ".size",
                                 2, 0.001, 1000)
            clean["height"] = _number(obj.get("height"), path + ".height",
                                      0.001, 1000)
            roof_type = obj.get("roof_type", "gable")
            if roof_type not in ("flat", "gable", "hip"):
                fail(path + ".roof_type: give flat, gable or hip.")
            clean["roof_type"] = roof_type
            axis = obj.get("ridge_axis", "x")
            if axis not in ("x", "y"):
                fail(path + ".ridge_axis: give x or y.")
            clean["ridge_axis"] = axis
            if roof_type == "hip":
                along = clean["size"][0] if axis == "x" else clean["size"][1]
                across = clean["size"][1] if axis == "x" else clean["size"][0]
                if along < across - 1e-9:
                    fail(path + ": a hip roof needs the ridge side at least "
                         "as long as the other side. Swap ridge_axis.")
            clean["rotation_z_deg"] = _number(
                obj.get("rotation_z_deg", 0), path + ".rotation_z_deg",
                -360, 360)
        elif kind == "terrain":
            # origin is the south-west grid point. heights rows run
            # north to south (row 0 is the north edge); each row runs
            # west to east. Heights are metres; z_offset shifts them.
            clean["origin"] = _vec(obj.get("origin"), path + ".origin",
                                   2, -10000, 10000)
            clean["cell_size"] = _number(obj.get("cell_size"),
                                         path + ".cell_size", 0.01, 10000)
            clean["z_offset"] = _number(obj.get("z_offset", 0),
                                        path + ".z_offset", -10000, 10000)
            heights = obj.get("heights")
            if not isinstance(heights, list) or not 2 <= len(heights) <= MAX_TERRAIN_DIM:
                fail(path + ".heights: give 2 to " + str(MAX_TERRAIN_DIM)
                     + " rows of heights. Downsample a bigger grid first "
                     "(am-site-terrain does this).")
            rows = []
            width = None
            for r, row in enumerate(heights):
                rpath = path + ".heights[" + str(r) + "]"
                if not isinstance(row, list) or not 2 <= len(row) <= MAX_TERRAIN_DIM:
                    fail(rpath + ": give 2 to " + str(MAX_TERRAIN_DIM)
                         + " heights in each row.")
                if width is None:
                    width = len(row)
                elif len(row) != width:
                    fail(rpath + ": this row has " + str(len(row))
                         + " heights; the first row has " + str(width)
                         + ". Make every row the same length.")
                rows.append([_number(v, rpath + "[" + str(c) + "]",
                                     -500, 9000)
                             for c, v in enumerate(row)])
            clean["heights"] = rows
        out["objects"].append(clean)
    return out


# --------------------------------------------------------------------- plan
# A plan is the flat primitive list the bpy script builds. Expanding the
# spec here (walls with openings become box segments, roofs become
# explicit vertices) keeps the geometry testable without Blender.

def _box(name, center, size, rotation_z, material):
    return {"name": name, "shape": "box", "center": center, "size": size,
            "rotation_z": rotation_z, "material": material}


def _wall_primitives(obj):
    start, end = obj["from"], obj["to"]
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    rotation = math.atan2(dy, dx)
    height, thick = obj["height"], obj["thickness"]
    pieces = []  # (offset_from, offset_to, z_from, z_to)
    cursor = 0.0
    for opening in obj["openings"]:
        if opening["offset"] > cursor:
            pieces.append((cursor, opening["offset"], 0.0, height))
        if opening["sill"] > 0:
            pieces.append((opening["offset"],
                           opening["offset"] + opening["width"],
                           0.0, opening["sill"]))
        top = opening["sill"] + opening["height"]
        if top < height:
            pieces.append((opening["offset"],
                           opening["offset"] + opening["width"],
                           top, height))
        cursor = opening["offset"] + opening["width"]
    if cursor < length:
        pieces.append((cursor, length, 0.0, height))
    prims = []
    for i, (a, b, z0, z1) in enumerate(pieces):
        mid = (a + b) / 2.0
        center = [start[0] + ux * mid, start[1] + uy * mid,
                  start[2] + (z0 + z1) / 2.0]
        name = obj["name"] if len(pieces) == 1 else \
            obj["name"] + " part " + str(i + 1)
        prims.append(_box(name, center, [b - a, thick, z1 - z0],
                          rotation, obj.get("material")))
    return prims


def _roof_primitive(obj):
    cx, cy, cz = obj["location"]
    width, depth = obj["size"]
    height = obj["height"]
    if obj["roof_type"] == "flat":
        return _box(obj["name"], [cx, cy, cz + height / 2.0],
                    [width, depth, height],
                    math.radians(obj["rotation_z_deg"]),
                    obj.get("material"))
    # Build in ridge coordinates: u along the ridge, v across it.
    along, across = (width, depth) if obj["ridge_axis"] == "x" \
        else (depth, width)
    ha, hc = along / 2.0, across / 2.0
    base = [(-ha, -hc, 0.0), (ha, -hc, 0.0), (ha, hc, 0.0), (-ha, hc, 0.0)]
    if obj["roof_type"] == "gable":
        ridge = [(-ha, 0.0, height), (ha, 0.0, height)]
        faces = [[0, 1, 5, 4], [2, 3, 4, 5], [3, 0, 4], [1, 2, 5],
                 [3, 2, 1, 0]]
    else:  # hip; the ridge shrinks by half the across size at each end
        inset = min(hc, ha)
        if ha - inset < 1e-9:  # square plan: a pyramid, one apex point
            ridge = [(0.0, 0.0, height)]
            faces = [[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4],
                     [3, 2, 1, 0]]
        else:
            ridge = [(-ha + inset, 0.0, height), (ha - inset, 0.0, height)]
            faces = [[0, 1, 5, 4], [2, 3, 4, 5], [3, 0, 4], [1, 2, 5],
                     [3, 2, 1, 0]]
    angle = math.radians(obj["rotation_z_deg"])
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    vertices = []
    for u, v, z in base + ridge:
        x, y = (u, v) if obj["ridge_axis"] == "x" else (v, u)
        vertices.append([cx + x * cos_a - y * sin_a,
                         cy + x * sin_a + y * cos_a, cz + z])
    return {"name": obj["name"], "shape": "mesh", "vertices": vertices,
            "faces": faces, "material": obj.get("material")}


def _terrain_primitive(obj):
    # Grid points, not cells: rows x cols heights make
    # (rows - 1) x (cols - 1) quad faces. Row 0 is the north edge.
    ox, oy = obj["origin"]
    cell = obj["cell_size"]
    heights = obj["heights"]
    rows, cols = len(heights), len(heights[0])
    vertices = []
    for r in range(rows):
        y = oy + (rows - 1 - r) * cell
        for c in range(cols):
            vertices.append([ox + c * cell, y,
                             obj["z_offset"] + heights[r][c]])
    faces = []
    for r in range(rows - 1):
        for c in range(cols - 1):
            a = r * cols + c
            faces.append([a + cols, a + cols + 1, a + 1, a])
    return {"name": obj["name"], "shape": "mesh", "vertices": vertices,
            "faces": faces, "material": obj.get("material")}


def plan_spec(spec):
    """Expand a validated spec into primitives, materials and bounds."""
    primitives = []
    for obj in spec["objects"]:
        kind = obj["kind"]
        if kind in ("box", "massing", "slab"):
            primitives.append(_box(
                obj["name"], obj["location"], obj["size"],
                math.radians(obj["rotation_z_deg"]), obj.get("material")))
        elif kind == "column":
            primitives.append({
                "name": obj["name"], "shape": "cylinder",
                "center": obj["location"], "radius": obj["radius"],
                "height": obj["height"], "material": obj.get("material")})
        elif kind == "wall":
            primitives.extend(_wall_primitives(obj))
        elif kind == "roof":
            primitives.append(_roof_primitive(obj))
        elif kind == "terrain":
            primitives.append(_terrain_primitive(obj))
    names = [prim["name"] for prim in primitives]
    if len(set(names)) != len(names):
        fail("objects: two built parts get the same name. "
             "Rename one object (wall parts are named '<wall> part N').")
    bounds = _plan_bounds(primitives)
    return {"name": spec["name"], "materials": spec["materials"],
            "primitives": primitives, "bounds": bounds,
            "object_count": len(primitives)}


def _primitive_corners(prim):
    if prim["shape"] == "mesh":
        return [tuple(v) for v in prim["vertices"]]
    cx, cy, cz = prim["center"]
    if prim["shape"] == "cylinder":
        r, hh = prim["radius"], prim["height"] / 2.0
        return [(cx - r, cy - r, cz - hh), (cx + r, cy + r, cz + hh)]
    sx, sy, sz = (s / 2.0 for s in prim["size"])
    cos_a, sin_a = math.cos(prim["rotation_z"]), math.sin(prim["rotation_z"])
    corners = []
    for dx in (-sx, sx):
        for dy in (-sy, sy):
            for dz in (-sz, sz):
                corners.append((cx + dx * cos_a - dy * sin_a,
                                cy + dx * sin_a + dy * cos_a, cz + dz))
    return corners


def _plan_bounds(primitives):
    points = [point for prim in primitives
              for point in _primitive_corners(prim)]
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    return {"min": low, "max": high,
            "size": [high[i] - low[i] for i in range(3)]}


# ------------------------------------------------------- generated bpy code
# These two scripts run inside Blender (bpy is Blender's Python API).
# They are generated as text so a user can read exactly what will run,
# and so tests can check the text without a Blender program.

_BUILD_SCRIPT = '''"""Generated by am-blender-model. Run inside Blender, headless:
    blender --background --factory-startup --python this_file.py -- job.json
The job file holds the plan (primitives and materials), the export
paths, and the report path. Do not edit by hand; change the spec.
"""
import json
import sys

import bpy


def load_job():
    argv = sys.argv[sys.argv.index("--") + 1:]
    with open(argv[0], encoding="utf-8") as handle:
        return json.load(handle)


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    for block in (bpy.data.meshes, bpy.data.materials, bpy.data.cameras,
                  bpy.data.lights):
        for item in list(block):
            if item.users == 0:
                block.remove(item)


def make_materials(plan):
    made = {}
    for name, spec in sorted(plan["materials"].items()):
        mat = bpy.data.materials.new(name=name)
        mat.use_nodes = True
        mat.diffuse_color = tuple(spec["base_color"])
        principled = None
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                principled = node
        if principled is not None:
            principled.inputs["Base Color"].default_value = \\
                tuple(spec["base_color"])
            principled.inputs["Roughness"].default_value = spec["roughness"]
            principled.inputs["Metallic"].default_value = spec["metallic"]
            principled.inputs["Alpha"].default_value = spec["alpha"]
        made[name] = mat
    return made


def assign(obj, materials, material_name):
    if material_name and material_name in materials:
        obj.data.materials.append(materials[material_name])


def build(plan, materials):
    for prim in plan["primitives"]:
        if prim["shape"] == "box":
            bpy.ops.mesh.primitive_cube_add(size=1.0,
                                            location=prim["center"])
            obj = bpy.context.active_object
            obj.dimensions = tuple(prim["size"])
            obj.rotation_euler[2] = prim["rotation_z"]
        elif prim["shape"] == "cylinder":
            bpy.ops.mesh.primitive_cylinder_add(
                radius=prim["radius"], depth=prim["height"],
                location=prim["center"])
            obj = bpy.context.active_object
        else:  # mesh: explicit vertices and faces (roofs)
            mesh = bpy.data.meshes.new(prim["name"])
            mesh.from_pydata([tuple(v) for v in prim["vertices"]], [],
                             [tuple(f) for f in prim["faces"]])
            mesh.update()
            obj = bpy.data.objects.new(prim["name"], mesh)
            bpy.context.collection.objects.link(obj)
        obj.name = prim["name"]
        assign(obj, materials, prim.get("material"))
    bpy.context.view_layer.update()


def export_one(fmt, path):
    if fmt == "blend":
        bpy.ops.wm.save_as_mainfile(filepath=path)
    elif fmt == "glb":
        bpy.ops.export_scene.gltf(filepath=path, export_format="GLB")
    elif fmt == "gltf":
        bpy.ops.export_scene.gltf(filepath=path,
                                  export_format="GLTF_EMBEDDED")
    elif fmt == "fbx":
        bpy.ops.export_scene.fbx(filepath=path, use_selection=False)
    elif fmt == "obj":
        try:
            bpy.ops.wm.obj_export(filepath=path)
        except AttributeError:  # Blender before 3.5
            bpy.ops.export_scene.obj(filepath=path)


def report():
    objects = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        corners = [obj.matrix_world @ __import__("mathutils").Vector(c)
                   for c in obj.bound_box]
        low = [min(c[i] for c in corners) for i in range(3)]
        high = [max(c[i] for c in corners) for i in range(3)]
        objects.append({
            "name": obj.name,
            "size": [high[i] - low[i] for i in range(3)],
            "min": low, "max": high,
            "materials": [slot.material.name for slot in obj.material_slots
                          if slot.material],
        })
    low = [min(o["min"][i] for o in objects) for i in range(3)]
    high = [max(o["max"][i] for o in objects) for i in range(3)]
    return {"objects": objects, "object_count": len(objects),
            "materials": sorted({m for o in objects for m in o["materials"]}),
            "bounds": {"min": low, "max": high,
                       "size": [high[i] - low[i] for i in range(3)]}}


def main():
    job = load_job()
    clear_scene()
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    materials = make_materials(job["plan"])
    build(job["plan"], materials)
    for fmt, path in sorted(job["outputs"].items()):
        export_one(fmt, path)
    result = report()
    with open(job["report_path"], "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print("AM_BLENDER_RESULT " + json.dumps(
        {"object_count": result["object_count"]}))


main()
'''

_INSPECT_SCRIPT = '''"""Generated by am-blender-model. Inspect one model file in Blender:
    blender --background --factory-startup --python this_file.py -- job.json
The job file holds the input path, its format, and the report path.
The input file is only read. It is never saved over.
"""
import json
import sys

import bpy


def load_job():
    argv = sys.argv[sys.argv.index("--") + 1:]
    with open(argv[0], encoding="utf-8") as handle:
        return json.load(handle)


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def import_one(fmt, path):
    if fmt == "blend":
        bpy.ops.wm.open_mainfile(filepath=path)
        return
    clear_scene()
    if fmt in ("glb", "gltf"):
        bpy.ops.import_scene.gltf(filepath=path)
    elif fmt == "fbx":
        bpy.ops.import_scene.fbx(filepath=path)
    elif fmt == "obj":
        try:
            bpy.ops.wm.obj_import(filepath=path)
        except AttributeError:  # Blender before 3.5
            bpy.ops.import_scene.obj(filepath=path)


def report():
    from mathutils import Vector
    objects = []
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        low = [min(c[i] for c in corners) for i in range(3)]
        high = [max(c[i] for c in corners) for i in range(3)]
        objects.append({
            "name": obj.name,
            "size": [high[i] - low[i] for i in range(3)],
            "min": low, "max": high,
            "materials": [slot.material.name for slot in obj.material_slots
                          if slot.material],
        })
    if objects:
        low = [min(o["min"][i] for o in objects) for i in range(3)]
        high = [max(o["max"][i] for o in objects) for i in range(3)]
        bounds = {"min": low, "max": high,
                  "size": [high[i] - low[i] for i in range(3)]}
    else:
        bounds = {"min": [0, 0, 0], "max": [0, 0, 0], "size": [0, 0, 0]}
    return {"objects": objects, "object_count": len(objects),
            "materials": sorted({m for o in objects for m in o["materials"]}),
            "bounds": bounds}


def main():
    job = load_job()
    import_one(job["format"], job["path"])
    bpy.context.view_layer.update()
    result = report()
    with open(job["report_path"], "w", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print("AM_BLENDER_RESULT " + json.dumps(
        {"object_count": result["object_count"]}))


main()
'''


def generate_build_script():
    """Return the bpy build script as text (data comes from the job)."""
    return _BUILD_SCRIPT


def generate_inspect_script():
    """Return the bpy inspect script as text."""
    return _INSPECT_SCRIPT


# ------------------------------------------------------------ find Blender

INSTALL_HELP = (
    "Blender was not found on this computer.\n"
    "Install Blender 4.x from https://www.blender.org/download/ "
    "(free, no admin rights needed for the portable .zip build: "
    "unzip it and point this skill at blender.exe inside).\n"
    "Then run again, or name the program: --blender <path to blender> "
    "or set the BLENDER_EXE environment variable."
)


def _windows_candidates():
    roots = [os.environ.get("ProgramFiles", r"C:\Program Files"),
             os.environ.get("LOCALAPPDATA", "")]
    found = []
    for root in roots:
        if not root:
            continue
        base = os.path.join(root, "Blender Foundation")
        try:
            names = sorted(os.listdir(base), reverse=True)
        except OSError:
            continue
        for name in names:
            candidate = os.path.join(base, name, "blender.exe")
            if os.path.isfile(candidate):
                found.append(candidate)
    return found


def find_blender(explicit=None, environ=None, which=None, candidates=None):
    """Find the Blender program, or raise BlenderNotFound with help text.

    Order: --blender, BLENDER_EXE / BLENDER, PATH, known install folders.
    The keyword arguments exist so tests can fake the computer.
    """
    environ = os.environ if environ is None else environ
    which = shutil.which if which is None else which
    if explicit:
        if os.path.isfile(explicit):
            return explicit
        raise BlenderNotFound(
            "The Blender program named with --blender does not exist: "
            + explicit + "\n" + INSTALL_HELP)
    for var in ("BLENDER_EXE", "BLENDER"):
        value = environ.get(var)
        if value and os.path.isfile(value):
            return value
    for name in ("blender", "blender.exe"):
        hit = which(name)
        if hit:
            return hit
    if candidates is None:
        candidates = _windows_candidates()
        candidates.append(
            "/Applications/Blender.app/Contents/MacOS/Blender")
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    raise BlenderNotFound(INSTALL_HELP)


# ------------------------------------------------- read exports back (pure)
# .obj and .gltf/.glb are readable with the standard library, so the
# read-back check runs even where Blender is absent. .blend and .fbx
# go through the generated inspect script in Blender instead.

def parse_obj(text):
    """Report objects, bounds and materials from Wavefront OBJ text."""
    objects = []
    current = None
    materials = []
    for line in text.splitlines():
        parts = line.split()
        if not parts:
            continue
        if parts[0] in ("o", "g") and len(parts) > 1:
            current = {"name": " ".join(parts[1:]), "points": [],
                       "materials": []}
            objects.append(current)
        elif parts[0] == "v" and len(parts) >= 4:
            point = [float(parts[1]), float(parts[2]), float(parts[3])]
            if current is None:
                current = {"name": "Object", "points": [], "materials": []}
                objects.append(current)
            current["points"].append(point)
        elif parts[0] == "usemtl" and len(parts) > 1:
            name = " ".join(parts[1:])
            if name not in materials:
                materials.append(name)
            if current is not None and name not in current["materials"]:
                current["materials"].append(name)
    # OBJ files list all vertices first in some exporters; an object with
    # no points of its own still counts, with a zero size.
    report_objects = []
    all_points = []
    for obj in objects:
        points = obj["points"]
        all_points.extend(points)
        if points:
            low = [min(p[i] for p in points) for i in range(3)]
            high = [max(p[i] for p in points) for i in range(3)]
        else:
            low = high = [0.0, 0.0, 0.0]
        report_objects.append({
            "name": obj["name"], "min": low, "max": high,
            "size": [high[i] - low[i] for i in range(3)],
            "materials": obj["materials"]})
    return _finish_report(report_objects, materials, all_points)


def _finish_report(objects, materials, points):
    if points:
        low = [min(p[i] for p in points) for i in range(3)]
        high = [max(p[i] for p in points) for i in range(3)]
    elif objects:
        low = [min(o["min"][i] for o in objects) for i in range(3)]
        high = [max(o["max"][i] for o in objects) for i in range(3)]
    else:
        low = high = [0.0, 0.0, 0.0]
    return {"objects": objects, "object_count": len(objects),
            "materials": sorted(materials),
            "bounds": {"min": low, "max": high,
                       "size": [high[i] - low[i] for i in range(3)]}}


def _mat_multiply(a, b):
    return [[sum(a[r][k] * b[k][c] for k in range(4)) for c in range(4)]
            for r in range(4)]


def _node_matrix(node):
    if "matrix" in node:  # column-major in glTF
        m = node["matrix"]
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    tx, ty, tz = node.get("translation", [0, 0, 0])
    qx, qy, qz, qw = node.get("rotation", [0, 0, 0, 1])
    sx, sy, sz = node.get("scale", [1, 1, 1])
    rot = [
        [1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw),
         2 * (qx * qz + qy * qw)],
        [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz),
         2 * (qy * qz - qx * qw)],
        [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw),
         1 - 2 * (qx * qx + qy * qy)],
    ]
    scale = (sx, sy, sz)
    return [[rot[r][c] * scale[c] for c in range(3)] + [[tx, ty, tz][r]]
            for r in range(3)] + [[0, 0, 0, 1]]


def _apply(matrix, point):
    x, y, z = point
    return [matrix[r][0] * x + matrix[r][1] * y + matrix[r][2] * z
            + matrix[r][3] for r in range(3)]


def parse_gltf(document):
    """Report objects, bounds and materials from a glTF JSON document."""
    nodes = document.get("nodes", [])
    meshes = document.get("meshes", [])
    accessors = document.get("accessors", [])
    materials = [m.get("name", "") for m in document.get("materials", [])]
    parents = {}
    for i, node in enumerate(nodes):
        for child in node.get("children", []):
            parents[child] = i
    world = {}

    def world_matrix(index):
        if index not in world:
            own = _node_matrix(nodes[index])
            if index in parents:
                world[index] = _mat_multiply(world_matrix(parents[index]),
                                             own)
            else:
                world[index] = own
        return world[index]

    objects = []
    all_points = []
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        mesh = meshes[node["mesh"]]
        points = []
        mat_names = []
        for prim in mesh.get("primitives", []):
            accessor = accessors[prim["attributes"]["POSITION"]]
            low, high = accessor["min"], accessor["max"]
            matrix = world_matrix(i)
            for x in (low[0], high[0]):
                for y in (low[1], high[1]):
                    for z in (low[2], high[2]):
                        points.append(_apply(matrix, [x, y, z]))
            if "material" in prim:
                name = materials[prim["material"]]
                if name and name not in mat_names:
                    mat_names.append(name)
        all_points.extend(points)
        low = [min(p[j] for p in points) for j in range(3)]
        high = [max(p[j] for p in points) for j in range(3)]
        objects.append({"name": node.get("name", mesh.get("name", "Object")),
                        "min": low, "max": high,
                        "size": [high[j] - low[j] for j in range(3)],
                        "materials": mat_names})
    used = sorted({m for obj in objects for m in obj["materials"]})
    return _finish_report(objects, used or [m for m in materials if m],
                          all_points)


def parse_glb(data):
    """Report from binary glTF (.glb) bytes."""
    if len(data) < 20 or data[:4] != b"glTF":
        raise RunError("This .glb file does not start with the glTF mark. "
                       "It is not a binary glTF file.")
    chunk_len, chunk_type = struct.unpack_from("<I4s", data, 12)
    if chunk_type != b"JSON":
        raise RunError("This .glb file has no JSON chunk first. "
                       "It cannot be read back.")
    document = json.loads(data[20:20 + chunk_len].decode("utf-8"))
    return parse_gltf(document)


def inspect_file_pure(path):
    """Inspect .obj/.gltf/.glb without Blender. None for other formats."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        with open(path, encoding="utf-8", errors="replace") as handle:
            return parse_obj(handle.read())
    if ext == ".gltf":
        with open(path, encoding="utf-8") as handle:
            return parse_gltf(json.load(handle))
    if ext == ".glb":
        with open(path, "rb") as handle:
            return parse_glb(handle.read())
    return None


def _close(a, b):
    return abs(a - b) <= VERIFY_TOL + 0.01 * max(abs(a), abs(b))


def compare_reports(expected, actual, label):
    """Check a read-back report against the plan. Return problem lines.

    Exporters change the up axis (glTF and OBJ are Y-up, Blender is
    Z-up), so sizes are compared as sorted triples, not per axis.
    """
    problems = []
    if actual["object_count"] != expected["object_count"]:
        problems.append(label + ": read back " + str(actual["object_count"])
                        + " objects, the plan has "
                        + str(expected["object_count"]) + ".")
    expected_names = sorted(o["name"] for o in expected["objects"]) \
        if "objects" in expected else None
    if expected_names is not None:
        actual_names = sorted(o["name"] for o in actual["objects"])
        if actual_names != expected_names:
            problems.append(label + ": object names differ. Plan: "
                            + ", ".join(expected_names) + ". Read back: "
                            + ", ".join(actual_names) + ".")
    exp_size = sorted(expected["bounds"]["size"])
    act_size = sorted(actual["bounds"]["size"])
    if not all(_close(a, b) for a, b in zip(exp_size, act_size)):
        problems.append(label + ": overall size differs. Plan (sorted, m): "
                        + ", ".join(format(v, ".3f") for v in exp_size)
                        + ". Read back: "
                        + ", ".join(format(v, ".3f") for v in act_size) + ".")
    missing = [m for m in expected.get("materials", [])
               if m not in actual["materials"]]
    if missing:
        problems.append(label + ": materials missing after export: "
                        + ", ".join(missing) + ".")
    return problems


def expected_report(plan):
    """The report a correct export must read back as."""
    objects = []
    for prim in plan["primitives"]:
        corners = _primitive_corners(prim)
        low = [min(c[i] for c in corners) for i in range(3)]
        high = [max(c[i] for c in corners) for i in range(3)]
        objects.append({"name": prim["name"], "min": low, "max": high,
                        "size": [high[i] - low[i] for i in range(3)],
                        "materials": [prim["material"]]
                        if prim.get("material") else []})
    used = sorted({p["material"] for p in plan["primitives"]
                   if p.get("material")})
    return {"objects": objects, "object_count": len(objects),
            "materials": used, "bounds": plan["bounds"]}


# ------------------------------------------------------------------ running

def refuse_existing(paths):
    for path in paths:
        if os.path.exists(path):
            raise ExistsError_(
                "Refusing to overwrite an existing file: " + path
                + ". Use a new name. This skill never overwrites.")


def write_new_file(path, text):
    refuse_existing([path])
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "x", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def _run_blender(blender, script_text, job, workdir, label):
    script_path = os.path.join(workdir, label + ".py")
    job_path = os.path.join(workdir, label + "-job.json")
    with open(script_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(script_text)
    with open(job_path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(job, handle, indent=2)
    command = [blender, "--background", "--factory-startup",
               "--python", script_path, "--", job_path]
    proc = subprocess.run(command, capture_output=True, text=True,
                          timeout=900)
    if proc.returncode != 0 or "AM_BLENDER_RESULT" not in proc.stdout:
        tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()[-15:]
        raise RunError("Blender did not finish the " + label + " step.\n"
                       + "\n".join(tail))
    with open(job["report_path"], encoding="utf-8") as handle:
        return json.load(handle)


def _inspect_with_blender(blender, path, fmt, workdir, label):
    job = {"path": os.path.abspath(path), "format": fmt,
           "report_path": os.path.join(workdir, label + "-report.json")}
    return _run_blender(blender, generate_inspect_script(), job,
                        workdir, label)


def build(spec_path, outputs, blender_path=None, dry_run=False,
          script_out=None, report_out=None):
    """Validate, build in Blender, verify each export, move into place."""
    with open(spec_path, encoding="utf-8") as handle:
        spec = validate_spec(json.load(handle))
    plan = plan_spec(spec)
    if not outputs:
        fail("--out: name at least one output file "
             "(.blend, .glb, .gltf, .fbx or .obj).")
    formats = {}
    for path in outputs:
        ext = os.path.splitext(path)[1].lower()
        if ext not in EXPORT_FORMATS:
            fail("--out " + path + ": use .blend, .glb, .gltf, .fbx "
                 "or .obj.")
        if EXPORT_FORMATS[ext] in formats:
            fail("--out: two outputs use the same format (" + ext
                 + "). Give one file per format.")
        formats[EXPORT_FORMATS[ext]] = path
    refuse_existing(outputs + [p for p in (script_out, report_out) if p])
    if dry_run:
        if not script_out:
            fail("--dry-run needs --script-out <file.py>, so you can read "
                 "the generated Blender script.")
        write_new_file(script_out, generate_build_script())
        return {"plan": plan, "dry_run": True, "script": script_out,
                "outputs": outputs}
    blender = find_blender(blender_path)
    if script_out:
        write_new_file(script_out, generate_build_script())
    expected = expected_report(plan)
    verified = {}
    with tempfile.TemporaryDirectory(prefix="am-blender-") as workdir:
        staged = {fmt: os.path.join(workdir, "model." + fmt)
                  for fmt in formats}
        job = {"plan": plan, "outputs": staged,
               "report_path": os.path.join(workdir, "build-report.json")}
        built = _run_blender(blender, generate_build_script(), job,
                             workdir, "build")
        problems = compare_reports(expected, built, "Blender scene")
        for fmt, staged_path in sorted(staged.items()):
            if not os.path.isfile(staged_path):
                problems.append(fmt + ": Blender wrote no file.")
                continue
            actual = inspect_file_pure(staged_path)
            if actual is None:  # .blend / .fbx: read back in Blender
                actual = _inspect_with_blender(
                    blender, staged_path, fmt, workdir, "inspect-" + fmt)
            verified[fmt] = actual
            problems.extend(compare_reports(expected, actual,
                                            formats[fmt]))
        if problems:
            raise RunError("Read-back verification failed. No output file "
                           "was kept.\n" + "\n".join(problems))
        # Verified in staging. Move into place, still refusing overwrite.
        refuse_existing(outputs)
        for fmt, final_path in formats.items():
            folder = os.path.dirname(os.path.abspath(final_path))
            os.makedirs(folder, exist_ok=True)
            shutil.move(staged[fmt], final_path)
    result = {"plan": plan, "outputs": outputs, "verified": verified,
              "object_count": plan["object_count"],
              "bounds": plan["bounds"]}
    if report_out:
        write_new_file(report_out, json.dumps(
            {"outputs": outputs, "object_count": plan["object_count"],
             "bounds": plan["bounds"],
             "materials": sorted(plan["materials"]),
             "verified_formats": sorted(verified)}, indent=2) + "\n")
    return result


def inspect(path, blender_path=None, report_out=None):
    """Report objects, sizes and materials of an existing model file."""
    if not os.path.isfile(path):
        fail("--file: no such file: " + path)
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXPORT_FORMATS:
        fail("--file " + path + ": use .blend, .glb, .gltf, .fbx or .obj.")
    if report_out:
        refuse_existing([report_out])
    report = inspect_file_pure(path)
    if report is None:
        blender = find_blender(blender_path)
        with tempfile.TemporaryDirectory(prefix="am-blender-") as workdir:
            report = _inspect_with_blender(blender, path,
                                           EXPORT_FORMATS[ext],
                                           workdir, "inspect")
    report = dict(report, file=path, format=EXPORT_FORMATS[ext])
    if report_out:
        write_new_file(report_out, json.dumps(report, indent=2) + "\n")
    return report


def _print_plan(plan):
    print("Plan: " + plan["name"])
    print("Objects to build: " + str(plan["object_count"]))
    for prim in plan["primitives"]:
        print("  " + prim["name"] + " (" + prim["shape"] + ")"
              + (" [" + prim["material"] + "]"
                 if prim.get("material") else ""))
    size = plan["bounds"]["size"]
    print("Overall size (m): " + " x ".join(format(v, ".3f") for v in size))
    print("Materials: " + (", ".join(sorted(plan["materials"])) or "none"))


def _print_report(report):
    print("File: " + report["file"] + " (" + report["format"] + ")")
    print("Objects: " + str(report["object_count"]))
    for obj in report["objects"]:
        size = " x ".join(format(v, ".3f") for v in obj["size"])
        mats = ", ".join(obj["materials"]) or "no material"
        print("  " + obj["name"] + ": " + size + " m [" + mats + "]")
    size = report["bounds"]["size"]
    print("Overall size (m): " + " x ".join(format(v, ".3f") for v in size))
    print("Materials: " + (", ".join(report["materials"]) or "none"))


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build or inspect a Blender model from a JSON spec.")
    sub = parser.add_subparsers(dest="command", required=True)
    plan_cmd = sub.add_parser("plan", help="Validate a spec, print the plan")
    plan_cmd.add_argument("--spec", required=True)
    build_cmd = sub.add_parser("build", help="Build and export the model")
    build_cmd.add_argument("--spec", required=True)
    build_cmd.add_argument("--out", action="append", default=[],
                           help="Output file; repeat for more formats")
    build_cmd.add_argument("--blender", default=None,
                           help="Path to the Blender program")
    build_cmd.add_argument("--dry-run", action="store_true",
                           help="Only write the generated script")
    build_cmd.add_argument("--script-out", default=None)
    build_cmd.add_argument("--report", default=None)
    inspect_cmd = sub.add_parser("inspect", help="Inspect a model file")
    inspect_cmd.add_argument("--file", required=True)
    inspect_cmd.add_argument("--blender", default=None)
    inspect_cmd.add_argument("--report", default=None)
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            with open(args.spec, encoding="utf-8") as handle:
                plan = plan_spec(validate_spec(json.load(handle)))
            _print_plan(plan)
        elif args.command == "build":
            result = build(args.spec, args.out, blender_path=args.blender,
                           dry_run=args.dry_run,
                           script_out=args.script_out,
                           report_out=args.report)
            _print_plan(result["plan"])
            if result.get("dry_run"):
                print("Dry run. Generated script: " + result["script"])
                print("No model was built. Blender was not started.")
            else:
                for path in result["outputs"]:
                    print("Wrote and verified: " + path)
        else:
            _print_report(inspect(args.file, blender_path=args.blender,
                                  report_out=args.report))
    except ExistsError_ as error:
        print(str(error), file=sys.stderr)
        return 3
    except BlenderNotFound as error:
        print(str(error), file=sys.stderr)
        return 4
    except RunError as error:
        print(str(error), file=sys.stderr)
        return 5
    except (SpecError, json.JSONDecodeError, OSError) as error:
        print("Error: " + str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
