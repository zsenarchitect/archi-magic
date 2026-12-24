# -*- coding: utf-8 -*-
"""COMPUTE step for the MEP system assignment recipe (issue #186). Runs outside Revit.

    python mep_system_type_preview.py --read read.json --system-type "<name or id>" --out preview.json

The preview takes only the open, isolated rigid runs of the domain of the system
type. It names each other run that it skips, with the reason.
The compare after the dry run is in verify_commit.py (rows by element id).
Exit codes: 0 ok, 1 blocked, 2 bad input. Runs under CPython 3 and IronPython 2.7.
"""
import argparse
import io
import json
import sys

COLUMNS = ["ElementId", "Category", "System Type"]
MAX_RUNS = 500


def clean(text, escaped):
    return text.encode("ascii").decode("unicode_escape") if escaped else text


def skip_reason(row, type_id):
    if row["connected"] is None:
        return "Revit gave no connector state"
    if row["connected"]:
        return "connected: change the System Type of the network in Revit"
    if row["in_group"]:
        return "in a group"
    if row["status"] == "OwnedByOtherUser":
        return "borrowed by another user"
    if row["system_type"] == type_id and row["system"] is not None:
        return "already has this system type"
    return None


def plan(read, wanted):
    types = read["system_types"]
    escaped = bool(read.get("escaped"))
    found = [t for t in types if str(t["id"]) == wanted or clean(t["name"], escaped) == wanted]
    if len(found) != 1:
        raise ValueError("Name one system type of the model. Choices: %s" % ", ".join(
            "%s (%s)" % (clean(t["name"], escaped), t["id"]) for t in types))
    target = found[0]
    rows = read["elements"]
    if not isinstance(rows, list) or len(rows) > MAX_RUNS or len(set(r["id"] for r in rows)) != len(rows):
        raise ValueError("The read result has no complete, distinct run list.")
    steps, before, after, warnings = [], [], [], []
    for row in sorted(rows, key=lambda item: item["id"]):
        if row["category"] != target["domain"]:
            continue
        reason = skip_reason(row, target["id"])
        if reason:
            warnings.append({"row": row["id"], "text": "Skipped: %s." % reason, "blocking": False})
            continue
        steps.append({"id": row["id"], "before_type": row["system_type"], "before_system": row["system"],
                      "after_type": target["id"]})
        before.append([row["id"], row["category"], row["system_type"]])
        after.append([row["id"], row["category"], target["id"]])
    if not steps:
        warnings.append({"text": "No open, isolated run can take this system type.", "blocking": True})
    name = clean(target["name"], escaped)
    return {
        "kind": "change-preview", "recipe": "mep-system-assign",
        "title": "Assign MEP system type " + name, "keyColumn": COLUMNS[0], "columns": COLUMNS,
        "changedColumns": ["System Type"],
        "notes": ["System type %s is element %s." % (name, target["id"]),
                  "Revit can create one system for each run and name it. Check the names after Keep."],
        "params": {"system_type": target["id"], "domain": target["domain"]},
        "before": before, "after": after, "steps": steps, "warnings": warnings,
        "blocked": not steps, "ownership_ids": [step["id"] for step in steps],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--read", required=True)
    parser.add_argument("--system-type", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        with io.open(args.read, "r", encoding="utf-8-sig") as stream:
            read = json.load(stream)
        read = read.get("response", read)
        read = read.get("result", read)
        preview = plan(read, args.system_type)
        with io.open(args.out, "w", encoding="utf-8") as stream:
            stream.write(u"" + json.dumps(preview, indent=1, ensure_ascii=True))
    except (OSError, IOError, ValueError, KeyError, TypeError, AttributeError) as error:
        print("ERROR: %s" % error)
        return 2
    print("%d run(s) to assign, %d skipped." % (
        len(preview["steps"]), sum(1 for w in preview["warnings"] if "row" in w)))
    return 1 if preview["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
