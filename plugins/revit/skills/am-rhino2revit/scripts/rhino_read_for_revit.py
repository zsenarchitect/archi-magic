# -*- coding: utf-8 -*-
"""am-rhino2revit: read Rhino objects as triangle meshes for Revit. READ-ONLY.

Run with the rhino-mcp tool run_python. Put the inputs first:
  INPUTS = {"out_path": "C:/work/am-rhino2revit/rhino.json",   absolute; the full read goes here
            "layer": None,          a layer full path (sublayers included), or None for the selection
            "max_objects": 500}
It reads the selected objects (or the objects on one layer) and makes a triangle mesh of each one
in memory. It adds, changes and deletes nothing in the document.
  - Mesh: used as it is.
  - Polysurface, surface, extrusion: its render mesh when it has one, else a new mesh from
    Mesh.CreateFromBrep (in memory only).
  - SubD: Mesh.CreateFromSubD.
  - Block instances, curves, points, text and the rest: skipped and counted (not supported).
Quads become two triangles. The coordinates stay in the document unit: the plan step scales
them once to Revit feet.

Each object keeps its Rhino id. When it has user text revit_element_id (it came from Revit
through am-revit2rhino), that id is kept as source_revit_id.

The file: {"schema": "am-rhino2revit-read/1", "document", "unit", "objects": [{"rhino_id", "name",
"layer", "source_revit_id", "vertices": [x, y, z, ...], "faces": [i, j, k, ...]}], "skipped": {...}}
Prints ONE line: AM_RESULT {"status", "out_path", "unit", "objects", "triangles", "skipped"}.

The pure helpers have no Rhino import, so tests load this file with plain Python.
The Rhino part runs only when __rhino_doc__ exists.
"""
import io
import json
import os

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "
SCHEMA = "am-rhino2revit-read/1"


def plain_unit(value):
    return str(value).split(".")[-1]


def split_faces(faces):
    """faces: [(a, b, c, d)] with d == c for a triangle. Return a flat triangle index list."""
    out = []
    for a, b, c, d in faces:
        out.extend([a, b, c])
        if d != c:
            out.extend([a, c, d])
    return out


def on_layer(full_path, layer):
    return full_path == layer or full_path.startswith(layer + "::")


def check_inputs(inp):
    out = (inp or {}).get("out_path")
    if not out or not (os.path.isabs(out) or out[1:3] in (":/", ":\\") or out.startswith("\\\\")):
        raise ValueError("INPUTS.out_path must be an absolute .json path.")
    return out, (inp or {}).get("layer"), int((inp or {}).get("max_objects") or 500)


def _mesh_of(obj):
    import Rhino
    G = Rhino.Geometry
    geo = obj.Geometry
    if isinstance(geo, G.Mesh):
        return geo
    if isinstance(geo, (G.Brep, G.Extrusion, G.Surface)):
        meshes = list(obj.GetMeshes(G.MeshType.Render) or [])
        if not meshes:
            brep = geo if isinstance(geo, G.Brep) else geo.ToBrep()
            meshes = list(G.Mesh.CreateFromBrep(brep, G.MeshingParameters.Default) or [])
        if not meshes:
            return None
        joined = G.Mesh()
        for m in meshes:
            joined.Append(m)
        return joined
    if isinstance(geo, G.SubD):
        return G.Mesh.CreateFromSubD(geo, 2)
    return None


def main(doc):
    import Rhino
    out_path, layer, max_objects = check_inputs(INPUTS)
    if layer:
        settings = Rhino.DocObjects.ObjectEnumeratorSettings()
        settings.HiddenObjects = True
        settings.LockedObjects = True
        objs = [o for o in doc.Objects.GetObjectList(settings)
                if on_layer(doc.Layers[o.Attributes.LayerIndex].FullPath, layer)]
    else:
        objs = list(doc.Objects.GetSelectedObjects(False, False))
    if not objs:
        return {"status": "nothing_selected", "error": "No objects selected (or none on the layer)."}
    if len(objs) > max_objects:
        return {"status": "too_many", "count": len(objs), "max_objects": max_objects,
                "error": "Select fewer objects, or send them in parts."}
    skipped = {}
    rows = []
    triangles = 0
    for o in objs:
        mesh = _mesh_of(o)
        if mesh is None or mesh.Faces.Count == 0:
            k = plain_unit(o.ObjectType)
            skipped[k] = skipped.get(k, 0) + 1
            continue
        verts = []
        for v in mesh.Vertices:
            verts.extend([float(v.X), float(v.Y), float(v.Z)])
        faces = split_faces([(f.A, f.B, f.C, f.D) for f in mesh.Faces])
        triangles += len(faces) // 3
        rows.append({"rhino_id": str(o.Id), "name": o.Attributes.Name or "",
                     "layer": doc.Layers[o.Attributes.LayerIndex].FullPath,
                     "source_revit_id": o.Attributes.GetUserString("revit_element_id") or None,
                     "vertices": verts, "faces": faces})
    data = {"schema": SCHEMA, "document": doc.Name or "(unsaved)", "unit": plain_unit(doc.ModelUnitSystem),
            "objects": rows, "skipped": skipped}
    with io.open(out_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, separators=(",", ":"), ensure_ascii=True))
    return {"status": "ok", "out_path": out_path, "unit": data["unit"], "objects": len(rows),
            "triangles": triangles, "skipped": skipped}


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))  # noqa: F821
    except Exception as ex:
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex)}))
