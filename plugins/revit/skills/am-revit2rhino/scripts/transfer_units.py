# -*- coding: utf-8 -*-
"""Units and target-file helpers for moving geometry between Revit and Rhino.

Two copies: the source is plugins/revit/skills/am-revit2rhino/scripts/transfer_units.py. The copy in
plugins/revit/skills/am-rhino2revit/scripts/ must stay byte-identical. Edit the source, then run
scripts/sync-shared-files.ps1. A test in each skill and scripts/check-skills.ps1 check
that the two files match.

The rules (am-rhino-setup, references/rhino-gotchas.md, "Units between Revit and Rhino"):
  - Hold the source units. Revit geometry is in decimal feet (Revit internal units).
  - Scale once, at the write.
  - Label the units of the target file.
  - Never guess an unknown unit: UnknownUnitError tells the caller to ask the user.

Pure CPython 3 (no Rhino or Revit import). Command line:
  python transfer_units.py factor --from Feet --to Millimeters
  python transfer_units.py check-scale --expected 120.5 --actual 36728.4
  python transfer_units.py target --path "C:/work/model.3dm"
"""
import argparse
import json
import os
import sys

REVIT_INTERNAL_UNIT = "Feet"

# Rhino UnitSystem names -> meters per unit. Only units with an exact factor are here.
METERS_PER_UNIT = {
    "Millimeters": 0.001,
    "Centimeters": 0.01,
    "Meters": 1.0,
    "Kilometers": 1000.0,
    "Inches": 0.0254,
    "Feet": 0.3048,
    "Yards": 0.9144,
}

# Short names a user or a tool can give -> Rhino UnitSystem name.
ALIASES = {
    "mm": "Millimeters", "millimeter": "Millimeters", "millimeters": "Millimeters",
    "cm": "Centimeters", "centimeter": "Centimeters", "centimeters": "Centimeters",
    "m": "Meters", "meter": "Meters", "meters": "Meters", "metre": "Meters", "metres": "Meters",
    "km": "Kilometers", "kilometer": "Kilometers", "kilometers": "Kilometers",
    "in": "Inches", "inch": "Inches", "inches": "Inches",
    "ft": "Feet", "foot": "Feet", "feet": "Feet",
    "yd": "Yards", "yard": "Yards", "yards": "Yards",
}

# Rhino unit -> name of the Revit DWG ExportUnit value (ACADExportOptions.TargetUnit).
DWG_EXPORT_UNITS = {
    "Millimeters": "Millimeter",
    "Centimeters": "Centimeter",
    "Meters": "Meter",
    "Inches": "Inch",
    "Feet": "Foot",
}

SCALE_TOLERANCE = 0.02  # 2 percent: a bounding box can differ a little after tessellation


class UnknownUnitError(ValueError):
    """The unit is not known. Do not guess: ask the user which unit the file uses."""


def unit_name(name):
    """Return the Rhino UnitSystem name for a unit name or alias. Raise UnknownUnitError."""
    if name is None:
        raise UnknownUnitError("No unit given. Ask the user which unit to use.")
    text = str(name).strip()
    if text.startswith("UnitSystem."):
        text = text[len("UnitSystem."):]
    if text in METERS_PER_UNIT:
        return text
    key = text.lower()
    if key in ALIASES:
        return ALIASES[key]
    raise UnknownUnitError("Unit '%s' is not known (for example None or a custom unit). "
                           "Do not guess. Ask the user which unit the file uses." % text)


def meters_per_unit(name):
    return METERS_PER_UNIT[unit_name(name)]


def scale_factor(from_unit, to_unit):
    """Multiply a length in from_unit by this factor to get the length in to_unit."""
    return meters_per_unit(from_unit) / meters_per_unit(to_unit)


def feet_to(unit):
    """Factor from Revit internal feet to the given unit."""
    return scale_factor(REVIT_INTERNAL_UNIT, unit)


def to_feet(unit):
    """Factor from the given unit to Revit internal feet."""
    return scale_factor(unit, REVIT_INTERNAL_UNIT)


def dwg_export_unit(unit):
    """Revit DWG ExportUnit name for a Rhino unit. Raise UnknownUnitError for a unit DWG cannot take."""
    name = unit_name(unit)
    if name not in DWG_EXPORT_UNITS:
        raise UnknownUnitError("The Revit DWG export has no '%s' unit. Use one of: %s."
                               % (name, ", ".join(sorted(DWG_EXPORT_UNITS))))
    return DWG_EXPORT_UNITS[name]


