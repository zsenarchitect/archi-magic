# -*- coding: utf-8 -*-
"""am-rhino-model-health: READ-ONLY health check of the open Rhino 8 document.

Run with the rhino-mcp tool run_python (CPython 3 inside Rhino). The tool injects __rhino_doc__;
this script never uses scriptcontext.doc or rhinoscriptsyntax. It prints ONE JSON object to stdout;
run_python returns stdout (a pure-JSON stdout comes back parsed). It changes nothing.

Before an export to a mesh-only file (issue #317) it also finds, on visible layers only:
  - polysurfaces and extrusions with no render mesh (NO_RENDER_MESH). Rhino makes render meshes
    only when a shaded view draws the object, and an exporter without Rhino cannot make them.
  - open surfaces whose flat faces all point down (GROUND_FACES_DOWN), for example a lawn drawn
    upside down. A viewer shows them as pits.

Optional inputs: put a line `INPUTS = {...}` before this script.
  max_items  cap on listed ids per finding (default 50)

The pure functions at the top have no Rhino imports, so tests can load this file with plain
Python (tests/test_rhino_health.py). The Rhino part runs only when __rhino_doc__ exists.
"""
import json

INPUTS = globals().get("INPUTS") or {}
# Rhino can print its own lines to stdout (seen live: "Creating meshes... Press Esc to cancel"),
# so the result is the ONE line that starts with this prefix. Parse the JSON after it.
RESULT_PREFIX = "AM_RESULT "

SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}

# Tolerance sanity, expressed in meters so it works for any document unit.
# Coarser than 1 mm makes joins and booleans fail on architectural detail;
# finer than 0.001 mm (1e-6 m) slows Rhino and fails imports from other tools.
TOL_COARSE_M = 0.001
TOL_FINE_M = 1e-6


def tolerance_findings(unit_name, abs_tol, meters_per_unit):
    """Findings about the absolute tolerance. meters_per_unit converts one document unit to meters."""
    out = []
    if abs_tol <= 0:
        return [{"code": "TOL_ZERO", "severity": "error",
                 "message": "Absolute tolerance is %s. Set it in Options > Units." % abs_tol}]
    tol_m = abs_tol * meters_per_unit
    if tol_m > TOL_COARSE_M:
        out.append({"code": "TOL_COARSE", "severity": "warn",
                    "message": "Absolute tolerance %g %s (= %g mm) is coarser than 1 mm. Joins and booleans can fail." % (abs_tol, unit_name, tol_m * 1000)})
    elif tol_m < TOL_FINE_M:
        out.append({"code": "TOL_FINE", "severity": "warn",
                    "message": "Absolute tolerance %g %s (= %g mm) is finer than 0.001 mm. This slows Rhino and can break exports." % (abs_tol, unit_name, tol_m * 1000)})
    return out


def subtree_object_counts(layers, counts):
    """layers: list of dicts {index, parent} (parent = index or None). counts: {layer index: objects}.
    Returns {layer index: objects on the layer and all its sublayers}."""
    children = {}
    for l in layers:
        children.setdefault(l["parent"], []).append(l["index"])
    memo = {}

    def total(i):
        if i in memo:
            return memo[i]
        t = counts.get(i, 0) + sum(total(c) for c in children.get(i, []))
        memo[i] = t
        return t

    return dict((l["index"], total(l["index"])) for l in layers)


def empty_layers(layers, counts):
    """Full paths of layers with no objects on them or on any sublayer."""
    sub = subtree_object_counts(layers, counts)
    return sorted(l["path"] for l in layers if sub[l["index"]] == 0)


def unused_block_names(definitions, top_level_refs):
    """definitions: {index: {"name": str, "nested": [indexes of blocks used inside it]}}.
    top_level_refs: indexes of blocks placed directly in the model.
    A block is used when it is placed, or nested in a used block. Returns unused names, sorted."""
    used = set()
    stack = [i for i in top_level_refs if i in definitions]
    while stack:
        i = stack.pop()
        if i in used:
            continue
        used.add(i)
        stack.extend(j for j in definitions[i].get("nested", []) if j in definitions)
    return sorted(d["name"] for i, d in definitions.items() if i not in used)


def is_small(diagonal, abs_tol):
    """An object smaller than 10 x tolerance is usually a stray or a modeling accident."""
    return 0 <= diagonal < 10 * abs_tol


