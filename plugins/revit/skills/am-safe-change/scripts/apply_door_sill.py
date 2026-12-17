# -*- coding: utf-8 -*-
"""EXECUTE step for door sill values from the transition details (issue #299).

run_modify: dry run first, then the real run with the same inputs.
The plan comes from am-modeling-helpers scripts/door_threshold_plan.py preview.
See recipes/data-and-parameters/door-sill.md.

inputs: {"preview_path": "C:/.../door-sill.preview.json"}   (forward slashes are fine)
    or  {"preview": {...preview dict...}}

In ONE transaction:
1. Check the preview: a change-preview from the door-thresholds recipe,
   not BLOCKED, with set_parameter steps that all name the same parameter.
2. Stale-state guard for every step, before any write. The script stops
   with "Model changed since the preview" and changes nothing when:
   - the door is gone,
   - the door has no parameter with that name, or more than one
     (Element.GetParameters; a shared and a project parameter can have
     the same name, and LookupParameter then picks one without a warning),
   - the parameter is read-only or does not hold text,
   - the value is not the preview's expect_before (someone filled it),
   - another user now borrows the door.
3. Sets each value with Parameter.Set and checks that Set returns True
   and that the parameter then reads the new value. Any failure rolls
   the transaction back, so no door keeps a partial change.

result = {"rows": [[id, value_after], ...], "steps_applied": n,
          "parameter": <name>, "escaped": bool}
A dry run returns the same result and Revit rolls everything back.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
Not verified live: written and tested with a fake Revit only.
"""
import io
import json
import sys

from pyrevit.api import DB

ESCAPE = sys.platform == "cli"  # IronPython result encoder is ASCII-only (see read_sheets.py)
RECIPE = "door-thresholds"


def txt(s):
    if s is None or not ESCAPE:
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


try:
    import System

    def eid(n):
        return DB.ElementId(System.Int64(int(n)))
except ImportError:
    def eid(n):
        return DB.ElementId(int(n))


def load_preview():
    if inputs.get("preview"):  # noqa: F821
        return inputs["preview"]  # noqa: F821
    path = inputs.get("preview_path")  # noqa: F821
    if not path:
        raise ValueError("inputs needs preview_path or preview")
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.loads(f.read())


def check_preview(preview):
    """The steps and the parameter name of a usable preview."""
    if preview.get("kind") != "change-preview":
        raise ValueError("Not a change-preview file.")
    if preview.get("recipe") != RECIPE:
        raise ValueError("This preview is not from the door-thresholds plan.")
    if preview.get("blocked") or any(w.get("blocking") for w in preview.get("warnings") or []):
        raise ValueError("The preview is BLOCKED. Resolve its blocking warnings first.")
    steps = preview.get("steps") or []
    if not steps:
        raise ValueError("The preview has no steps. Nothing to apply.")
    names = set()
    seen = set()
    for st in steps:
        if st.get("op") != "set_parameter":
            raise ValueError("Unknown step %r." % st.get("op"))
        if not st.get("parameter") or not isinstance(st.get("value"), (type(u""), str)) or not st["value"]:
            raise ValueError("Step for element %s has no parameter or no value." % st.get("element_id"))
        if st.get("element_id") in seen:
            raise ValueError("Element %s has more than one step." % st.get("element_id"))
        seen.add(st.get("element_id"))
        names.add(st["parameter"])
    if len(names) != 1:
        raise ValueError("The steps name more than one parameter.")
    return steps, names.pop()


def only_parameter(element, name):
    found = list(element.GetParameters(name))
    if len(found) != 1:
        raise ValueError("Model changed since the preview. Door %s has %d parameters named %r."
                         % (element_id_text(element), len(found), txt(name)))
    return found[0]


def element_id_text(element):
    try:
        return str(element.Id.Value)
    except AttributeError:
        return str(element.Id.IntegerValue)


def borrowed_by_other(element):
    if not doc.IsWorkshared:  # noqa: F821
        return False
    return str(DB.WorksharingUtils.GetCheckoutStatus(doc, element.Id)) == "OwnedByOtherUser"  # noqa: F821


preview = load_preview()
steps, name = check_preview(preview)

t = DB.Transaction(doc, preview.get("title") or "Fill door sill values")  # noqa: F821
t.Start()
try:
    targets = []
    for st in steps:
        el = doc.GetElement(eid(st["element_id"]))  # noqa: F821
        if el is None:
            raise ValueError("Model changed since the preview. Door %s is gone." % st["element_id"])
        param = only_parameter(el, name)
        if param.IsReadOnly:
            raise ValueError("Model changed since the preview. %r is read-only on door %s."
                             % (txt(name), st["element_id"]))
        if param.StorageType != DB.StorageType.String:
            raise ValueError("%r on door %s does not hold text." % (txt(name), st["element_id"]))
        now = param.AsString() or ""
        if now != (st.get("expect_before") or ""):
            raise ValueError("Model changed since the preview. Door %s now reads %r."
                             % (st["element_id"], txt(now)))
        if borrowed_by_other(el):
            raise ValueError("Model changed since the preview. Door %s is now borrowed by "
                             "another user." % st["element_id"])
        targets.append((st, param))
    rows = []
    for st, param in targets:
        if not param.Set(st["value"]):
            raise ValueError("Revit did not set %r on door %s." % (txt(name), st["element_id"]))
    for st, param in targets:
        after = param.AsString() or ""
        if after != st["value"]:
            raise ValueError("Door %s reads %r after the write, not %r."
                             % (st["element_id"], txt(after), txt(st["value"])))
        rows.append([int(st["element_id"]), txt(after)])
    t.Commit()
except Exception:
    if t.HasStarted() and not t.HasEnded():
        t.RollBack()
    raise

result = {"rows": rows, "steps_applied": len(rows), "parameter": txt(name), "escaped": ESCAPE}
