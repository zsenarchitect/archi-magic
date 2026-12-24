#!/usr/bin/env python3
"""Live harness cases for the Rhino side of am-revit2rhino and am-rhino2revit (issue #381).

15 of 16 cases passed on Rhino 8.30 (2026-12-23). dwg_import failed:
an import without options waited for input. The fix is not verified live.

No Rhino import here. run_live.py calls prepare() to write the synthetic input files and the
script copies, and evaluate() to check the results. The revit plugin holds the four skill
scripts. The rhino plugin can be installed without it, so missing files give one SKIP row.

Order matters. The mesh cases build the objects that the read cases use. The DWG cases run
last: a DWG import that stops at a Rhino dialog then does not hide the other results.
"""
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = os.path.join(HERE, "transfer_helper.py")

SCRIPT_DIR = "plugins/revit/skills/%s/scripts/%s"
BUILD = SCRIPT_DIR % ("am-revit2rhino", "rhino_build_meshes.py")
IMPORT = SCRIPT_DIR % ("am-revit2rhino", "rhino_import_dwg.py")
READ = SCRIPT_DIR % ("am-rhino2revit", "rhino_read_for_revit.py")
TAG = SCRIPT_DIR % ("am-rhino2revit", "rhino_tag_revit_ids.py")
SCRIPTS = (BUILD, IMPORT, READ, TAG)

# Synthetic batch, in meters (the unit of the harness document). The ids are not real.
# A 2 x 2 square (area 4) and a 3-4-5 triangle (area 6).
MESH_ITEMS = [
    {"id": 900001, "name": "Square", "layer": "From Revit::Walls", "category": "Walls",
     "vertices": [40, 0, 0, 42, 0, 0, 42, 2, 0, 40, 2, 0], "faces": [0, 1, 2, 0, 2, 3]},
    {"id": 900002, "name": "Triangle", "layer": "From Revit::Floors", "category": "Floors",
     "vertices": [50, 0, 0, 53, 0, 0, 50, 4, 0], "faces": [0, 1, 2]},
]


def make_batch(unit):
    items = [{"id": i["id"], "name": i["name"], "layer": i["layer"],
              "user_text": {"revit_element_id": str(i["id"]), "revit_category": i["category"],
                            "revit_family": "", "revit_type": "", "revit_level": ""},
              "triangles": len(i["faces"]) // 3, "vertices": i["vertices"], "faces": i["faces"]}
             for i in MESH_ITEMS]
    return {"schema": "am-revit2rhino-batch/1", "unit": unit, "layer_root": "From Revit",
            "batch": 1, "of": 1, "items": items}


def cases(work):
    """The cases in run order: (case name, skill script or None, INPUTS or helper step)."""
    def p(name):
        return os.path.join(work, "data-" + name)

    def build(batch, target=None):
        return {"batch_path": p(batch), "progress_path": p("progress.txt"), "target_path": target}

    def read(out, layer):
        return {"out_path": p(out), "layer": layer}

    def dwg(unit, target=None):
        return {"dwg_path": p("source.dwg"), "unit": unit, "target_path": target}

    return [
        ("mesh_build", BUILD, build("batch.json")),
        ("mesh_build_again", BUILD, build("batch.json")),
        ("mesh_build_wrong_unit", BUILD, build("batch-mm.json")),
        ("mesh_build_to_file", BUILD, build("batch.json", p("mesh-target.3dm"))),
        ("mesh_build_locked_file", BUILD, build("batch.json", p("locked.3dm"))),
        ("read_nothing_selected", READ, read("read-none.json", None)),
        ("read_meshes", READ, read("read-meshes.json", "From Revit")),
        ("read_surface", READ, read("read-surface.json", "AMLive::Areas")),
        ("id_map", None, "id_map"),
        ("tag_ids", TAG, {"map_path": p("map.json")}),
        ("doc_check", None, "doc_check"),
        ("dwg_fixture", None, "dwg_fixture"),
        ("dwg_import_wrong_unit", IMPORT, dwg("Millimeters")),
        ("dwg_import", IMPORT, dwg("Meters")),
        ("dwg_import_to_file", IMPORT, dwg("Meters", p("dwg-target.3dm"))),
        ("dwg_import_locked_file", IMPORT, dwg("Meters", p("locked.3dm"))),
    ]


def missing_files(repo_root):
    return [s for s in SCRIPTS if not os.path.isfile(os.path.join(repo_root, s))]


def _write_json(path, value):
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(value))


def prepare(repo_root, work, make_runner, set_lines):
    """Write the input files. Return the script copies to run, or [] when files are missing."""
    if missing_files(repo_root):
        return []
    _write_json(os.path.join(work, "data-batch.json"), make_batch("Meters"))
    _write_json(os.path.join(work, "data-batch-mm.json"), make_batch("Millimeters"))
    # A fake Rhino lock file: the scripts must refuse data-locked.3dm.
    with io.open(os.path.join(work, "data-locked.3dm.rhl"), "w", encoding="utf-8") as f:
        f.write(u"")
    scripts = []
    for name, rel_path, extra in cases(work):
        base = os.path.join(work, name)
        if rel_path is None:
            scripts.append(set_lines(HELPER, base + ".py", [
                ("OUT_BASE", 'OUT_BASE = r"%s"' % base),
                ("STEP", 'STEP = "%s"' % extra),
                ("WORK", 'WORK = r"%s"' % work)]))
        else:
            scripts.append(make_runner(name, os.path.join(repo_root, rel_path),
                                       base, base + ".py", extra))
    return scripts


