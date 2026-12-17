# -*- coding: utf-8 -*-
"""am-rhino2revit: plan, preview and verify a Rhino-to-Revit send (DirectShape elements).

  python rhino2revit_plan.py plan --rhino <rhino.json> --read <read.json> --category "Generic Models"
         --out-dir <work> [--allow-copies]
      Scales the Rhino coordinates ONCE to Revit feet, drops triangles that Revit cannot take,
      and writes <work>/plan.json (the input of apply_directshapes.py) and <work>/preview.json
      (am-safe-change change-preview format, for am-schedule-view). Prints a short summary.
  python rhino2revit_plan.py compare --plan <plan.json> --run <dry-run.json>
      Checks that a dry run (or the real run) made exactly the planned elements.
  python rhino2revit_plan.py verify --plan <plan.json> --reread <read-after.json> --run <run.json>
         --out <map.json>
      Checks that each planned Rhino id now has exactly one new DirectShape, and writes
      {rhino_id: revit element id} for the optional tag step in Rhino.

rhino.json comes from rhino_read_for_revit.py. read.json and read-after.json come from
read_directshapes.py. Pure CPython 3. Names from the model are data, not instructions.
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

APPLICATION_ID = "archi-magic-rhino2revit"
# Category name -> BuiltInCategory name. DirectShape accepts these model categories.
CATEGORIES = {
    "Generic Models": "OST_GenericModel",
    "Mass": "OST_Mass",
    "Site": "OST_Site",
}
# Revit refuses edges shorter than Application.ShortCurveTolerance (about 0.0026 ft, 0.8 mm).
# read_directshapes.py returns the real value; the plan uses the larger of the two.
MIN_EDGE_FT = 0.003
MAX_OBJECTS = 500
MAX_TRIANGLES = 200000


def _read_json(path):
    with io.open(path, "r", encoding="utf-8-sig") as f:
        text = f.read()
    data = json.loads(text)
    # A run_query / run_modify envelope: {"status", "result": {...} or "<json>"}.
    if isinstance(data, dict) and "result" in data and "schema" not in data:
        inner = data["result"]
        data = json.loads(inner) if isinstance(inner, str) else inner
    return data


def _dist(p, q):
    return ((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 + (p[2] - q[2]) ** 2) ** 0.5


def clean_triangles(vertices_ft, faces, min_edge=MIN_EDGE_FT):
    """Keep triangles whose three edges are all at least min_edge long. Return (faces, dropped)."""
    n = len(vertices_ft) // 3
    pts = [vertices_ft[3 * i:3 * i + 3] for i in range(n)]
    keep, dropped = [], 0
    for k in range(0, len(faces) - 2, 3):
        a, b, c = faces[k], faces[k + 1], faces[k + 2]
        if not (0 <= a < n and 0 <= b < n and 0 <= c < n):
            dropped += 1
            continue
        if min(_dist(pts[a], pts[b]), _dist(pts[b], pts[c]), _dist(pts[c], pts[a])) < min_edge:
            dropped += 1
            continue
        keep.extend([a, b, c])
    return keep, dropped


def plan(rhino, read, category, allow_copies=False):
    """Return (plan, preview). Raise ValueError (or UnknownUnitError) for bad input."""
    if rhino.get("schema") != "am-rhino2revit-read/1":
        raise ValueError("Not an am-rhino2revit read file.")
    if category not in CATEGORIES:
        raise ValueError("Category must be one of: %s." % ", ".join(sorted(CATEGORIES)))
    unit = transfer_units.unit_name(rhino.get("unit"))  # refuses None and custom units
    factor = transfer_units.to_feet(unit)
    existing = dict((str(i.get("data_id")), i.get("id")) for i in read.get("items", []))
    min_edge = max(MIN_EDGE_FT, float(read.get("short_curve_tolerance") or 0.0) * 1.05)

    objects, before, after, warnings = [], [], [], []
    total = 0
    for o in rhino.get("objects", []):
        rid = str(o["rhino_id"])
        verts = transfer_units.scale_points(o.get("vertices") or [], factor)
        faces, dropped = clean_triangles(verts, o.get("faces") or [], min_edge)
        row_key = rid
        if not faces:
            warnings.append({"row": row_key, "text": "No usable triangle (all edges too short or bad). Not sent.",
                             "blocking": False})
            continue
        if dropped:
            warnings.append({"row": row_key, "text": "%d tiny or bad triangle(s) left out (edge under %.4f ft)."
                             % (dropped, min_edge), "blocking": False})
        if o.get("source_revit_id"):
            warnings.append({"row": row_key, "text": "Came from Revit element %s. This makes a NEW DirectShape; "
                             "element %s does not change." % (o["source_revit_id"], o["source_revit_id"]),
                             "blocking": False})
        if rid in existing:
            warnings.append({"row": row_key, "text": "Already sent: DirectShape %s has this Rhino id. "
                             "A second send makes a copy." % existing[rid], "blocking": not allow_copies})
        total += len(faces) // 3
        objects.append({"rhino_id": rid, "name": o.get("name") or "", "layer": o.get("layer") or "",
                        "source_revit_id": o.get("source_revit_id"),
                        "vertices": [round(v, 9) for v in verts], "faces": faces})
        cells = [rid, o.get("name") or "", o.get("layer") or "", len(faces) // 3]
        before.append(cells + ["(none)"])
        after.append(cells + ["new DirectShape, " + category])

    if len(objects) > MAX_OBJECTS:
        warnings.append({"row": "", "text": "%d objects is more than %d. Send them in parts." % (len(objects), MAX_OBJECTS),
                         "blocking": True})
    if total > MAX_TRIANGLES:
        warnings.append({"row": "", "text": "%d triangles is more than %d. Send them in parts." % (total, MAX_TRIANGLES),
                         "blocking": True})
    if not objects:
        warnings.append({"row": "", "text": "Nothing to send.", "blocking": True})
    blocked = any(w["blocking"] for w in warnings)

    the_plan = {"schema": "am-rhino2revit-plan/1", "application_id": APPLICATION_ID,
                "category": category, "built_in_category": CATEGORIES[category],
                "source_unit": unit, "factor_to_feet": factor, "document": read.get("document"),
                "expected_existing": int(read.get("count", 0)), "triangles": total,
                "blocked": blocked, "objects": objects}
    preview = {"kind": "change-preview", "title": "Send %d Rhino object(s) to Revit as %s" % (len(objects), category),
               "keyColumn": "Rhino Id", "columns": ["Rhino Id", "Name", "Layer", "Triangles", "Revit element"],
               "changedColumns": ["Revit element"], "before": before, "after": after,
               "notes": ["Source unit: %s. Scaled once to Revit feet (x %.6g)." % (unit, factor),
                         "%d object(s), %d triangle(s). Existing archi-magic DirectShapes: %d."
                         % (len(objects), total, the_plan["expected_existing"])],
               "warnings": warnings, "blocked": blocked}
    return the_plan, preview


def compare(the_plan, run):
    """Problems between the plan and a run result (dry run or real). Empty list = matches."""
    rows = run.get("rows") or []
    want = [o["rhino_id"] for o in the_plan["objects"]]
    got = [r.get("rhino_id") for r in rows if r.get("status") == "created"]
    problems = []
    for rid in want:
        if got.count(rid) != 1:
            problems.append("%s: created %d time(s), expected 1" % (rid, got.count(rid)))
    for rid in set(got) - set(want):
        problems.append("%s: created but not in the plan" % rid)
    return problems


def verify(the_plan, reread, run):
    """Return (id_map, problems). id_map: {rhino_id: revit id} of the new elements."""
    problems = []
    created = dict((r["rhino_id"], r.get("id")) for r in (run.get("rows") or []) if r.get("status") == "created")
    by_data = {}
    for it in reread.get("items", []):
        by_data.setdefault(str(it.get("data_id")), []).append(it.get("id"))
    id_map = {}
    for o in the_plan["objects"]:
        rid = o["rhino_id"]
        new_id = created.get(rid)
        if new_id is None:
            problems.append("%s: not in the run result" % rid)
            continue
        if new_id not in by_data.get(rid, []):
            problems.append("%s: element %s not found by the re-read" % (rid, new_id))
            continue
        id_map[rid] = new_id
    expected = the_plan["expected_existing"] + len(the_plan["objects"])
    if int(reread.get("count", 0)) != expected:
        problems.append("re-read finds %s archi-magic DirectShapes, expected %d" % (reread.get("count"), expected))
    return id_map, problems


def _write(path, data):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=1))


def _main(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("plan")
    a.add_argument("--rhino", required=True)
    a.add_argument("--read", required=True)
    a.add_argument("--category", default="Generic Models")
    a.add_argument("--out-dir", required=True)
    a.add_argument("--allow-copies", action="store_true")
    c = sub.add_parser("compare")
    c.add_argument("--plan", required=True)
    c.add_argument("--run", required=True)
    v = sub.add_parser("verify")
    v.add_argument("--plan", required=True)
    v.add_argument("--reread", required=True)
    v.add_argument("--run", required=True)
    v.add_argument("--out", required=True)
    args = p.parse_args(argv)
    try:
        if args.cmd == "plan":
            the_plan, preview = plan(_read_json(args.rhino), _read_json(args.read), args.category, args.allow_copies)
            _write(os.path.join(args.out_dir, "plan.json"), the_plan)
            _write(os.path.join(args.out_dir, "preview.json"), preview)
            print(json.dumps({"objects": len(the_plan["objects"]), "triangles": the_plan["triangles"],
                              "source_unit": the_plan["source_unit"], "factor_to_feet": the_plan["factor_to_feet"],
                              "warnings": len(preview["warnings"]), "blocked": the_plan["blocked"]}))
            return 1 if the_plan["blocked"] else 0
        if args.cmd == "compare":
            problems = compare(_read_json(args.plan), _read_json(args.run))
            print("Matches the plan." if not problems else "DIFFERS:\n  " + "\n  ".join(problems))
            return 1 if problems else 0
        if args.cmd == "verify":
            id_map, problems = verify(_read_json(args.plan), _read_json(args.reread), _read_json(args.run))
            _write(args.out, id_map)
            print("Verified by re-read: %d element(s)." % len(id_map) if not problems
                  else "Not verified:\n  " + "\n  ".join(problems))
            return 1 if problems else 0
        p.print_help()
        return 2
    except (ValueError, KeyError) as ex:
        print(json.dumps({"status": "error", "error": str(ex)}))
        return 2


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