def visible_layers(layers):
    """layers: list of dicts {index, parent, visible}. Returns the set of layer indexes that are
    visible AND have every ancestor layer visible. A child layer can be on while its parent is off;
    Rhino then hides it, and an exporter that follows layer visibility skips it."""
    by_index = dict((l["index"], l) for l in layers)
    memo = {}

    def vis(i, seen):
        if i in memo:
            return memo[i]
        l = by_index.get(i)
        if l is None or i in seen or not l.get("visible", True):
            memo[i] = False
            return False
        seen.add(i)
        p = l.get("parent")
        r = True if p is None or p not in by_index else vis(p, seen)
        memo[i] = r
        return r

    return set(i for i in by_index if vis(i, set()))


def missing_render_meshes(rows, visible):
    """rows: list of {"id", "layer_index", "layer", "render_meshes": int} for breps and extrusions.
    visible: set of visible layer indexes (see visible_layers).
    Returns (ids, {layer path: count}) of objects on visible layers with no render mesh."""
    ids, by_layer = [], {}
    for r in rows:
        if r["layer_index"] in visible and r["render_meshes"] == 0:
            ids.append(r["id"])
            by_layer[r["layer"]] = by_layer.get(r["layer"], 0) + 1
    return ids, by_layer


# A face is near-horizontal when its unit normal Z is at least this (about 11 degrees off vertical).
FLAT_NORMAL_Z = 0.98


def face_normal_z(raw_nz, reversed_face):
    """Unit normal Z of a brep face as Rhino shows it. raw_nz comes from the underlying surface.
    The Flip and Dir commands toggle the face's OrientationIsReversed flag, not the surface,
    so the flag must be applied here."""
    return -raw_nz if reversed_face else raw_nz


def faces_down(faces, is_solid, limit=FLAT_NORMAL_Z):
    """faces: list of {"nz": raw surface normal Z (unit), "reversed": bool} of one brep.
    True when the brep is open, has at least one near-horizontal face, and every near-horizontal
    face points down. A closed solid is never flagged: its bottom face points down on purpose.
    Sloped faces are ignored. An open shell with faces up and faces down (for example a canopy
    with a top and a soffit) is not flagged."""
    if is_solid:
        return False
    flat = [face_normal_z(f["nz"], f["reversed"]) for f in faces]
    flat = [z for z in flat if abs(z) >= limit]
    return bool(flat) and all(z < 0 for z in flat)


def count_by_layer(rows):
    """rows: list of {"layer": path}. Returns {layer path: count}."""
    out = {}
    for r in rows:
        out[r["layer"]] = out.get(r["layer"], 0) + 1
    return out


def rank(findings):
    """Errors first, then warnings, then info; stable inside each level."""
    return sorted(findings, key=lambda f: SEVERITY_ORDER.get(f["severity"], 9))


