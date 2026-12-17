# -*- coding: utf-8 -*-
"""am-rhino2revit EXECUTE step: make one DirectShape per planned Rhino object (run_modify).

Run it twice, as am-safe-change step 7 says: first with dry_run true, then for real. The real
run shows the user Revit's Keep/Discard prompt. Everything is ONE transaction, so Keep or
Discard covers the whole send.

inputs: {"plan_path": "C:/work/am-rhino2revit/plan.json"}   (absolute; made by rhino2revit_plan.py)

Stale-state guard: before it changes anything, it counts the DirectShapes with the plan's
ApplicationId. When the count is not the plan's expected_existing, it stops with
"Model changed since the preview" and changes nothing. It also stops when the plan is blocked.

Each element: TessellatedShapeBuilder (one open face set, one face per triangle, target
AnyGeometry, fallback Mesh), DirectShape.CreateElement in the plan's category,
ApplicationId = the plan's application_id, ApplicationDataId = the Rhino id, and the Rhino
object name (when it has one) as the element name. Coordinates are already in Revit feet.

result = {"document", "category", "rows": [{"rhino_id", "id", "status", "faces"}],
          "created": n, "build_issues": n}
status is "created" for each element made. An error stops the run and rolls back all of it.
Runs under IronPython 2.7 and CPython 3 (no f-strings).

The pure helpers have no Revit import, so tests load this file with plain Python.
"""
import io
import json
import os


def load_plan(path):
    if not path or not (os.path.isabs(path) or path[1:3] in (":/", ":\\") or path.startswith("\\\\")):
        raise ValueError("inputs.plan_path must be an absolute path.")
    with io.open(path, "r", encoding="utf-8-sig") as f:
        plan = json.loads(f.read())
    check_plan(plan)
    return plan


def check_plan(plan):
    if plan.get("schema") != "am-rhino2revit-plan/1":
        raise ValueError("Not an am-rhino2revit plan file.")
    if plan.get("blocked"):
        raise ValueError("The plan is BLOCKED. Decide its blocking warnings first.")
    if not plan.get("objects"):
        raise ValueError("The plan has no objects. Nothing to apply.")


def triangle_points(vertices, faces):
    """Yield [(x, y, z) * 3] for each triangle."""
    for k in range(0, len(faces) - 2, 3):
        yield [tuple(vertices[3 * faces[k + j]:3 * faces[k + j] + 3]) for j in range(3)]


def _run(doc, inp):
    from pyrevit.api import DB
    from System.Collections.Generic import List

    plan = load_plan((inp or {}).get("plan_path"))
    app_id = plan["application_id"]
    count = 0
    for ds in DB.FilteredElementCollector(doc).OfClass(DB.DirectShape):
        if ds.ApplicationId == app_id:
            count += 1
    if count != int(plan["expected_existing"]):
        raise ValueError("Model changed since the preview: %d archi-magic DirectShapes now, %d in the plan. "
                         "Read and preview again." % (count, int(plan["expected_existing"])))
    cat_id = DB.ElementId(getattr(DB.BuiltInCategory, plan["built_in_category"]))
    if not DB.DirectShape.IsValidCategoryId(cat_id, doc):
        raise ValueError("Revit does not accept DirectShapes in category " + plan["category"])

    rows = []
    issues = 0
    t = DB.Transaction(doc, "Send Rhino objects to Revit (%d)" % len(plan["objects"]))
    t.Start()
    try:
        for o in plan["objects"]:
            builder = DB.TessellatedShapeBuilder()
            builder.OpenConnectedFaceSet(False)
            faces = 0
            for tri in triangle_points(o["vertices"], o["faces"]):
                loop = List[DB.XYZ]()
                for p in tri:
                    loop.Add(DB.XYZ(p[0], p[1], p[2]))
                builder.AddFace(DB.TessellatedFace(loop, DB.ElementId.InvalidElementId))
                faces += 1
            builder.CloseConnectedFaceSet()
            builder.Target = DB.TessellatedShapeBuilderTarget.AnyGeometry
            builder.Fallback = DB.TessellatedShapeBuilderFallback.Mesh
            builder.Build()
            built = builder.GetBuildResult()
            if built.Outcome == DB.TessellatedShapeBuilderOutcome.Nothing:
                raise ValueError("Revit could not build a shape for Rhino object " + o["rhino_id"])
            if built.Issues is not None and built.Issues.Count:
                issues += built.Issues.Count
            ds = DB.DirectShape.CreateElement(doc, cat_id)
            ds.ApplicationId = app_id
            ds.ApplicationDataId = o["rhino_id"]
            ds.SetShape(built.GetGeometricalObjects())
            if o.get("name"):
                ds.SetName(o["name"])
            try:
                new_id = int(ds.Id.Value)
            except AttributeError:
                new_id = int(ds.Id.IntegerValue)
            rows.append({"rhino_id": o["rhino_id"], "id": new_id, "status": "created", "faces": faces})
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return {"document": doc.Title, "category": plan["category"], "rows": rows,
            "created": len(rows), "build_issues": issues}


if "doc" in globals() and "inputs" in globals():
    result = _run(doc, inputs)  # noqa: F821 (run_modify globals)
