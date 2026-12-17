# -*- coding: utf-8 -*-
"""COMPUTE step for "delete a detail view without losing its marker use". Runs outside Revit (CPython 3).

refs.json is the result of detail_read_references.py with inputs {"dependents_of": [<view id>]}
(run_query). There is no separate read script: that script already lists the markers, the
viewports, the callouts and every element that Revit deletes with the view.

What depends on a view, and the choices for each marker:
    python view_dependents_plan.py list --read refs.json --view 456

Plan: point the markers to a target view, then delete the view:
    python view_dependents_plan.py plan --read refs.json --view 456 --target 789
        [--delete-marker <marker id> ...] [--title "..."] --out remove.preview.json
  Exit 1 when the preview is BLOCKED: the target has no viewport on a sheet, a marker has no
  target, or the read has no dependents. Then apply the preview with detail_apply_markers.py and
  check it with detail_marker_plan.py compare, as the "Remove a detail view" section of
  recipes/sheets-and-views/detail-views.md says.

Exit codes: 0 ok, 1 blocked, 2 bad input.
"""
from __future__ import print_function

import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import detail_marker_logic as dm  # noqa: E402
import view_dependents as vd  # noqa: E402


def load_json(path):
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    ls = sub.add_parser("list")
    ls.add_argument("--read", required=True)
    ls.add_argument("--view", required=True, type=int)
    p = sub.add_parser("plan")
    p.add_argument("--read", required=True)
    p.add_argument("--view", required=True, type=int)
    p.add_argument("--target", type=int)
    p.add_argument("--delete-marker", action="append", type=int, default=[])
    p.add_argument("--title")
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "list":
            read = dm.load_read(load_json(a.read))
            result = vd.propose(read, a.view)
            print(vd.summary_text(result["summary"], result["candidates"]))
            return 0
        if a.cmd == "plan":
            read = dm.load_read(load_json(a.read))
            preview = vd.plan_retarget_delete(read, a.view, a.target, a.delete_marker, a.title)
            with io.open(a.out, "w", encoding="utf-8") as f:
                f.write(json.dumps(preview, indent=1, ensure_ascii=False))
            print(dm.plan_text(preview))
            return 1 if preview["blocked"] else 0
    except (KeyError, TypeError, ValueError, IOError) as error:
        print("Bad input: %s" % error, file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
