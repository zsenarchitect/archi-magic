# -*- coding: utf-8 -*-
"""Bind a reviewed Toposolid preview to the apply script (issue #167). Pure Python, no Revit.

The preview command (toposolid_preview.py) prints a probe input. This module turns that input into the
input of apply_toposolid.py and adds the digest the user approves.

    python toposolid_apply_plan.py alignment probe-input.json > apply-input.json
    python toposolid_apply_plan.py floor probe-input.json > apply-input.json

The digest covers the whole probe input: the terrain baseline, the support, the rows, the tolerances and
(for a floor) the shape and the offset. Change one value and the digest changes, so a different plan
cannot be applied under an old approval.
Runs under IronPython 2.7 and CPython 3 (no f-strings).
"""
from __future__ import print_function

import hashlib
import io
import json
import sys

ALIGNMENT_KEYS = ("baseline",)
FLOOR_KEYS = ("baseline", "shape", "floor_offset_ft", "xy_tolerance_ft", "area_tolerance_sqft",
              "elevation_tolerance_ft")
KINDS = {"alignment": ALIGNMENT_KEYS, "floor": FLOOR_KEYS}


def input_digest(plan):
    text = json.dumps(plan, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def build_apply_input(kind, probe_input):
    """Return the apply input for a probe input. Raises ValueError for an input the apply must not run."""
    if kind not in KINDS:
        raise ValueError("Choose alignment or floor.")
    if probe_input is None:
        raise ValueError("The preview is blocked and has no probe input. Fix the blocking rows first.")
    if not isinstance(probe_input, dict) or set(probe_input) != set(KINDS[kind]):
        raise ValueError("The probe input does not have the fields of a %s plan." % kind)
    if kind == "alignment":
        alignment = probe_input["baseline"].get("alignment")
        if not isinstance(alignment, dict) or alignment.get("blocked") or not alignment.get("rows"):
            raise ValueError("The reviewed alignment is blocked or has no rows.")
        if all(row.get("before_ft") == row.get("after_ft") for row in alignment["rows"]):
            raise ValueError("Every vertex is already on the support. There is nothing to apply.")
    else:
        shape = probe_input["shape"]
        # A flat Toposolid has an empty shape (live check, issue #167): the floor needs no vertex edits.
        if not isinstance(shape, dict) or set(shape) != set(("boundary_ft", "interior_ft", "split_lines_xy_ft")):
            raise ValueError("The reviewed floor shape needs boundary_ft, interior_ft and split_lines_xy_ft.")
    return {"mode": kind, "plan": probe_input, "approved_input_sha256": input_digest(probe_input)}


def check_apply_input(args):
    """Return (kind, plan). Raises ValueError when the digest or the shape is wrong."""
    if not isinstance(args, dict) or set(args) != {"mode", "plan", "approved_input_sha256"}:
        raise ValueError("inputs needs mode, plan and approved_input_sha256.")
    kind = args["mode"]
    rebuilt = build_apply_input(kind, args["plan"])
    if args["approved_input_sha256"] != rebuilt["approved_input_sha256"]:
        raise ValueError("The approved digest does not match the plan. Show the preview again.")
    return kind, args["plan"]


def expected_vertices(vertices, rows):
    """The vertex list the terrain must have after the change: only the reviewed rows move, in Z only."""
    targets = {}
    for row in rows:
        if row.get("before_ft") is not None and row.get("after_ft") is not None:
            targets[(row["before_ft"][0], row["before_ft"][1])] = row["after_ft"]
    result = []
    for vertex in vertices:
        result.append(list(targets.get((vertex[0], vertex[1]), vertex)))
    return sorted(result)


def vertex_problems(expected, actual, tolerance):
    """Compare two vertex lists point by point. Returns a list of problems (empty = same)."""
    if len(expected) != len(actual):
        return ["The terrain has %s vertices, the preview expects %s." % (len(actual), len(expected))]
    problems = []
    for want, got in zip(sorted(expected), sorted(actual)):
        if (abs(want[0] - got[0]) > tolerance or abs(want[1] - got[1]) > tolerance
                or abs(want[2] - got[2]) > tolerance):
            problems.append("Vertex at %s, %s is %s, the preview expects %s." % (want[0], want[1], got[2], want[2]))
    return problems[:10]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("usage: toposolid_apply_plan.py alignment|floor probe-input.json", file=sys.stderr)
        return 2
    try:
        with io.open(argv[1], "r", encoding="utf-8-sig") as stream:
            probe_input = json.loads(stream.read())
        print(json.dumps(build_apply_input(argv[0], probe_input), ensure_ascii=True, allow_nan=False))
    except (IOError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
