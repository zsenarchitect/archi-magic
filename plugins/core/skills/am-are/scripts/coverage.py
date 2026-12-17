#!/usr/bin/env python3
"""Count ARE objective routes by division.

Reads data/objectives.json next to this skill. Prints, per division,
how many objectives route to a skill, a checklist or a gap, and lists
the checklist and gap objective numbers. It makes no code, contract
or design judgement.

    python plugins/core/skills/am-are/scripts/coverage.py
    python plugins/core/skills/am-are/scripts/coverage.py --division PDD
    python plugins/core/skills/am-are/scripts/coverage.py --json
"""
import argparse
import json
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DATA = SKILL_DIR / "data" / "objectives.json"
DIVISIONS = ("PcM", "PjM", "PA", "PPD", "PDD", "CE")
ROUTES = ("skill", "checklist", "gap")


def load_objectives(path):
    """Return the objective list from the JSON index at path."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["objectives"]


def summarize(objectives, division=None):
    """Return route counts and id lists, per division and in total."""
    codes = [division] if division else list(DIVISIONS)
    result = {}
    for code in codes:
        rows = [o for o in objectives if o["division"] == code]
        entry = {"total": len(rows)}
        for route in ROUTES:
            ids = [o["id"] for o in rows if o["route"] == route]
            entry[route] = len(ids)
            entry[route + "_ids"] = ids
        entry["checklist_with_support"] = len(
            [o for o in rows if o["route"] == "checklist" and o["skills"]])
        result[code] = entry
    if not division:
        total = {"total": len(objectives)}
        for route in ROUTES:
            ids = [o["id"] for o in objectives if o["route"] == route]
            total[route] = len(ids)
            total[route + "_ids"] = ids
        total["checklist_with_support"] = len(
            [o for o in objectives if o["route"] == "checklist" and o["skills"]])
        result["ALL"] = total
    return result


def format_text(summary):
    lines = []
    for code, entry in summary.items():
        lines.append("%s: total %d, skill %d, checklist %d "
                     "(%d with a support skill), gap %d" % (
                         code, entry["total"], entry["skill"],
                         entry["checklist"], entry["checklist_with_support"],
                         entry["gap"]))
        if entry["checklist_ids"]:
            lines.append("  checklist: " + ", ".join(entry["checklist_ids"]))
        if entry["gap_ids"]:
            lines.append("  gap: " + ", ".join(entry["gap_ids"]))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--division", choices=DIVISIONS,
                        help="show one division only")
    parser.add_argument("--json", action="store_true",
                        help="print machine-readable JSON")
    parser.add_argument("--data", default=str(DEFAULT_DATA),
                        help="path to objectives.json")
    args = parser.parse_args(argv)
    summary = summarize(load_objectives(args.data), args.division)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print(format_text(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
