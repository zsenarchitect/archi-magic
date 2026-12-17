# -*- coding: utf-8 -*-
"""am-revit2rhino, mesh route: add one batch of Revit meshes to Rhino 8. This CHANGES a document.

Run with the rhino-mcp tool run_python (the user approves the call). Put the inputs first:
  INPUTS = {"batch_path": "C:/work/am-revit2rhino/mesh/batch-001.json",
            "progress_path": "C:/work/am-revit2rhino/mesh/progress.txt",
            "target_path": None}   None: the open document. A full .3dm path: write into that
                                   file (headless; it must not be open in Rhino).
The batch is made by revit_mesh_batches.py. Its coordinates are already in the target unit.
The script refuses when the document unit differs from the batch unit: it never scales again.

Each mesh goes on layer <root>::<Revit category> and gets user text: revit_element_id,
revit_category, revit_family, revit_type, revit_level. An element whose revit_element_id is
already under the layer root is skipped, so a batch can run again after a timeout.
In the open document one batch is one undo record ("am-revit2rhino meshes <n>").

Progress file: one line per element: "added <id>", "skipped <id>", "failed <id> <why>",
then "done batch <n>". Read it from Claude's side after a timeout (references/rhino-gotchas.md).

Prints ONE line: AM_RESULT {json}
  {"status": "ok", "document", "unit", "batch", "added", "skipped", "failed", "written"}
  or {"status": "units_differ" | "locked" | "bad_inputs" | "error", ...}

The pure helpers have no Rhino import, so tests load this file with plain Python.
The Rhino part runs only when __rhino_doc__ exists.
"""
import io
import json
import os

INPUTS = globals().get("INPUTS") or {}
RESULT_PREFIX = "AM_RESULT "
ID_KEY = "revit_element_id"


def plain_unit(value):
    return str(value).split(".")[-1]


def triangles(faces):
    """[i0, i1, i2, i3, ...] -> [(i0, i1, i2), ...]. Drops a triangle with a repeated vertex."""
    out = []
    for k in range(0, len(faces) - 2, 3):
        a, b, c = faces[k], faces[k + 1], faces[k + 2]
        if a != b and b != c and a != c:
            out.append((a, b, c))
    return out


def layer_chain(path):
    """'From Revit::Walls' -> ['From Revit', 'From Revit::Walls'] (parents first)."""
    parts = path.split("::")
    return ["::".join(parts[:i + 1]) for i in range(len(parts))]


def to_skip(items, existing_ids):
    """Ids of batch items that are already in the document."""
    have = set(str(i) for i in existing_ids)
    return [it["id"] for it in items if str(it["id"]) in have]


def _line(path, text):
    if not path:
        return
    with io.open(path, "a", encoding="utf-8") as f:
        f.write(u"%s\n" % text)


def _layer_index(doc, path, cache):
    import Rhino
    if path in cache:
        return cache[path]
    parent_id = None
    index = -1
    for full in layer_chain(path):
        index = doc.Layers.FindByFullPath(full, -1)
        if index < 0:
            layer = Rhino.DocObjects.Layer()
            layer.Name = full.split("::")[-1]
            if parent_id is not None:
                layer.ParentLayerId = parent_id
            index = doc.Layers.Add(layer)
        parent_id = doc.Layers[index].Id
    cache[path] = index
    return index


def _existing_ids(doc, root):
    import Rhino
    settings = Rhino.DocObjects.ObjectEnumeratorSettings()
    settings.HiddenObjects = True
    settings.LockedObjects = True
    out = set()
    prefix = root + "::"
    for o in doc.Objects.GetObjectList(settings):
        value = o.Attributes.GetUserString(ID_KEY)
        if not value:
            continue
        layer = doc.Layers[o.Attributes.LayerIndex].FullPath
        if layer == root or layer.startswith(prefix):
            out.add(value)
    return out


