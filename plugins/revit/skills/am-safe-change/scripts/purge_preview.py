# -*- coding: utf-8 -*-
"""COMPUTE step for the purge-unused-types recipe. Runs outside Revit (CPython 3).

Plan the deletion of named types and of the materials they use, from a
read_type_usage.py result:

    python purge_preview.py --read read.json --type "Type A" --type 1234 \
        --material "Material A" --out preview.json

Each --type and --material value is an exact name (case-insensitive) or an
element ID. The plan puts every type before the materials. It blocks:
  - a type with placed instances,
  - a type or material that the read did not find, or a name that matches twice,
  - a material that a type outside the plan still uses (the message names the
    type, so the user can decide to add it),
  - every type of one category (Revit keeps one type per category),
  - an incomplete read (a warning, not a block, when only the family scan stopped).

The output is a change-preview with a `deletions` list for delete_approval.py.
Exit codes: 0 ok, 1 blocked, 2 bad input.
"""
from __future__ import print_function

import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import sheet_shift as ss  # noqa: E402  (unescape for IronPython ASCII text)

COLUMNS = ["ElementId", "Order", "Kind", "Category", "Name", "Placed", "Status"]


def load_read(data):
    """Accept the bare result or the whole run JSON. Returns types and materials."""
    if isinstance(data, dict) and "types" not in data and "result" in data:
        data = data["result"]
        if isinstance(data, str):
            data = json.loads(data)
    if not isinstance(data, dict) or "types" not in data or "materials" not in data:
        raise ValueError("This is not a read_type_usage.py result.")
    esc = bool(data.get("escaped"))

    def fix(text):
        return ss.unescape(text) if esc else text

    types = []
    for t in data["types"]:
        types.append({"id": int(t["id"]), "name": fix(t["name"]), "category": fix(t["category"]),
                      "placed": int(t["placed"]), "material_ids": [int(m) for m in t.get("material_ids", [])]})
    materials = []
    for m in data["materials"]:
        users = [{"id": int(u["id"]), "name": fix(u["name"]), "category": fix(u["category"]),
                  "placed": (None if u.get("placed") is None else int(u["placed"]))}
                 for u in m.get("used_by", [])]
        materials.append({"id": int(m["id"]), "name": fix(m["name"]), "used_by": users})
    return {"document": fix(data.get("document", "")), "types": types, "materials": materials,
            "families_complete": data.get("families_complete", True) is not False,
            "categories": [fix(c) for c in data.get("categories", [])]}


def resolve(token, items, label):
    """One item by ID or exact name. Returns (item, problem)."""
    text = str(token).strip()
    if text.isdigit():
        for item in items:
            if item["id"] == int(text):
                return item, None
        return None, "%s %s was not found in the read." % (label, text)
    hits = [i for i in items if i["name"].lower() == text.lower()]
    if not hits:
        return None, "%s \"%s\" was not found in the read." % (label, text)
    if len(hits) > 1:
        ids = ", ".join(str(i["id"]) for i in hits)
        return None, "%s name \"%s\" matches %d items (IDs %s). Use an ID." % (label, text, len(hits), ids)
    return hits[0], None