def scale_points(values, factor):
    """Scale a flat list of coordinates [x0, y0, z0, x1, ...] once. Return a new list."""
    return [float(v) * factor for v in values]


def bbox_diagonal(bmin, bmax):
    """Length of the diagonal of a box given as two [x, y, z] corners."""
    return sum((float(b) - float(a)) ** 2 for a, b in zip(bmin, bmax)) ** 0.5


def known_unit_ratios():
    """Every ratio between two different known units: {ratio: (from, to)}."""
    out = {}
    names = sorted(METERS_PER_UNIT)
    for a in names:
        for b in names:
            if a != b:
                out[METERS_PER_UNIT[a] / METERS_PER_UNIT[b]] = (a, b)
    return out


def check_scale(expected, actual, tolerance=SCALE_TOLERANCE):
    """Compare an expected size with the size found after the write (both in the target unit).

    Returns {"status": ..., "ratio": actual/expected, ...}:
      ok             the sizes agree within the tolerance
      unit_mismatch  the ratio is the ratio between two known units: a unit error.
                     "likely" names the two units. Do not scale again on your own: ask the user.
      unknown_scale  the sizes differ and the ratio is not a unit ratio. Ask the user.
      no_geometry    one size is zero, so nothing can be compared.
    """
    expected = float(expected)
    actual = float(actual)
    if expected <= 0 or actual <= 0:
        return {"status": "no_geometry", "ratio": None}
    ratio = actual / expected
    if abs(ratio - 1.0) <= tolerance:
        return {"status": "ok", "ratio": ratio}
    best = None
    for r, pair in known_unit_ratios().items():
        if abs(ratio / r - 1.0) <= tolerance:
            if best is None or abs(ratio / r - 1.0) < abs(ratio / best[0] - 1.0):
                best = (r, pair)
    if best is not None:
        return {"status": "unit_mismatch", "ratio": ratio, "unit_ratio": best[0],
                "likely": {"written_as": best[1][0], "read_as": best[1][1]}}
    return {"status": "unknown_scale", "ratio": ratio}


def lock_path(path_3dm):
    """Rhino writes <file>.3dm.rhl next to a .3dm while the file is open."""
    return path_3dm + ".rhl"


def target_status(path_3dm, exists=os.path.exists):
    """State of a target .3dm before a write: "locked", "existing" or "new".

    Raise ValueError when the path is not an absolute .3dm path.
    """
    if not path_3dm or not path_3dm.lower().endswith(".3dm"):
        raise ValueError("The target must be a .3dm file: %r" % (path_3dm,))
    if not (os.path.isabs(path_3dm) or path_3dm[1:3] in (":/", ":\\") or path_3dm.startswith("\\\\")):
        raise ValueError("Give the full path of the target .3dm, not a relative path: %r" % (path_3dm,))
    if exists(lock_path(path_3dm)):
        return "locked"
    if exists(path_3dm):
        return "existing"
    return "new"


def backup_path(path_3dm, stamp):
    """<file>-backup-<stamp>.3dm in the same folder. stamp: for example 2026-12-02-1430."""
    base = path_3dm[:-4]
    return "%s-backup-%s.3dm" % (base, stamp)


def _main(argv):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd")
    f = sub.add_parser("factor", help="scale factor between two units")
    f.add_argument("--from", dest="src", required=True)
    f.add_argument("--to", dest="dst", required=True)
    c = sub.add_parser("check-scale", help="compare an expected and an actual size")
    c.add_argument("--expected", type=float, required=True)
    c.add_argument("--actual", type=float, required=True)
    t = sub.add_parser("target", help="lock state of a target .3dm")
    t.add_argument("--path", required=True)
    args = p.parse_args(argv)
    try:
        if args.cmd == "factor":
            out = {"from": unit_name(args.src), "to": unit_name(args.dst),
                   "factor": scale_factor(args.src, args.dst)}
        elif args.cmd == "check-scale":
            out = check_scale(args.expected, args.actual)
        elif args.cmd == "target":
            out = {"path": args.path, "lock": lock_path(args.path), "status": target_status(args.path)}
        else:
            p.print_help()
            return 2
    except (UnknownUnitError, ValueError) as ex:
        print(json.dumps({"status": "error", "error": str(ex)}))
        return 2
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
