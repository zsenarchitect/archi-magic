#!/usr/bin/env python3
"""Make an edit request for the AutoCAD command AMCADAPPLYREQUEST (issue #188).

Input 1: the target list that the AutoCAD command AMCADTARGETS writes (JSON).
Input 2: a plan with plain names (JSON). All keys are optional:

  {
    "rename_layers":   {"Old name": "New name"},
    "map_layers":      {"Source layer": "Existing destination layer"},
    "repath_xrefs":    {"Xref name": "refs/background.dwg"},
    "approved_root":   "C:\\\\Work\\\\ProjectA",
    "fill_attributes": [{"block": "TITLE", "tag": "DRAWN_BY", "before": "", "after": "AM"}],
    "purge":           {"layers": ["Name"], "blocks": ["Name"], "dim_styles": ["Name"]},
    "erase_empty_texts": true
  }

Output: one new request file, with at most 100 rows. This script changes no drawing.
Python 3, no packages. Exit codes: 0 written, 2 the plan does not fit.
"""
import argparse
import json
from pathlib import Path
import sys

FORMAT = "archi-magic-cad-targets-1"
PLAN_KEYS = {"rename_layers", "map_layers", "repath_xrefs", "approved_root", "fill_attributes", "purge", "erase_empty_texts"}
PURGE_KINDS = {"layers": "purge_layer", "blocks": "purge_block", "dim_styles": "purge_dim_style"}
MAX_ROWS = 100
MAX_BYTES = 64 * 1024


class PlanError(ValueError):
    pass


def find(rows, name, what):
    """One row by name. AutoCAD names ignore case."""
    hits = [row for row in rows if row["name"].casefold() == name.casefold()]
    if len(hits) != 1:
        raise PlanError("%s is not in the drawing: %s" % (what, name))
    return hits[0]


def layer(targets, name):
    row = find(targets["layers"], name, "The layer")
    if not row["editable"]:
        raise PlanError("The layer is locked, reserved or from an Xref: %s" % name)
    return row


def row(kind, target, before, **more):
    return dict({"kind": kind, "handle": target["handle"], "native_class": target["native_class"], "before": before}, **more)


def build_rows(targets, plan):
    """The edit rows for one plan. Raises PlanError when a name does not fit the drawing."""
    if targets.get("format") != FORMAT:
        raise PlanError("The target list is not from AMCADTARGETS.")
    unknown = set(plan) - PLAN_KEYS
    if unknown:
        raise PlanError("Unknown plan keys: %s" % ", ".join(sorted(unknown)))
    rows = []

    for old, new in plan.get("rename_layers", {}).items():
        source = layer(targets, old)
        if source["current"]:
            raise PlanError("The layer is the current layer. Make a different layer current first: %s" % old)
        if any(item["name"].casefold() == new.casefold() for item in targets["layers"]):
            raise PlanError("The new layer name exists. Use map_layers to move the objects: %s" % new)
        rows.append(row("rename_layer", source, source["name"], after=new))

    for old, new in plan.get("map_layers", {}).items():
        source, destination = layer(targets, old), layer(targets, new)
        if source["handle"] == destination["handle"]:
            raise PlanError("The source and destination layer are the same: %s" % old)
        found = [item for item in targets["entities"] if item["layer"] == source["handle"]]
        if not found:
            raise PlanError("No object in a layout is on the layer: %s" % old)
        rows += [row("map_entity", item, source["handle"], after=destination["handle"]) for item in found]

    for name, path in plan.get("repath_xrefs", {}).items():
        if not plan.get("approved_root"):
            raise PlanError("Give approved_root for repath_xrefs.")
        xref = find(targets["xrefs"], name, "The Xref")
        rows.append(row("repath_xref", xref, xref["path"], after=path, approved_root=plan["approved_root"]))

    for want in plan.get("fill_attributes", []):
        found = [item for item in targets["attributes"]
                 if item["block"].casefold() == want["block"].casefold() and item["tag"] == want["tag"]
                 and item["text"] == want["before"]]
        if not found:
            raise PlanError("No attribute matches %s:%s with the old text." % (want["block"], want["tag"]))
        for item in found:
            if not item["editable"]:
                raise PlanError("The attribute is a field, constant or multiline: %s:%s" % (want["block"], want["tag"]))
            rows.append(row("fill_attribute", item, item["text"], after=want["after"],
                            owner_handle=item["owner_handle"], tag=item["tag"]))

    purge = plan.get("purge", {})
    if set(purge) - set(PURGE_KINDS):
        raise PlanError("Purge accepts only: %s" % ", ".join(sorted(PURGE_KINDS)))
    for group, names in purge.items():
        for name in names:
            item = find(targets["purge"][group], name, "The purge candidate")
            more = {"owned_handles": item["owned_handles"]} if group == "blocks" else {}
            rows.append(row(PURGE_KINDS[group], item, item["name"], **more))

    if plan.get("erase_empty_texts"):
        by_handle = {item["handle"]: item for item in targets["entities"]}
        rows += [row("erase_empty_text", by_handle[handle], "") for handle in targets["empty_texts"]]

    if not rows:
        raise PlanError("The plan has no edits.")
    handles = [item["handle"] for item in rows]
    if len(set(handles)) != len(handles):
        raise PlanError("The plan edits one object two times. Make two plans.")
    return rows


def build_request(targets, rows):
    """The request text. AMCADAPPLYREQUEST accepts 100 rows and 64 KiB."""
    if len(rows) > MAX_ROWS:
        raise PlanError("The plan has %d rows. The limit is %d. Make a smaller plan." % (len(rows), MAX_ROWS))
    head = {key: targets[key] for key in ("drawing_fingerprint", "drawing_version", "file_sha256")}
    text = json.dumps(dict(head, edits=rows), indent=1)
    if len(text) > MAX_BYTES:
        raise PlanError("The request is larger than 64 KiB. Make a smaller plan.")
    return text


def preview(targets, rows):
    names = {item["handle"]: item["name"] for item in targets["layers"]}
    lines = ["| Edit | Handle | Before | After |", "|---|---|---|---|"]
    for item in rows:
        before, after = item["before"], item.get("after", "(removed)")
        if item["kind"] == "map_entity":
            before, after = names[before], names[after]
        lines.append("| %s | %s | %s | %s |" % tuple(
            str(cell).replace("|", "\\|") for cell in (item["kind"], item["handle"], before or "(empty)", after)))
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Make an edit request for AMCADAPPLYREQUEST.")
    parser.add_argument("targets", help="JSON file from the AutoCAD command AMCADTARGETS")
    parser.add_argument("plan", help="JSON file with the plan")
    parser.add_argument("--output", required=True, help="new request file (.json)")
    args = parser.parse_args(argv)
    try:
        targets = json.loads(Path(args.targets).read_text(encoding="utf-8"))
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
        rows = build_rows(targets, plan)
        text = build_request(targets, rows)
        with open(args.output, "x", encoding="utf-8") as stream:
            stream.write(text)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print("FAIL: %s" % error, file=sys.stderr)
        return 2
    print(preview(targets, rows))
    print("Request: %s" % args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
