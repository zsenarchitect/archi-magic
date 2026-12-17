"""Program completeness check (issue #615).

The space schedule is not the full program. Required service rooms
often stand in design standards, memos, a corrections log, or room
data sheets, and the schedule lists the main rooms only. This
script builds the full required-room table from every owner
document and checks it against the model rooms.

Input JSON:
  {"documents": [{"name": "space schedule", "date": "2026-01-15"},
                 {"name": "design standards", "date": "2026-03-01"}],
   "required": [{"room": "janitor", "min_area_m2": 6, "floor": "1",
                 "adjacency": "near toilets",
                 "rules": "outside door",
                 "source": "design standards",
                 "in_schedule": false}],
   "model_rooms": [{"name": "Janitor", "area_m2": 6.4,
                    "placed": true},
                   {"name": "Network", "area_m2": 0,
                    "placed": false}]}

One row per required room: minimum size, floor, adjacency, door
and plumbing rules, source document, and status. Status is
"placed" only for a placed model room with an area above zero.
An unplaced room element with the same name reports "unplaced",
never present. No matching model room reports "missing".
A room required by two documents with different values is a
conflict: the row keeps the newer document value and names both.
The report gives two counts: required rooms and placed rooms.

Run: python program_completeness.py program.json
Exit codes: 0 all required rooms placed, 1 gaps or conflicts,
2 bad input. The script only reads the input file.
"""

import json
import sys


def norm(name):
    return " ".join(str(name).strip().lower().split())


def check(data):
    docs = {norm(d["name"]): d for d in data.get("documents", [])}
    model = {}
    for room in data.get("model_rooms", []):
        model.setdefault(norm(room["name"]), []).append(room)

    merged = {}
    conflicts = []
    for req in data["required"]:
        key = norm(req["room"])
        if key not in merged:
            merged[key] = dict(req)
            merged[key]["sources"] = [req.get("source", "")]
            continue
        old = merged[key]
        old["sources"].append(req.get("source", ""))
        for field in ("min_area_m2", "floor"):
            if (req.get(field) is not None
                    and old.get(field) is not None
                    and req[field] != old[field]):
                old_date = docs.get(norm(old.get("source", "")),
                                    {}).get("date", "")
                new_date = docs.get(norm(req.get("source", "")),
                                    {}).get("date", "")
                newer = req if new_date >= old_date else old
                conflicts.append({
                    "room": old["room"], "field": field,
                    "values": [
                        {"source": old.get("source", ""),
                         "date": old_date, "value": old[field]},
                        {"source": req.get("source", ""),
                         "date": new_date, "value": req[field]}],
                    "kept": newer[field],
                    "kept_source": newer.get("source", "")})
                old[field] = newer[field]
                old["source"] = newer.get("source", "")
        if req.get("in_schedule"):
            old["in_schedule"] = True

    rows = []
    for key in sorted(merged):
        req = merged[key]
        candidates = model.get(key, [])
        placed = [r for r in candidates
                  if r.get("placed") and float(r.get("area_m2", 0)) > 0]
        if placed:
            status = "placed"
            area = max(float(r["area_m2"]) for r in placed)
        elif candidates:
            status = "unplaced"
            area = 0
        else:
            status = "missing"
            area = 0
        row = {"room": req["room"],
               "min_area_m2": req.get("min_area_m2"),
               "floor": req.get("floor"),
               "adjacency": req.get("adjacency", ""),
               "rules": req.get("rules", ""),
               "sources": req["sources"],
               "in_schedule": bool(req.get("in_schedule")),
               "status": status,
               "model_area_m2": area}
        if not row["in_schedule"]:
            row["note"] = ("not in the schedule, required by %s"
                           % ", ".join(s for s in req["sources"] if s))
        if (status == "placed" and req.get("min_area_m2") is not None
                and area < float(req["min_area_m2"])):
            row["note"] = ("placed but below the minimum: %.1f m2 "
                           "against %.1f m2"
                           % (area, float(req["min_area_m2"])))
        rows.append(row)

    placed_count = sum(1 for r in rows if r["status"] == "placed")
    return {"required_rooms": len(rows),
            "placed_rooms": placed_count,
            "unplaced_rooms": sum(1 for r in rows
                                  if r["status"] == "unplaced"),
            "missing_rooms": sum(1 for r in rows
                                 if r["status"] == "missing"),
            "conflicts": conflicts,
            "rows": rows}


def main(argv):
    if len(argv) != 2:
        print("usage: program_completeness.py program.json",
              file=sys.stderr)
        return 2
    try:
        with open(argv[1], encoding="utf-8") as handle:
            data = json.load(handle)
        result = check(data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("bad input: %s" % exc, file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    gaps = result["unplaced_rooms"] + result["missing_rooms"]
    return 1 if gaps or result["conflicts"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
