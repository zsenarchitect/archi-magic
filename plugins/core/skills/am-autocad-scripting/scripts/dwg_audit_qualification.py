#!/usr/bin/env python3
"""Check the Phase 1 DWG audit against two known drawings (issue #188).

qualify-dwg-audit.ps1 makes a seeded DWG and a clean control DWG with AutoCAD,
and one DXF copy of each. This script runs dwg_cad_audit.py on the DXF copies,
compares every result with the expected result, checks the SHA-256 of both DWG
files and writes result.json. It needs no AutoCAD. Python 3 and ezdxf 1.4.5.

Exit codes: 0 all items pass, 1 an item fails, 2 the check cannot run.
"""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ATTRIBUTE_POLICY = {"blocks": {"AMQ_TITLE": ["SHEET", "DRAWN_BY"]}}
XREF_NOTE = "Nested Xrefs and cycles were not inspected."
DRAWINGS = ("seeded", "control")

# A finding is compared as (ruleId, severity, target, state).
EXPECTED = {
    "seeded": {
        "exit_code": 3,  # the audit reports "incomplete" for every drawing with an Xref
        "status": "incomplete",
        "notes": [XREF_NOTE],
        "findings": {
            "non-standard layer": ("CAD-LAY-01", "warning", "NonStandard", None),
            "broken xref": ("CAD-XREF-01", "error", "amq_ref", None),
            "blank attribute": ("CAD-BLK-02", "warning", "AMQ_TITLE:DRAWN_BY", "blank"),
        },
        "layers": ["0", "A-ANNO", "A-WALL", "NonStandard"],
        "blocks": {"AMQ_TITLE": 1, "AMQ_UNUSED": 0},
        "xrefs": [("amq_ref", "amq_ref.dwg", "missing")],
        "attributes": [("DRAWN_BY", ""), ("SHEET", "S-101")],
        "purge_candidates": [("block", "AMQ_UNUSED")],
    },
    "control": {
        "exit_code": 0,
        "status": "audited",
        "notes": [],
        "findings": {},
        "layers": ["0", "A-ANNO", "A-WALL"],
        "blocks": {"AMQ_TITLE": 1},
        "xrefs": [],
        "attributes": [("DRAWN_BY", "AM"), ("SHEET", "S-101")],
        "purge_candidates": [],
    },
}


def item(drawing, name, ok, detail=""):
    return {"drawing": drawing, "item": name, "result": "PASS" if ok else "FAIL", "detail": "" if ok else detail}


def signature(finding):
    return (finding.get("ruleId"), finding.get("severity"), finding.get("target"), finding.get("state"))


def observed(report):
    """The parts of an audit report that the qualification compares."""
    inventory = report["inventory"]
    return {
        "status": report["status"],
        "notes": sorted(inventory["notes"]),
        "layers": sorted(row["name"] for row in inventory["layers"] if row["name"].casefold() != "defpoints"),
        "blocks": {row["name"]: row["count"] for row in inventory["blocks"]},
        "xrefs": sorted((row["name"], PureWindowsPath(row["path"]).name, row["status"])
                        for row in inventory["xrefs"]),
        "attributes": sorted((a["tag"], a["value"]) for row in inventory["blocks"] for a in row["attributes"]),
        "purge_candidates": sorted((row["kind"], row["name"]) for row in inventory.get("purge_candidates", [])),
    }


def compare(drawing, report, exit_code):
    """PASS/FAIL items for one drawing. No extras and no misses."""
    want = EXPECTED[drawing]
    if report is None:
        return [item(drawing, "audit report", False, "no report, audit exit code %s" % exit_code)]
    got = observed(report)
    items = [item(drawing, "audit exit code", exit_code == want["exit_code"],
                  "expected %s, got %s" % (want["exit_code"], exit_code))]
    for key in ("status", "notes", "layers", "blocks", "xrefs", "attributes", "purge_candidates"):
        items.append(item(drawing, key.replace("_", " "), got[key] == want[key],
                          "expected %r, got %r" % (want[key], got[key])))
    left = [signature(f) for f in report["findings"]]
    for name, expected in want["findings"].items():
        found = expected in left
        if found:
            left.remove(expected)
        items.append(item(drawing, "finding: " + name, found, "missing %r" % (expected,)))
    items.append(item(drawing, "no extra findings", not left, "extra %r" % (left,)))
    settings = report["units"]
    codes = (settings["$INSUNITS"]["code"], settings["$MEASUREMENT"]["code"])
    items.append(item(drawing, "units", codes == (4, 1), "expected (4, 1), got %r" % (codes,)))
    return items


