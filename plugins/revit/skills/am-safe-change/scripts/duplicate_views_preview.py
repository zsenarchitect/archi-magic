# -*- coding: utf-8 -*-
"""COMPUTE step for the duplicate-views recipe. Runs outside Revit (CPython 3).

Plan one new plan view per level, all with one view template, from a
read_plan_view_setup.py result:

    python duplicate_views_preview.py --read read.json --source "Plan A" \
        --all-levels --prefix "Floor Plan" --out plan.json
    python duplicate_views_preview.py --read read.json --source 10 \
        --level "Level 1" --level "Level 2" --template "Template A" \
        --prefix "Floor Plan" --rule "<prefix> <level>" --out plan.json

The source plan view gives the plan view type and, unless --template is set,
the view template. The name rule has two fields, <prefix> and <level>.
The default rule is "<prefix> <level>". The plan blocks:
  - a source that is not a plan view, or a template that is not a template
    for the same kind of plan,
  - a name that is empty, has a character Revit refuses, or is used by any
    existing view or view template,
  - two new views with the same name (case-insensitive),
  - a level name that the project holds twice, or that was not found.
Exit codes: 0 ok, 1 blocked, 2 bad input. The output is a change-preview.
"""
from __future__ import print_function

import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import sheet_shift as ss  # noqa: E402  (unescape for IronPython ASCII text)

COLUMNS = ["LevelId", "Level", "Elevation (ft)", "New view name", "View type", "Template", "Status"]
FORBIDDEN = set('\\:{}[]|;<>?`~')
DEFAULT_RULE = "<prefix> <level>"
FIELD = re.compile(r"<(prefix|level)>|[<>]")


def load_read(data):
    """Accept the bare result or the whole run JSON."""
    if isinstance(data, dict) and "levels" not in data and "result" in data:
        data = data["result"]
        if isinstance(data, str):
            data = json.loads(data)
    if not isinstance(data, dict) or "levels" not in data or "views" not in data:
        raise ValueError("This is not a read_plan_view_setup.py result.")
    esc = bool(data.get("escaped"))

    def fix(text):
        return ss.unescape(text) if esc and text is not None else text

    def ident(value):
        return None if value is None else int(value)

    return {
        "document": fix(data.get("document", "")),
        "levels": [{"id": int(x["id"]), "name": fix(x["name"]), "elevation": float(x.get("elevation", 0.0))}
                   for x in data["levels"]],
        "plan_types": [{"id": int(x["id"]), "name": fix(x["name"]), "view_family": x.get("view_family", "")}
                       for x in data.get("plan_types", [])],
        "templates": [{"id": int(x["id"]), "name": fix(x["name"]), "view_type": x.get("view_type", "")}
                      for x in data.get("templates", [])],
        "views": [{"id": int(x["id"]), "name": fix(x["name"]), "kind": x.get("kind", "other"),
                   "view_type": x.get("view_type", ""), "type_id": ident(x.get("type_id")),
                   "level_id": ident(x.get("level_id")), "template_id": ident(x.get("template_id"))}
                  for x in data["views"]],
    }


def name_for(rule, prefix, level):
    """Expand the name rule. The rule has the fields <prefix> and <level> only."""
    if not isinstance(rule, str) or not rule.strip():
        raise ValueError("The name rule is empty.")
    for m in FIELD.finditer(rule):
        if m.group(1) is None:
            raise ValueError("The name rule can use only <prefix> and <level>. Found \"%s\"." % m.group(0))
    values = {"prefix": prefix, "level": level}
    return FIELD.sub(lambda m: values[m.group(1)], rule).strip()


def bad_name(name):
    if not name:
        return "the name is empty"
    found = sorted(set(c for c in name if c in FORBIDDEN))
    if found:
        return "the name has a character Revit refuses (%s)" % " ".join(found)
    if any(ord(c) < 32 for c in name):
        return "the name has a control character"
    return None


def pick(token, items, label):
    """One item by ID or exact name (case-insensitive). Returns (item, problem)."""
    text = str(token).strip()
    if text.isdigit():
        for item in items:
            if item["id"] == int(text):
                return item, None
    hits = [i for i in items if i["name"].lower() == text.lower()]
    if len(hits) == 1:
        return hits[0], None
    if not hits:
        return None, "%s \"%s\" was not found." % (label, text)
    return None, "%s name \"%s\" is used %d times (IDs %s). Use an ID." % (
        label, text, len(hits), ", ".join(str(h["id"]) for h in hits))


def level_list(read, levels, exclude):
    """Chosen levels in elevation order. Returns (levels, problems)."""
    problems, chosen = [], []
    if levels in (None, "all", ["all"]):
        chosen = list(read["levels"])
        names = {}
        for lv in chosen:
            names.setdefault(lv["name"].lower(), []).append(lv)
        for key, group in sorted(names.items()):
            if len(group) > 1:
                problems.append("The project has %d levels named \"%s\" (IDs %s). Pick them by ID." % (
                    len(group), group[0]["name"], ", ".join(str(g["id"]) for g in group)))
    else:
        for token in levels:
            lv, problem = pick(token, read["levels"], "Level")
            if problem:
                problems.append(problem)
            elif lv not in chosen:
                chosen.append(lv)
    for token in exclude or []:
        lv, problem = pick(token, read["levels"], "Excluded level")
        if problem:
            problems.append(problem)
        elif lv in chosen:
            chosen.remove(lv)
    chosen.sort(key=lambda lv: (lv["elevation"], lv["id"]))
    return chosen, problems


