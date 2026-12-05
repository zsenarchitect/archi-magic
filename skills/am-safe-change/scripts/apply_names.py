# -*- coding: utf-8 -*-
"""EXECUTE step for the bulk names recipe (run_modify / --mode=dry_run|modify).

inputs: {"preview_path": "C:/.../names.preview.json"}   (forward slashes are fine)
    or  {"preview": {...preview dict...}}

Replays the preview's ordered "steps" ([id, from, to]) inside ONE transaction,
so the user's Keep/Discard in Revit is all-or-nothing. A swap of two names uses
a temporary name in the steps, so no step makes a duplicate view name. Before
it changes anything, the script checks that every element still has the name in
the preview's "before" rows. If not, it stops with no change.

result = {"rows": [[id, name], ...] for every changed element after the steps,
          "steps_applied": n, "partial": false, "escaped": bool}
A dry run returns the same result and Revit rolls everything back.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
import io
import json
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # see read_sheets.py: IronPython result encoder is ASCII-only


def txt(s):
    if not ESCAPE:
        return s
    out = []
    for c in s:
        if c == "\\":
            out.append("\\\\")
        elif ord(c) < 128:
            out.append(c)
        else:
            out.append("\\u%04x" % ord(c))
    return "".join(out)


def eid_int(element_id):
    try:
        return int(element_id.Value)        # Revit 2024+
    except AttributeError:
        return int(element_id.IntegerValue)  # removed in Revit 2026


def load_preview():
    if inputs.get("preview"):  # noqa: F821
        return inputs["preview"]  # noqa: F821
    path = inputs.get("preview_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs preview_path or preview")
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.loads(f.read())


def forbidden_in(name):
    return any(c in name for c in u"\\:{}[]|;<>?`~\r\n")


preview = load_preview()
if preview.get("kind") != "change-preview" or not preview.get("names_kind"):
    raise ValueError("Not a names change-preview file.")
if preview.get("blocked"):
    raise ValueError("The preview is BLOCKED. Resolve its blocking warnings first.")
steps = preview.get("steps") or []
if not steps:
    raise ValueError("The preview has no steps. Nothing to apply.")
is_sheets = preview["names_kind"] == "sheets"

targets = {}
stale = []
for row in preview["before"]:
    eid = int(row[0])
    element = doc.GetElement(DB.ElementId(eid))  # noqa: F821
    if element is None:
        stale.append("element %s no longer exists" % eid)
    elif element.Name != row[2]:
        stale.append("element %s is now %s, preview says %s" % (eid, txt(element.Name), txt(row[2])))
    else:
        targets[eid] = element
if stale:
    raise ValueError("Model changed since the preview. Read and preview again. " + "; ".join(stale[:10]))

# Views need unique names. Check the final names against every view outside the plan.
if not is_sheets:
    taken = {}
    for view in DB.FilteredElementCollector(doc).OfClass(DB.View):  # noqa: F821
        if not view.IsTemplate and eid_int(view.Id) not in targets:
            taken[view.Name.lower()] = eid_int(view.Id)
    for row in preview["after"]:
        if row[2].lower() in taken:
            raise ValueError("Model changed since the preview. View %s now uses the name %s."
                             % (taken[row[2].lower()], txt(row[2])))

t = DB.Transaction(doc, preview.get("title") or "Rename")  # noqa: F821
t.Start()
done = 0
try:
    for st in steps:
        eid, old, new = int(st[0]), st[1], st[2]
        element = targets[eid]
        if element.Name != old:
            raise ValueError("step %d: element %s is %s, expected %s" % (done + 1, eid, txt(element.Name), txt(old)))
        if not new.startswith("__tmp_") and forbidden_in(new):
            raise ValueError("step %d: the name has a character that Revit does not accept." % (done + 1))
        element.Name = new
        done += 1
    rows = sorted([[eid, txt(el.Name)] for eid, el in targets.items()])
    t.Commit()
except Exception:
    if t.HasStarted() and not t.HasEnded():
        t.RollBack()
    raise

result = {"rows": rows, "steps_applied": done, "partial": False, "escaped": ESCAPE}