def plan(read, type_tokens, material_tokens, title=None):
    """Compute the change preview. `read` comes from load_read."""
    blocked, warnings = [], []
    chosen_types, chosen_materials = [], []
    seen = set()
    for token in type_tokens:
        item, problem = resolve(token, read["types"], "Type")
        if problem:
            blocked.append(problem)
        elif item["id"] not in seen:
            seen.add(item["id"])
            chosen_types.append(item)
    seen = set()
    for token in material_tokens:
        item, problem = resolve(token, read["materials"], "Material")
        if problem:
            blocked.append(problem)
        elif item["id"] not in seen:
            seen.add(item["id"])
            chosen_materials.append(item)
    if not chosen_types and not chosen_materials and not blocked:
        blocked.append("Nothing to delete. Name at least one type or material.")

    plan_type_ids = set(t["id"] for t in chosen_types)
    status = {}
    for t in chosen_types:
        if t["placed"] > 0:
            msg = "%d placed instance%s use this type" % (t["placed"], "" if t["placed"] == 1 else "s")
            status[("type", t["id"])] = "BLOCKED: " + msg
            blocked.append("Type \"%s\" (ID %d): %s. Change or delete the instances first." % (t["name"], t["id"], msg))
    # Revit keeps at least one type in a category.
    for category in sorted(set(t["category"] for t in chosen_types)):
        all_ids = set(t["id"] for t in read["types"] if t["category"] == category)
        if all_ids and all_ids <= plan_type_ids:
            blocked.append("The plan deletes every %s type. Revit keeps at least one. Remove one type from the plan." % category)
    for m in chosen_materials:
        outside = [u for u in m["used_by"] if u["id"] not in plan_type_ids]
        if outside:
            names = "; ".join("%s \"%s\" (ID %d, %s)" % (
                u["category"], u["name"], u["id"],
                "placed unknown" if u["placed"] is None else "%d placed" % u["placed"]) for u in outside[:6])
            more = "" if len(outside) <= 6 else " and %d more" % (len(outside) - 6)
            status[("material", m["id"])] = "BLOCKED: used by %d type%s outside the plan" % (
                len(outside), "" if len(outside) == 1 else "s")
            blocked.append("Material \"%s\" (ID %d) is still used by %s%s. "
                           "Add the unplaced type to the plan, or keep the material." % (m["name"], m["id"], names, more))
    if chosen_materials and not read["families_complete"]:
        warnings.append("The family type scan stopped early. A loaded family type can still use a planned material. "
                        "Read again with a narrower scope, or rely on the dry run list.")
    warnings.append("Instance material parameters, view filters and appearance overrides are not read. "
                    "The Revit dry run lists everything that would go.")

    # Types first, then the materials they use.
    ordered = [("type", t) for t in chosen_types] + [("material", m) for m in chosen_materials]
    before, after, steps, deletions = [], [], [], []
    for order, (kind, item) in enumerate(ordered, 1):
        category = item["category"] if kind == "type" else "Materials"
        placed = str(item["placed"]) if kind == "type" else ""
        label = "Type" if kind == "type" else "Material"
        state = status.get((kind, item["id"]), "OK")
        row = [item["id"], order, label, category, item["name"], placed]
        before.append(row + ["Present"])
        after.append(row + ["Deleted" if state == "OK" else state])
        steps.append({"order": order, "kind": kind, "id": item["id"], "name": item["name"], "category": category})
        deletions.append({"id": str(item["id"]), "category": category + (" (type)" if kind == "type" else ""),
                          "name": item["name"]})
    return {
        "kind": "change-preview",
        "title": title or "Purge %d type%s and %d material%s" % (
            len(chosen_types), "" if len(chosen_types) == 1 else "s",
            len(chosen_materials), "" if len(chosen_materials) == 1 else "s"),
        "keyColumn": "ElementId",
        "columns": COLUMNS,
        "changedColumns": ["Status"],
        "before": before,
        "after": after,
        "warnings": warnings,
        "blocked": blocked,
        "steps": steps,
        "deletions": deletions,
        "document": read["document"],
    }


def table(preview):
    """Plain text table for the chat."""
    widths = [len(c) for c in COLUMNS]
    rows = [[str(v) for v in r] for r in preview["after"]]
    for r in rows:
        widths = [max(w, len(v)) for w, v in zip(widths, r)]
    line = lambda r: "  ".join(v.ljust(w) for v, w in zip(r, widths)).rstrip()  # noqa: E731
    out = [preview["title"], line(COLUMNS)]
    out.extend(line(r) for r in rows)
    for text in preview["blocked"]:
        out.append("BLOCKED: " + text)
    for text in preview["warnings"]:
        out.append("Note: " + text)
    out.append("Deletes %d element%s (types first, then materials)." % (
        len(rows), "" if len(rows) == 1 else "s") if not preview["blocked"] else "Plan is blocked. Nothing can be applied.")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--read", required=True)
    ap.add_argument("--type", action="append", default=[], dest="types")
    ap.add_argument("--material", action="append", default=[], dest="materials")
    ap.add_argument("--title")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        with io.open(args.read, "r", encoding="utf-8-sig") as f:
            read = load_read(json.load(f))
        preview = plan(read, args.types, args.materials, args.title)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print("Purge preview failed. %s" % error, file=sys.stderr)
        return 2
    with io.open(args.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(preview, indent=2, ensure_ascii=False) + u"\n")
    print(table(preview))
    return 1 if preview["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
