# -*- coding: utf-8 -*-
"""Report the storeys at grade from a read_storeys_at_grade.py result.

Run from a terminal (CPython 3), not from Revit:

    python storeys_report.py --read storeys.json [--out report.json]
        [--confirmed-level "Level 1"] [--entrance 12,34] [--not-entrance 56]
        [--site-tolerance-m 0.5] [--vestibule-max-neighbours 2]
        [--vestibule-max-area-m2 25]

Exit 0: the architect confirmed each level with a result. Exit 1: not
confirmed; do not use the result for a decision. Exit 2: bad input.
"""
from __future__ import print_function

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))

import payload  # noqa: E402
import storeys_at_grade  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description="am-modeling-helpers storeys at grade")
    parser.add_argument("--read", required=True, help="read_storeys_at_grade.py result JSON")
    parser.add_argument("--out", help="report JSON to write")
    parser.add_argument("--confirmed-level", action="append", default=[],
                        help="level that the architect checked in 3D or section; repeat")
    parser.add_argument("--entrance", help="door ids that the architect names as entrances")
    parser.add_argument("--not-entrance", help="door ids that the architect rejects")
    parser.add_argument("--site-tolerance-m", type=float, default=0.5)
    parser.add_argument("--vestibule-max-neighbours", type=int, default=2)
    parser.add_argument("--vestibule-max-area-m2", type=float, default=25.0)
    args = parser.parse_args(argv)
    try:
        read = payload.load_read(args.read, "storeys-read")
        report = storeys_at_grade.analyze(
            read, payload.parse_ids(args.entrance), payload.parse_ids(args.not_entrance),
            args.confirmed_level, args.site_tolerance_m, args.vestibule_max_neighbours,
            args.vestibule_max_area_m2)
    except (ValueError, KeyError, TypeError) as exc:  # InputError is a ValueError
        print("storeys_report: %s" % exc)
        return 2
    if args.out:
        payload.write_json(args.out, report)
    names = dict((row["id"], row["name"]) for row in report["levels"])
    print("Phase: %s" % report["phase"])
    print(payload.table(
        [[r["name"], "%.2f" % (r["elevation_ft"] * 0.3048), r["outside_doors"],
          r["entrance_doors"], r["possible_doors"], r["status"], r["site"],
          "yes" if r["confirmed"] else "no"] for r in report["levels"]],
        ["Level", "Elevation m", "Outside doors", "Entrance", "Weak", "Status", "Site model",
         "Confirmed"]))
    if report["doors"]:
        print("")
        print(payload.table(
            [[d["id"], d.get("mark"), names.get(d["level_id"]), d["evidence_text"],
              "rejected by the architect" if d["rejected"] else d["uncertain"]]
             for d in report["doors"]],
            ["Door id", "Mark", "Level", "Evidence", "Not certain"]))
    if report["spaces"]:
        print("")
        print(payload.table(
            [[s["id"], s["number"], s["name"], names.get(s["level_id"]), s["class"], s["via"]]
             for s in report["spaces"]],
            ["Room id", "Number", "Name", "Level", "Class by links", "Via room id"]))
    print("")
    for note in report["notes"]:
        print(note)
    return 0 if report["decision_ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
