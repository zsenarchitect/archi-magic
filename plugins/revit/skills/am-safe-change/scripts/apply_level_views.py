# -*- coding: utf-8 -*-
"""EXECUTE step for the duplicate-views recipe (run_modify). Not run in Revit.

inputs: {"preview_path": "C:/.../views.preview.json"}   (forward slashes are fine)
    or  {"preview": {...preview dict from duplicate_views_preview.py...}}

Run it with dry_run true first, then with the same inputs for the real run.
For each step it makes one plan view on the level with the plan view type,
applies the view template, then sets the name. Before it creates anything it
reads the model again and stops with no change when the preview is blocked,
a level, view type or template is gone or has another name, the template
is no longer a template, or any step name is used by a view now.
All views are made in one transaction, so Keep/Discard is all-or-nothing.

result = {"created": [{"order", "id", "name", "level_id", "template_id"}], "count": n, "escaped": bool}
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json

from System import Int64
from pyrevit.api import DB

import read_plan_view_setup as setup


def load_preview():
    if inputs.get("preview"):  # noqa: F821
        return inputs["preview"]  # noqa: F821
    path = inputs.get("preview_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs preview_path or preview")
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.loads(f.read())


def make_id(value):
    return DB.ElementId(Int64(int(value)))


def set_name(view, name):
    try:
        view.Name = name
    except AttributeError:
        DB.Element.Name.SetValue(view, name)


def check_state(document, steps):
    """Return a list of problems. Empty means the model still matches the preview."""
    read = setup.collect(document)
    levels = dict((x["id"], x) for x in read["levels"])
    types = dict((x["id"], x) for x in read["plan_types"])
    templates = dict((x["id"], x) for x in read["templates"])
    used = set(x["name"].lower() for x in read["views"]) | set(x["name"].lower() for x in read["templates"])
    problems = []
    for s in steps:
        name = setup.txt(s["name"])
        if s["level_id"] not in levels:
            problems.append("level %s (%s) no longer exists" % (s["level_id"], setup.txt(s["level_name"])))
        elif levels[s["level_id"]]["name"] != setup.txt(s["level_name"]):
            problems.append("level %s is now named %s" % (s["level_id"], levels[s["level_id"]]["name"]))
        if s["type_id"] not in types:
            problems.append("plan view type %s no longer exists" % s["type_id"])
        if s["template_id"] not in templates:
            problems.append("view template %s no longer exists" % s["template_id"])
        elif types.get(s["type_id"]) and templates[s["template_id"]]["view_type"] != types[s["type_id"]]["view_family"]:
            problems.append("view template %s no longer fits the plan view type" % s["template_id"])
        if name.lower() in used:
            problems.append("a view named %s exists now" % name)
    return problems


def run(document, preview):
    if preview.get("kind") != "change-preview":
        raise ValueError("Not a change-preview file.")
    if preview.get("blocked"):
        raise ValueError("The preview is BLOCKED. Resolve its blocking warnings first.")
    steps = sorted(preview.get("steps") or [], key=lambda s: s["order"])
    if not steps:
        raise ValueError("The preview has no steps. Nothing to apply.")
    stale = check_state(document, steps)
    if stale:
        raise ValueError("Model changed since the preview. Read and preview again. " + "; ".join(stale[:10]))
    created = []
    t = DB.Transaction(document, preview.get("title") or "Create plan views from a template")
    t.Start()
    try:
        for s in steps:
            view = DB.ViewPlan.Create(document, make_id(s["type_id"]), make_id(s["level_id"]))
            view.ViewTemplateId = make_id(s["template_id"])
            set_name(view, s["name"])
            created.append({"order": int(s["order"]), "id": setup.eid_int(view.Id),
                            "name": setup.txt(setup.element_name(view)), "level_id": int(s["level_id"]),
                            "template_id": setup.eid_int(view.ViewTemplateId)})
        t.Commit()
    except Exception:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        raise
    return {"created": created, "count": len(created), "escaped": setup.ESCAPE}


if "inputs" in globals():
    result = run(doc, load_preview())  # noqa: F821
