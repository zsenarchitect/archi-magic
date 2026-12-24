#! python 3
# -*- coding: utf-8 -*-
"""Live Rhino harness: last script before _-Exit (issue #381).

The fixture and the transfer cases change the document, so _-Exit would ask to save it and wait for a click.
This script marks the harness document as unchanged. It runs only in the Rhino that
run_live.py started, on its new document that has no file. It never saves.
run_live.py replaces the OUT_BASE line. The file <OUT_BASE>.json tells it that all
scripts are done.
"""
import io

OUT_BASE = r"C:\temp\am-rhino-live-finish"


def mark_unchanged(doc):
    if doc.Path:
        raise RuntimeError("the document has a file, so it is not the harness document")
    doc.Modified = False


try:
    import Rhino
except ImportError:
    Rhino = None

if Rhino is not None:
    try:
        mark_unchanged(Rhino.RhinoDoc.ActiveDoc)
    finally:
        with io.open(OUT_BASE + ".json", "w", encoding="utf-8") as f:
            f.write(u'{"done": true}')