def plan(read, source, levels, prefix, template=None, rule=DEFAULT_RULE, exclude=None, title=None):
    """Compute the change preview. `read` comes from load_read."""
    blocked, warnings = [], []
    src, problem = pick(source, [v for v in read["views"] if v["kind"] == "plan"], "Source plan view")
    plan_type = None
    template_row = None
    if problem:
        blocked.append(problem)
    else:
        plan_type = next((t for t in read["plan_types"] if t["id"] == src["type_id"]), None)
        if plan_type is None:
            blocked.append("The plan view type of \"%s\" is not in the read." % src["name"])
        wanted = template if template not in (None, "") else src["template_id"]
        if wanted is None:
            blocked.append("Source view \"%s\" has no view template. Name one with --template." % src["name"])
        else:
            template_row, problem = pick(wanted, read["templates"], "View template")
            if problem:
                blocked.append(problem)
            elif plan_type is not None and template_row["view_type"] != plan_type["view_family"]:
                blocked.append("View template \"%s\" is for %s. The new views are %s." % (
                    template_row["name"], template_row["view_type"], plan_type["view_family"]))
    if not isinstance(prefix, str) or not prefix.strip():
        blocked.append("The name prefix is empty.")
    chosen, problems = level_list(read, levels, exclude)
    blocked.extend(problems)
    if not chosen and not problems:
        blocked.append("No level is selected.")

    existing = {}
    for v in read["views"]:
        existing.setdefault(v["name"].lower(), v)
    for t in read["templates"]:
        existing.setdefault(t["name"].lower(), {"id": t["id"], "name": t["name"], "kind": "template"})

    rows, names = [], {}
    for lv in chosen:
        try:
            name = name_for(rule, prefix or "", lv["name"])
        except ValueError as error:
            blocked.append(str(error))
            break
        names.setdefault(name.lower(), []).append(lv)
        rows.append((lv, name))
    state = {}
    for lv, name in rows:
        reason = bad_name(name)
        hit = existing.get(name.lower())
        if reason is None and hit is not None:
            reason = "a %s named \"%s\" exists (ID %d)" % (
                "view template" if hit["kind"] == "template" else "view", hit["name"], hit["id"])
        if reason is None and len(names[name.lower()]) > 1:
            reason = "%d new views would have this name" % len(names[name.lower()])
        if reason is not None:
            state[lv["id"]] = "BLOCKED: " + reason
            blocked.append("Level \"%s\": %s." % (lv["name"], reason))
        # Level that already shows a plan of the same type: tell, do not block.
        if src is not None and src.get("type_id") is not None:
            same = [v for v in read["views"] if v["kind"] == "plan" and v["level_id"] == lv["id"]
                    and v["type_id"] == src["type_id"]]
            if same:
                warnings.append("Level \"%s\" already has %d plan view%s of this type, for example \"%s\"." % (
                    lv["name"], len(same), "" if len(same) == 1 else "s", same[0]["name"]))

    type_name = plan_type["name"] if plan_type else ""
    template_name = template_row["name"] if template_row else ""
    before, after, steps = [], [], []
    for order, (lv, name) in enumerate(rows, 1):
        head = [lv["id"], lv["name"], round(lv["elevation"], 3)]
        before.append(head + ["", type_name, "", "Absent"])
        after.append(head + [name, type_name, template_name, state.get(lv["id"], "New")])
        steps.append({"order": order, "level_id": lv["id"], "level_name": lv["name"], "name": name,
                      "type_id": plan_type["id"] if plan_type else None,
                      "template_id": template_row["id"] if template_row else None})
    return {
        "kind": "change-preview",
        "title": title or "Create %d plan view%s from template \"%s\"" % (
            len(rows), "" if len(rows) == 1 else "s", template_name),
        "keyColumn": "LevelId",
        "columns": COLUMNS,
        "changedColumns": ["New view name", "Template", "Status"],
        "before": before,
        "after": after,
        "warnings": warnings,
        "blocked": blocked,
        "steps": steps,
        "document": read["document"],
        "source_view": {"id": src["id"], "name": src["name"]} if src else None,
        "next": "After Keep, put the new views on sheets with recipes/sheets-and-views/create-sheets.md and recipes/sheets-and-views/place-sheet-views.md.",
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
    out.append("Plan is blocked. Nothing can be applied." if preview["blocked"]
               else "Creates %d view%s." % (len(rows), "" if len(rows) == 1 else "s"))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--read", required=True)
    ap.add_argument("--source", required=True, help="source plan view: exact name or ID")
    ap.add_argument("--level", action="append", default=[], dest="levels", help="level name or ID (repeat)")
    ap.add_argument("--all-levels", action="store_true")
    ap.add_argument("--exclude-level", action="append", default=[], dest="exclude")
    ap.add_argument("--template", help="view template name or ID; default is the source view's template")
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--rule", default=DEFAULT_RULE)
    ap.add_argument("--title")
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if bool(args.levels) == bool(args.all_levels):
            raise ValueError("Use --all-levels or one or more --level, not both and not neither.")
        with io.open(args.read, "r", encoding="utf-8-sig") as f:
            read = load_read(json.load(f))
        preview = plan(read, args.source, "all" if args.all_levels else args.levels, args.prefix,
                       args.template, args.rule, args.exclude, args.title)
    except (OSError, KeyError, TypeError, ValueError) as error:
        print("Duplicate views preview failed. %s" % error, file=sys.stderr)
        return 2
    with io.open(args.out, "w", encoding="utf-8") as f:
        f.write(json.dumps(preview, indent=2, ensure_ascii=False) + u"\n")
    print(table(preview))
    return 1 if preview["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