def main(doc):
    import os
    import Rhino
    D = Rhino.DocObjects
    G = Rhino.Geometry
    max_items = int(INPUTS.get("max_items") or 50)

    unit = doc.ModelUnitSystem
    unit_name = str(unit)
    mpu = Rhino.RhinoMath.UnitScale(unit, Rhino.UnitSystem.Meters)
    tol = doc.ModelAbsoluteTolerance

    settings = D.ObjectEnumeratorSettings()
    settings.HiddenObjects = True
    settings.LockedObjects = True
    objs = list(doc.Objects.GetObjectList(settings))

    layers = []
    for l in doc.Layers:
        if l.IsDeleted:
            continue
        parent = doc.Layers.FindId(l.ParentLayerId)
        layers.append({"index": l.Index, "path": l.FullPath, "visible": bool(l.IsVisible),
                       "parent": parent.Index if parent is not None else None})
    path_by_index = dict((l["index"], l["path"]) for l in layers)
    visible = visible_layers(layers)

    def face_rows(brep):
        rows = []
        for face in brep.Faces:
            u = face.Domain(0).Mid
            v = face.Domain(1).Mid
            n = face.NormalAt(u, v)
            if n.Length == 0:
                continue
            rows.append({"nz": n.Z / n.Length, "reversed": bool(face.OrientationIsReversed)})
        return rows

    by_type, by_layer, counts = {}, {}, {}
    invalid, small, open_polys, default_objs = [], [], [], []
    mesh_rows, down_rows = [], []
    hidden = locked = 0
    top_refs = set()
    for o in objs:
        t = str(o.ObjectType)
        by_type[t] = by_type.get(t, 0) + 1
        li = o.Attributes.LayerIndex
        counts[li] = counts.get(li, 0) + 1
        lp = path_by_index.get(li, "?")
        by_layer[lp] = by_layer.get(lp, 0) + 1
        if lp == "Default":
            default_objs.append(str(o.Id))
        if o.IsHidden:
            hidden += 1
        if o.IsLocked:
            locked += 1
        g = o.Geometry
        if g is not None and not g.IsValid:
            invalid.append(str(o.Id))
        if g is not None:
            bb = g.GetBoundingBox(True)
            if bb.IsValid and is_small(bb.Diagonal.Length, tol):
                small.append(str(o.Id))
        if isinstance(g, G.Brep) and g.Faces.Count > 1 and not g.IsSolid:
            open_polys.append(str(o.Id))
        # Render meshes: GetMeshes only reads the meshes Rhino already has. It never makes new ones.
        if isinstance(g, (G.Brep, G.Extrusion)):
            mesh_rows.append({"id": str(o.Id), "layer_index": li, "layer": lp,
                              "render_meshes": len(o.GetMeshes(G.MeshType.Render) or [])})
        if isinstance(g, G.Brep) and li in visible and not g.IsSolid:
            if faces_down(face_rows(g), False):
                down_rows.append({"id": str(o.Id), "layer": lp})
        if isinstance(o, D.InstanceObject):
            top_refs.add(o.InstanceDefinition.Index)

    defs = {}
    for d in doc.InstanceDefinitions.GetList(True):
        nested = [x.InstanceDefinition.Index for x in d.GetObjects() if isinstance(x, D.InstanceObject)]
        defs[d.Index] = {"name": d.Name, "nested": nested}
    unused = unused_block_names(defs, top_refs)
    empties = empty_layers(layers, counts)

    findings = tolerance_findings(unit_name, tol, mpu)
    def add(code, severity, ids, message):
        if ids:
            findings.append({"code": code, "severity": severity, "count": len(ids),
                             "ids": ids[:max_items], "message": message})
    add("INVALID_GEOMETRY", "error", invalid, "Objects with invalid geometry. Run Check or ExtractBadSrf, then rebuild them.")
    add("SMALL_OBJECTS", "warn", small, "Objects smaller than 10 x tolerance. Often strays: SelSmall to review.")
    add("OPEN_POLYSURFACES", "info", open_polys, "Polysurfaces that are not closed solids. Fine for surfaces; a problem if a solid was meant (ShowEdges > Naked).")
    add("DEFAULT_LAYER_OBJECTS", "info", default_objs, "Objects on the Default layer. am-rhino-layer-cleanup can move them.")
    no_mesh, no_mesh_layers = missing_render_meshes(mesh_rows, visible)
    if no_mesh:
        findings.append({"code": "NO_RENDER_MESH", "severity": "error", "count": len(no_mesh),
                         "ids": no_mesh[:max_items], "by_layer": no_mesh_layers,
                         "message": "Polysurfaces and extrusions on visible layers with no render mesh (objects hidden with Hide are included). "
                                    "A mesh-only export drops them. Fix: show them in a shaded view, then save (not Save Small)."})
    if down_rows:
        findings.append({"code": "GROUND_FACES_DOWN", "severity": "warn", "count": len(down_rows),
                         "ids": [r["id"] for r in down_rows][:max_items], "by_layer": count_by_layer(down_rows),
                         "message": "Open surfaces on visible layers whose flat faces all point down. A web viewer shows them as pits. "
                                    "Check each one with Dir, then use Flip. A soffit can point down on purpose."})
    if empties:
        findings.append({"code": "EMPTY_LAYERS", "severity": "info", "count": len(empties),
                         "paths": empties[:max_items], "message": "Layers with no objects. am-rhino-layer-cleanup can delete them."})
    if unused:
        findings.append({"code": "UNUSED_BLOCKS", "severity": "info", "count": len(unused),
                         "names": unused[:max_items], "message": "Block definitions placed nowhere. Purge removes them."})

    size = None
    if doc.Path and os.path.exists(doc.Path):
        size = os.path.getsize(doc.Path)
    return {
        "status": "ok",
        "document": doc.Name or "(unsaved)",
        "file_size_mb": round(size / 1048576.0, 2) if size is not None else None,
        "units": unit_name, "absolute_tolerance": tol,
        "angle_tolerance_deg": doc.ModelAngleToleranceDegrees,
        "object_count": len(objs), "hidden": hidden, "locked": locked,
        "by_type": by_type, "by_layer": by_layer,
        "layer_count": len(layers), "block_definitions": len(defs),
        "findings": rank(findings),
    }


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))
    except Exception as ex:  # report, never crash silently
        import traceback
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex),
                          "traceback": traceback.format_exc()}))
