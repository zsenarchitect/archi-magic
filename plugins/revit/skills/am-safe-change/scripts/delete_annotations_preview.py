# -*- coding: utf-8 -*-
"""COMPUTE step for the delete-annotations recipe. Runs outside Revit (CPython 3).

Plan the deletion of tags by their text, from a read_annotations.py result:

    python delete_annotations_preview.py --read read.json --text "K-01" \
        [--category "Keynote Tags"] [--view "Plan A" ...] \
        --out preview.json --annotations-out annotations.json

--text is the exact tag text (after trimming). One `deletions` entry is made for each tag.
The preview also lists the dependents that Revit regenerates, so that
dry_run_checks.py change-list has no surprise:
  - Views always (the view that owns the tag),
  - Sheets and Title Blocks when a chosen view is on a sheet,
  - for Keynote Tags, one named uncategorized keynote tracker element.
The annotations file holds the text before (and null after) for each tag.
It blocks: no matching tag, an empty --text, a tag in a view that the read did not list.
Exit codes: 0 ok, 1 blocked, 2 bad input.
"""
from __future__ import print_function

import argparse
import io
import json
import sys

COLUMNS = ["ElementId", "View", "Category", "Text", "Status"]
TRACKER = {"name": "Keynote Tags On Sheets Tracker", "class": "Element"}


def plan(read, text, category=None, views=None, title=None):
    if not isinstance(read, dict) or "tags" not in read or "views" not in read:
        raise ValueError("This is not a read_annotations.py result.")
    wanted = (text or "").strip()
    if not wanted:
        raise ValueError("Give the exact tag text with --text.")
    by_view = dict((v["id"], v) for v in read["views"])
    chosen = [v for v in read["views"] if not views or v["name"] in views]
    if views:
        missing = sorted(set(views) - set(v["name"] for v in read["views"]))
        if missing:
            raise ValueError("The read has no view named: %s." % ", ".join(missing))
    chosen_ids = set(v["id"] for v in chosen)
    rows = []
    for tag in read["tags"]:
        if tag["view_id"] not in chosen_ids or (tag.get("text") or "").strip() != wanted:
            continue
        if category and tag.get("category") != category:
            continue
        rows.append(tag)
    blocked, warnings = [], []
    if not rows:
        blocked.append("No tag with the text %r in the chosen views. Nothing to delete." % wanted)
    rows.sort(key=lambda t: (by_view[t["view_id"]]["name"], t["id"]))
    categories = sorted(set(t.get("category") or "(no category)" for t in rows))
    count_by_view = {}
    for t in rows:
        name = by_view[t["view_id"]]["name"]
        count_by_view[name] = count_by_view.get(name, 0) + 1
    on_sheet = [v["name"] for v in chosen if v["id"] in set(t["view_id"] for t in rows) and v.get("on_sheet")]
    expected = ["Views"]
    if on_sheet:
        expected += ["Sheets", "Title Blocks"]
        warnings.append("%d view(s) are on sheets. Revit regenerates each sheet and its title block."
                        % len(on_sheet))
    uncategorized = []
    if "Keynote Tags" in categories:
        uncategorized.append(dict(TRACKER))
    before = [[t["id"], by_view[t["view_id"]]["name"], t.get("category"), t.get("text"), "Tag"] for t in rows]
    after = [[t["id"], by_view[t["view_id"]]["name"], t.get("category"), t.get("text"), "Deleted"] for t in rows]
    return {
        "kind": "change-preview",
        "title": title or "Delete %d tag(s) with the text %s" % (len(rows), wanted),
        "keyColumn": "ElementId", "columns": COLUMNS, "changedColumns": ["Status"],
        "before": before, "after": after, "warnings": warnings, "blocked": blocked,
        "deletions": [{"id": t["id"], "category": t.get("category") or "(no category)",
                       "name": "%s | %s" % (t.get("text"), by_view[t["view_id"]]["name"])} for t in rows],
        "edited_categories": categories,
        "expected_dependent_categories": expected,
        "expected_uncategorized": uncategorized,
        "counts_by_view": count_by_view,
        "document": read.get("document"),
    }


def annotation_rows(preview, read):
    """Text before and after for dry_run_checks.py change-list --annotations."""
    texts = dict((t["id"], t.get("text")) for t in read["tags"])
    return {"annotations": [{"id": d["id"], "category": d["category"], "before": texts[int(d["id"])],
                             "after": None} for d in preview["deletions"]]}


def table(preview):
    out = [preview["title"]]
    for view, n in sorted(preview["counts_by_view"].items()):
        out.append("- %s: %d" % (view, n))
    for text in preview["blocked"]:
        out.append("BLOCKED: " + text)
    for text in preview["warnings"]:
        out.append("Note: " + text)
    out.append("Deletes %d element(s)." % len(preview["deletions"]))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--read", required=True)
    ap.add_argument("--text", required=True)
    ap.add_argument("--category")
    ap.add_argument("--view", action="append", default=[], dest="views")
    ap.add_argument("--title")
    ap.add_argument("--out", required=True)
    ap.add_argument("--annotations-out")
    args = ap.parse_args(argv)
    try:
        with io.open(args.read, "r", encoding="utf-8-sig") as f:
            read = json.load(f)
        if isinstance(read, dict) and "tags" not in read and isinstance(read.get("result"), dict):
            read = read["result"]
        preview = plan(read, args.text, args.category, args.views, args.title)
        notes = annotation_rows(preview, read)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print("Delete annotations preview failed. %s" % error, file=sys.stderr)
        return 2
    with io.open(args.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(preview, indent=2, ensure_ascii=False) + u"\n")
    if args.annotations_out:
        with io.open(args.annotations_out, "w", encoding="utf-8") as f:
            f.write(json.dumps(notes, indent=2, ensure_ascii=False) + u"\n")
    print(table(preview))
    return 1 if preview["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
