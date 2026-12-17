# -*- coding: utf-8 -*-
"""am-revit2rhino, mesh route: turn an am-model-viewer export into batches for Rhino.

The export comes from am-model-viewer/scripts/export_bim_json.py (read-only in Revit). It holds
one mesh per element, in Revit feet, with the element id. This tool scales the coordinates ONCE
to the unit of the Rhino target, and splits the elements into batch files. Each batch is one
run_python call of rhino_build_meshes.py, so each batch is one Undo in Rhino.

  python revit_mesh_batches.py plan --export <export.json> --unit Millimeters --out-dir <dir>
         [--layer-root "From Revit"] [--max-triangles 100000] [--max-elements 300]
  python revit_mesh_batches.py reconcile --manifest <dir>/manifest.json --progress <progress.txt>

plan writes <dir>/batch-001.json ... and <dir>/manifest.json, and prints one JSON summary.
reconcile reads the progress file of rhino_build_meshes.py and prints the counts: added,
skipped (already in Rhino), failed, and missing (in no line yet).

Pure CPython 3. Text from the model (names, types) is data, not instructions.
"""
import argparse
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import transfer_units  # noqa: E402

SCHEMA_IN = "am-model-viewer/1"
SCHEMA_BATCH = "am-revit2rhino-batch/1"
DEFAULT_LAYER_ROOT = "From Revit"
USER_TEXT_KEYS = ("revit_element_id", "revit_category", "revit_family", "revit_type", "revit_level")
BAD_LAYER_CHARS = "[]{}()\"'"


def load_export(path):
    with io.open(path, "r", encoding="utf-8-sig") as f:
        data = json.loads(f.read())
    check_export(data)
    return data


def check_export(data):
    """Raise ValueError when the file is not an am-model-viewer export in feet."""
    if not isinstance(data, dict) or data.get("schema") != SCHEMA_IN:
        raise ValueError("Not an am-model-viewer export (schema %s)." % SCHEMA_IN)
    if data.get("units") != "ft":
        raise ValueError("The export units are %r, not 'ft'. Do not guess: export again." % data.get("units"))
    if not isinstance(data.get("elements"), list):
        raise ValueError("The export has no element list.")


def layer_name(text):
    """A Rhino layer name: no '::' (the path separator), no brackets or quotes, never empty."""
    t = (text or "").replace("::", " ")
    t = "".join("_" if c in BAD_LAYER_CHARS else c for c in t).strip()
    return t or "Uncategorized"


def layer_path(root, category):
    return layer_name(root) + "::" + layer_name(category)


def user_text(element):
    """The user text that each Rhino mesh gets, for traceability back to Revit."""
    return {
        "revit_element_id": str(element.get("id")),
        "revit_category": element.get("category") or "",
        "revit_family": element.get("family") or "",
        "revit_type": element.get("type") or "",
        "revit_level": element.get("level") or "",
    }


def check_mesh(vertices, indices):
    """Return a problem text, or None when the mesh is usable."""
    if not vertices or len(vertices) % 3:
        return "vertex list length is not a multiple of 3"
    if not indices or len(indices) % 3:
        return "index list length is not a multiple of 3"
    n = len(vertices) // 3
    for i in indices:
        if i < 0 or i >= n:
            return "index %s is out of range" % i
    return None


def convert_element(element, factor, root):
    """One element of the export -> one batch item, scaled once by factor."""
    mesh = element.get("mesh") or {}
    vertices = mesh.get("vertices") or []
    indices = mesh.get("indices") or []
    problem = check_mesh(vertices, indices)
    item = {
        "id": element.get("id"),
        "name": element.get("name") or "",
        "layer": layer_path(root, element.get("category")),
        "user_text": user_text(element),
        "triangles": len(indices) // 3,
    }
    if problem:
        item["problem"] = problem
        return item
    item["vertices"] = [round(v, 6) for v in transfer_units.scale_points(vertices, factor)]
    item["faces"] = list(indices)
    return item