def _read_json(path):
    if not os.path.isfile(path):
        return None
    with io.open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _close(a, b):
    return isinstance(a, (int, float)) and abs(a - b) < 1e-3


def mesh_area(obj):
    """Total triangle area of one object in the file of rhino_read_for_revit.py."""
    v, faces = obj["vertices"], obj["faces"]
    total = 0.0
    for k in range(0, len(faces), 3):
        a, b, c = [v[3 * i:3 * i + 3] for i in faces[k:k + 3]]
        u = [b[n] - a[n] for n in range(3)]
        w = [c[n] - a[n] for n in range(3)]
        cross = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]
        total += sum(x * x for x in cross) ** 0.5 / 2
    return total


def _counts(r, added, skipped, failed):
    return (r.get("added"), r.get("skipped"), r.get("failed")) == (added, skipped, failed)


def _check_read_meshes(r, work):
    data = _read_json(os.path.join(work, "data-read-meshes.json"))
    if data is None:
        return False
    objs = data.get("objects", [])
    xs = [x for o in objs for x in o["vertices"][0::3]]
    return ((r.get("objects"), r.get("triangles"), r.get("unit")) == (2, 3, "Meters")
            and sorted(o["source_revit_id"] for o in objs) == ["900001", "900002"]
            and sorted(o["layer"] for o in objs) == ["From Revit::Floors", "From Revit::Walls"]
            and _close(sum(mesh_area(o) for o in objs), 10.0)
            and bool(xs) and _close(min(xs), 40) and _close(max(xs), 53))


def _check_read_surface(r, work):
    data = _read_json(os.path.join(work, "data-read-surface.json"))
    if data is None:
        return False
    objs = data.get("objects", [])
    return (r.get("objects") == 1 and r.get("skipped") == {"Curve": 1}
            and len(objs) == 1 and _close(mesh_area(objs[0]), 12.0))


def _check_dwg_import(r, work):
    box = r.get("bbox") or {}
    corners = list(box.get("min") or []) + list(box.get("max") or [])
    return (r.get("added") == 2 and r.get("unit") == "Meters" and _close(r.get("diagonal"), 13.0)
            and len(corners) == 6
            and all(_close(a, b) for a, b in zip(corners, [30, 0, 0, 33, 4, 12])))


# case name -> (expected status of the AM_RESULT line or None for a helper, check(result, work))
CHECKS = {
    "mesh_build": ("ok", lambda r, w: _counts(r, 2, 0, 0) and r.get("unit") == "Meters"),
    "mesh_build_again": ("ok", lambda r, w: _counts(r, 0, 2, 0)),
    "mesh_build_wrong_unit": ("units_differ", lambda r, w: r.get("batch_unit") == "Millimeters"),
    "mesh_build_to_file": ("ok", lambda r, w: _counts(r, 2, 0, 0) and bool(r.get("written"))),
    "mesh_build_locked_file": ("locked", lambda r, w: True),
    "read_nothing_selected": ("nothing_selected", lambda r, w: True),
    "read_meshes": ("ok", _check_read_meshes),
    "read_surface": ("ok", _check_read_surface),
    "id_map": (None, lambda r, w: r.get("mapped") == 3),
    "tag_ids": ("ok", lambda r, w: r.get("tagged") == 2 and len(r.get("missing", [])) == 1),
    # 3 fixture objects + 2 meshes: the refused and the file cases added nothing here.
    "doc_check": (None, lambda r, w: r.get("tagged") == 2 and r.get("wrong_tags") == []
                  and r.get("objects") == 5 and r.get("target_objects") == 2
                  and r.get("target_unit") == "Meters"),
    "dwg_fixture": (None, lambda r, w: bool(r.get("dwg"))),
    "dwg_import_wrong_unit": ("units_differ", lambda r, w: r.get("dwg_unit") == "Millimeters"),
    "dwg_import": ("ok", _check_dwg_import),
    "dwg_import_to_file": ("ok", lambda r, w: _check_dwg_import(r, w)
                           and r.get("readback_objects") == 2 and bool(r.get("written"))),
    "dwg_import_locked_file": ("locked", lambda r, w: True),
}


def evaluate(repo_root, work):
    """(name, status, detail) rows, one for each case; one SKIP row when files are missing."""
    missing = missing_files(repo_root)
    if missing:
        return [("revit_transfer_cases", "SKIP",
                 "skipped: file not found, is the revit plugin installed? %s" % ", ".join(missing))]
    rows = []
    for name, _rel, _extra in cases(work):
        status, check = CHECKS[name]
        payload = _read_json(os.path.join(work, name + ".json"))
        if payload is None:
            rows.append((name, "FAIL", "no result file; the script did not run in Rhino"))
            continue
        if not payload.get("ok"):
            rows.append((name, "FAIL", payload.get("error") or "no result"))
            continue
        result = payload.get("result") or {}
        ok = (status is None or result.get("status") == status) and check(result, work)
        rows.append((name, "PASS" if ok else "FAIL", json.dumps(result, sort_keys=True)))
    return rows