def _add_items(doc, batch, progress):
    import Rhino
    items = batch["items"]
    skip = set(str(i) for i in to_skip(items, _existing_ids(doc, batch["layer_root"])))
    cache = {}
    added = skipped = failed = 0
    for it in items:
        key = str(it["id"])
        if key in skip:
            skipped += 1
            _line(progress, "skipped " + key)
            continue
        try:
            mesh = Rhino.Geometry.Mesh()
            v = it["vertices"]
            for k in range(0, len(v), 3):
                mesh.Vertices.Add(v[k], v[k + 1], v[k + 2])
            for a, b, c in triangles(it["faces"]):
                mesh.Faces.AddFace(a, b, c)
            mesh.Normals.ComputeNormals()
            mesh.Compact()
            if not mesh.IsValid or mesh.Faces.Count == 0:
                raise ValueError("mesh is not valid")
            attrs = Rhino.DocObjects.ObjectAttributes()
            attrs.LayerIndex = _layer_index(doc, it["layer"], cache)
            attrs.Name = it.get("name") or ""
            for k2, val in sorted(it["user_text"].items()):
                attrs.SetUserString(k2, val)
            import System
            if doc.Objects.AddMesh(mesh, attrs) == System.Guid.Empty:
                raise ValueError("AddMesh failed")
            added += 1
            _line(progress, "added " + key)
        except Exception as ex:
            failed += 1
            _line(progress, "failed %s %s" % (key, ex))
    return added, skipped, failed


def main(doc):
    import Rhino
    batch_path = INPUTS.get("batch_path")
    progress = INPUTS.get("progress_path")
    target = INPUTS.get("target_path")
    if not batch_path or not os.path.isfile(batch_path):
        return {"status": "bad_inputs", "error": "INPUTS.batch_path is missing or not found."}
    with io.open(batch_path, "r", encoding="utf-8") as f:
        batch = json.loads(f.read())
    if batch.get("schema") != "am-revit2rhino-batch/1":
        return {"status": "bad_inputs", "error": "Not an am-revit2rhino batch file."}
    unit = batch["unit"]
    _line(progress, "started batch %s" % batch.get("batch"))

    if target is None:
        doc_unit = plain_unit(doc.ModelUnitSystem)
        if doc_unit != unit:
            return {"status": "units_differ", "document_unit": doc_unit, "batch_unit": unit,
                    "error": "The document is in %s and the batch in %s. Nothing was added." % (doc_unit, unit)}
        serial = doc.BeginUndoRecord("am-revit2rhino meshes %s" % batch.get("batch"))
        try:
            added, skipped, failed = _add_items(doc, batch, progress)
        finally:
            doc.EndUndoRecord(serial)
        doc.Views.Redraw()
        _line(progress, "done batch %s" % batch.get("batch"))
        return {"status": "ok", "document": doc.Name or "(unsaved)", "unit": doc_unit, "batch": batch.get("batch"),
                "added": added, "skipped": skipped, "failed": failed, "written": None}

    if os.path.exists(target + ".rhl"):
        return {"status": "locked", "error": "The target file is open in Rhino (%s.rhl exists). Nothing was written." % target}
    if os.path.exists(target):
        hdoc = Rhino.RhinoDoc.OpenHeadless(target)
    else:
        hdoc = Rhino.RhinoDoc.CreateHeadless(None)
        hdoc.AdjustModelUnitSystem(getattr(Rhino.UnitSystem, unit), False)
    try:
        doc_unit = plain_unit(hdoc.ModelUnitSystem)
        if doc_unit != unit:
            return {"status": "units_differ", "document_unit": doc_unit, "batch_unit": unit,
                    "error": "The target file is in %s and the batch in %s. Nothing was written." % (doc_unit, unit)}
        added, skipped, failed = _add_items(hdoc, batch, progress)
        opts = Rhino.FileIO.FileWriteOptions()
        opts.IncludeRenderMeshes = True
        opts.SuppressDialogBoxes = True
        written = hdoc.Write3dmFile(target, opts)
    finally:
        hdoc.Dispose()
    _line(progress, "done batch %s" % batch.get("batch"))
    return {"status": "ok" if written else "error", "document": os.path.basename(target), "unit": unit,
            "batch": batch.get("batch"), "added": added, "skipped": skipped, "failed": failed,
            "written": target if written else None}


if "__rhino_doc__" in globals():
    try:
        print(RESULT_PREFIX + json.dumps(main(__rhino_doc__)))  # noqa: F821
    except Exception as ex:
        print(RESULT_PREFIX + json.dumps({"status": "error", "error": "%s: %s" % (type(ex).__name__, ex)}))