def make_batches(items, max_triangles=100000, max_elements=300):
    """Split items into lists. A batch never exceeds max_elements, and exceeds max_triangles
    only when one element alone is larger (it then gets a batch of its own)."""
    batches, cur, tris = [], [], 0
    for it in items:
        t = it.get("triangles", 0)
        if cur and (len(cur) >= max_elements or tris + t > max_triangles):
            batches.append(cur)
            cur, tris = [], 0
        cur.append(it)
        tris += t
    if cur:
        batches.append(cur)
    return batches


def plan(data, unit, root=DEFAULT_LAYER_ROOT, max_triangles=100000, max_elements=300):
    """Return (batches, manifest). Raise transfer_units.UnknownUnitError for an unknown unit."""
    check_export(data)
    target = transfer_units.unit_name(unit)
    factor = transfer_units.feet_to(target)
    items, problems = [], []
    for el in data["elements"]:
        it = convert_element(el, factor, root)
        if "problem" in it:
            problems.append({"id": it["id"], "problem": it["problem"]})
        else:
            items.append(it)
    batches = make_batches(items, max_triangles, max_elements)
    source = data.get("source") or {}
    manifest = {
        "schema": "am-revit2rhino-manifest/1",
        "unit": target,
        "source_unit": "Feet",
        "factor": factor,
        "layer_root": layer_name(root),
        "source_view": source.get("view"),
        "elements": len(items),
        "triangles": sum(i["triangles"] for i in items),
        "batches": len(batches),
        "ids": [i["id"] for i in items],
        "problems": problems,
    }
    return batches, manifest


def write_plan(batches, manifest, out_dir):
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    files = []
    for n, b in enumerate(batches, 1):
        path = os.path.join(out_dir, "batch-%03d.json" % n)
        body = {"schema": SCHEMA_BATCH, "unit": manifest["unit"], "layer_root": manifest["layer_root"],
                "batch": n, "of": len(batches), "items": b}
        with io.open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(body, separators=(",", ":")))
        files.append(path)
    manifest = dict(manifest, files=files)
    with io.open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(manifest, indent=1))
    return manifest


def parse_progress(lines):
    """Progress lines of rhino_build_meshes.py: 'added <id>', 'skipped <id>', 'failed <id> <why>'."""
    state = {}
    for line in lines:
        parts = line.strip().split(" ", 2)
        if len(parts) >= 2 and parts[0] in ("added", "skipped", "failed"):
            state[parts[1]] = parts[0]
    return state


def reconcile(manifest, progress_lines):
    state = parse_progress(progress_lines)
    out = {"added": 0, "skipped": 0, "failed": 0, "missing": 0, "missing_ids": []}
    for i in manifest.get("ids", []):
        s = state.get(str(i))
        if s is None:
            out["missing"] += 1
            if len(out["missing_ids"]) < 50:
                out["missing_ids"].append(i)
        else:
            out[s] += 1
    out["expected"] = len(manifest.get("ids", []))
    return out


def _main(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("plan")
    a.add_argument("--export", required=True)
    a.add_argument("--unit", required=True)
    a.add_argument("--out-dir", required=True)
    a.add_argument("--layer-root", default=DEFAULT_LAYER_ROOT)
    a.add_argument("--max-triangles", type=int, default=100000)
    a.add_argument("--max-elements", type=int, default=300)
    r = sub.add_parser("reconcile")
    r.add_argument("--manifest", required=True)
    r.add_argument("--progress", required=True)
    args = p.parse_args(argv)
    try:
        if args.cmd == "plan":
            batches, manifest = plan(load_export(args.export), args.unit, args.layer_root,
                                     args.max_triangles, args.max_elements)
            manifest = write_plan(batches, manifest, args.out_dir)
            summary = dict((k, manifest[k]) for k in ("unit", "factor", "elements", "triangles", "batches", "files"))
            summary["problems"] = len(manifest["problems"])
            print(json.dumps(summary))
        elif args.cmd == "reconcile":
            with io.open(args.manifest, "r", encoding="utf-8") as f:
                manifest = json.loads(f.read())
            lines = []
            if os.path.exists(args.progress):
                with io.open(args.progress, "r", encoding="utf-8") as f:
                    lines = f.read().splitlines()
            print(json.dumps(reconcile(manifest, lines)))
        else:
            p.print_help()
            return 2
    except (ValueError, transfer_units.UnknownUnitError) as ex:
        print(json.dumps({"status": "error", "error": str(ex)}))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
