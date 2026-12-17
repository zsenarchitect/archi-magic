#! python 3
# -*- coding: utf-8 -*-
"""Live Rhino checks for the archi-magic live harness (issue #381). Read-only.

run_live.py copies this file to a work folder and replaces the OUT_BASE line.
Rhino runs it with the command _-RunPythonScript. It reads the active document and writes
<OUT_BASE>.json with {"checks": [{"name", "ok", "detail"}]}. It never changes the document.
Runs in Rhino 8 and 9 (CPython 3) and in IronPython 2 (no f-strings).
"""
import io
import json

OUT_BASE = r"C:\temp\am-rhino-live-probe"


def check(name, ok, detail):
    return {"name": name, "ok": bool(ok), "detail": str(detail)}


def run_checks(rhino, doc):
    checks = []
    version = str(rhino.RhinoApp.Version)
    try:
        major = int(version.split(".")[0])
    except ValueError:
        major = 0
    checks.append(check("rhino_version_is_8_or_9", major in (8, 9), version))
    checks.append(check("document_is_new_and_unsaved", not (doc.Path or ""), doc.Path or "(no path)"))
    checks.append(check("document_is_empty", doc.Objects.Count == 0, "objects=%d" % doc.Objects.Count))
    checks.append(check("layer_table_readable", doc.Layers.Count >= 1, "layers=%d" % doc.Layers.Count))
    checks.append(check("model_units_readable", bool(str(doc.ModelUnitSystem)), str(doc.ModelUnitSystem)))
    return checks


def write_result(checks, path):
    text = json.dumps({"checks": checks}, indent=2, sort_keys=True)
    if isinstance(text, bytes) and not isinstance(text, type(u"")):
        text = text.decode("utf-8")
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(text)


try:
    import Rhino
except ImportError:
    Rhino = None

if Rhino is not None:
    try:
        _checks = run_checks(Rhino, Rhino.RhinoDoc.ActiveDoc)
    except Exception as exc:  # a failed read is a failed check, not a crash
        _checks = [check("probe_ran", False, repr(exc))]
    write_result(_checks, OUT_BASE + ".json")