def sha256(path):
    try:
        with open(path, "rb") as stream:
            return hashlib.sha256(stream.read()).hexdigest()
    except OSError:
        return None


def run_audit(dxf, out, policy, audit_script):
    """Run the real audit as the user would. Return (report or None, exit code)."""
    if not os.path.isfile(dxf):
        return None, "not run, no DXF copy"
    done = subprocess.run(
        [sys.executable, "-B", str(audit_script), str(dxf), "--attribute-policy", str(policy), "--output", str(out)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
    )
    try:
        with open(out, "r", encoding="utf-8") as stream:
            return json.load(stream), done.returncode
    except (OSError, ValueError):
        sys.stderr.write(done.stderr.decode("utf-8", "replace"))
        return None, done.returncode


def check(run_dir, before, meta, audit_script=HERE / "dwg_cad_audit.py"):
    """Audit both DXF copies, compare, hash the DWG files again. Return the record."""
    run_dir = Path(run_dir)
    policy = run_dir / "attribute-policy.json"
    policy.write_text(json.dumps(ATTRIBUTE_POLICY), encoding="utf-8")
    items, hashes = [], {}
    for drawing in DRAWINGS:
        dxf = run_dir / "dxf" / (drawing + ".dxf")
        out = run_dir / (drawing + ".audit.json")
        report, code = run_audit(dxf, out, policy, audit_script)
        items.append(item(drawing, "AutoCAD wrote the DXF copy", dxf.is_file(), "no DXF file"))
        items.extend(compare(drawing, report, code))
    # Hash after all audits, so that no later step can change a DWG unseen.
    for drawing in DRAWINGS:
        for label, path in (("source DWG", run_dir / (drawing + ".dwg")),
                            ("opened DWG copy", run_dir / "dxf" / (drawing + ".dwg"))):
            start, end = before.get(drawing), sha256(path)
            items.append(item(drawing, label + " SHA-256 unchanged", start is not None and start == end,
                              "before %s, after %s" % (start, end)))
            hashes["%s %s" % (drawing, label)] = {"before": start, "after": end}
    passed = all(row["result"] == "PASS" for row in items)
    return {
        "qualification": "archi-magic DWG audit, Phase 1 (issue #188)",
        "result": "PASS" if passed else "FAIL",
        "date": datetime.date.today().isoformat(),
        **meta,
        "audit_input": "DXF 2018 copy that AutoCAD wrote from a copy of each DWG",
        "fixtures": "seeded: non-standard layer, missing Xref, title block with one blank attribute, "
                    "unused block. control: title block with filled attributes.",
        "dwg_sha256": hashes,
        "items": items,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("run_dir", help="Folder with seeded.dwg, control.dwg and dxf/")
    parser.add_argument("--before", required=True, help="JSON: drawing name to SHA-256 before the audit")
    parser.add_argument("--acad-year", default="unknown")
    parser.add_argument("--acad-version", default="unknown")
    parser.add_argument("--accoreconsole-version", default="unknown")
    args = parser.parse_args(argv)
    try:
        import ezdxf
        with open(args.before, "r", encoding="utf-8-sig") as stream:
            before = {key: value.lower() for key, value in json.load(stream).items()}
        meta = {"autocad_year": args.acad_year, "autocad_version": args.acad_version,
                "accoreconsole_version": args.accoreconsole_version,
                "python": "%d.%d" % sys.version_info[:2], "ezdxf": ezdxf.__version__}
        record = check(args.run_dir, before, meta)
        with open(Path(args.run_dir) / "result.json", "w", encoding="utf-8") as stream:
            json.dump(record, stream, indent=2)
    except (ImportError, OSError, ValueError, KeyError, TypeError, AttributeError,
            subprocess.TimeoutExpired) as error:
        print("FAIL: the check could not run: %s" % error)
        return 2
    for row in record["items"]:
        print("  %s  %-7s  %s %s" % (row["result"], row["drawing"], row["item"], row["detail"]))
    print("Result: %s (%d items)" % (record["result"], len(record["items"])))
    return 0 if record["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
