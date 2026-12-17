# -*- coding: utf-8 -*-
"""COMPUTE and VERIFY steps for the bulk names recipe. Runs outside Revit (CPython 3).

Compute a preview from a read_names.py result and a table of new names:
    python names_preview.py compute --read read.json --table names.csv [--skip-owned]
        [--title "..."] --out preview.json
    python names_preview.py compute --read read.json --pattern "<TEXT> @ {place}"
        --fields fields.json [--skip-owned] --out preview.json

The table has one row for each element: `id,new_name` (comma or tab, a header
row is fine). Put a name with a comma in double quotes. A row left out of the
table keeps its name. The pattern text has fields in braces. The built-in
fields are {name} and {number}. fields.json maps an id to its own fields, for
example {"123": {"place": "Level 1"}}.

Compare a later result (apply dry run, or a fresh read) with the preview:
    python names_preview.py compare --preview preview.json --actual run.json

Show the side-effect counts of a dry run:
    python names_preview.py side-effects --preview preview.json --dryrun dryrun.json

Input files may be the bare result or the whole run record. Exit codes:
0 ok, 1 differences or blocked, 2 bad input.

What the compute step checks:
- An empty name, or a name with a character that Revit does not accept
  (\\ : { } [ ] | ; < > ? ` ~ or a line break), blocks the plan.
- Views need unique names (case does not matter). A name that two rows share, or
  that another view already has, blocks the plan. Sheets may share a name in
  Revit, so a repeated sheet name is only a warning.
- A swap of two names, or a longer ring of names, is allowed. The steps then
  use a temporary name for one element (for example "__tmp_123"), so no step
  makes a duplicate. The final name of each element is the one in the table.
- A row where the new name equals the old name counts as unchanged. It has no step.
- Sheet numbers do not change here. Use sheet-renumber for numbers.
"""
from __future__ import print_function

import argparse
import csv
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
import sheet_shift as ss  # noqa: E402
import side_effects as se  # noqa: E402

FORBIDDEN = u"\\:{}[]|;<>?`~"
MAX_NAME = 255
FIELD_RE = re.compile(r"\{([A-Za-z0-9_ -]+)\}")


def load_json(path):
    with io.open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def load_read(data):
    """The read result as a dict with unescaped names (bare or inside the run record)."""
    if isinstance(data, dict) and isinstance(data.get("response"), dict):
        data = data["response"]
    if isinstance(data, dict) and "items" not in data and "result" in data:
        data = data["result"]
    if not isinstance(data, dict) or "items" not in data:
        raise ValueError("The read result has no items (check status and error).")
    if data.get("escaped"):
        data = dict(data)
        data["items"] = [_unescape_item(i) for i in data["items"]]
        data["context_names"] = [dict(c, name=ss.unescape(c["name"])) for c in data.get("context_names") or []]
    return data


def _unescape_item(item):
    out = dict(item)
    for key in ("name", "number", "owner"):
        if out.get(key):
            out[key] = ss.unescape(out[key])
    return out


def parse_table(text):
    """Rows (id, new_name) from CSV or TSV text. A header row is skipped."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("The table is empty.")
    delimiter = "\t" if "\t" in lines[0] else ","
    rows = []
    for fields in csv.reader(lines, delimiter=delimiter):
        if len(fields) != 2:
            raise ValueError("Each table row needs two columns: id and new name. Bad row: %r" % (fields,))
        ident, name = fields[0].strip(), fields[1]
        if not rows and not re.match(r"^[0-9]+\Z", ident):
            continue  # header row
        if not re.match(r"^[0-9]+\Z", ident):
            raise ValueError("The id %r is not a number." % ident)
        rows.append((int(ident), name))
    if not rows:
        raise ValueError("The table has no rows.")
    return rows


def expand_pattern(pattern, items, fields):
    """Rows (id, new_name) from a pattern. A field with no value is an error."""
    rows, errors = [], []
    for item in items:
        values = dict(fields.get(str(item["id"]), {}))
        values.setdefault("name", item["name"])
        values.setdefault("number", item.get("number"))

        def fill(match, values=values, item=item):
            key = match.group(1)
            value = values.get(key)
            if value is None:
                errors.append((item["id"], "Field {%s} has no value." % key))
                return ""
            return u"%s" % value
        rows.append((item["id"], FIELD_RE.sub(fill, pattern)))
    return rows, errors


def check_name(name):
    """Text of the problem with a new name, or None."""
    if not name or not name.strip():
        return "The new name is empty."
    bad = sorted(set(c for c in name if c in FORBIDDEN or c in u"\r\n\t"))
    if bad:
        return "The new name has a character that Revit does not accept: %s" % " ".join(
            repr(c)[1:-1] if c in u"\r\n\t" else c for c in bad)
    if len(name) > MAX_NAME:
        return "The new name is longer than %d characters." % MAX_NAME
    return None


def _key(name):
    return name.lower()


def order_steps(current, wanted, unique):
    """Ordered steps [id, from, to] that end with every element on its wanted name.

    current : {id: name} for every element in the plan.
    wanted  : {id: new name} for the elements that change.
    unique  : True when a step must never make a duplicate name (views).
    A ring of names (a swap is a ring of two) uses a temporary name.
    Returns (steps, temp_ids).
    """
    names = dict(current)
    pending = dict(wanted)
    steps, temps = [], []
    if not unique:
        for eid in sorted(pending):
            steps.append([eid, names[eid], pending[eid]])
        return steps, temps
    used = set(_key(n) for n in names.values()) | set(_key(n) for n in pending.values())
    guard = 0
    while pending:
        guard += 1
        if guard > 10 * (len(wanted) + 1):
            raise ValueError("The rename order did not finish.")
        held = {}
        for eid, name in names.items():
            held.setdefault(_key(name), set()).add(eid)
        ready = [eid for eid in sorted(pending)
                 if not (held.get(_key(pending[eid]), set()) - set([eid]))]
        if ready:
            for eid in ready:
                steps.append([eid, names[eid], pending[eid]])
                names[eid] = pending.pop(eid)
            continue
        eid = sorted(pending)[0]  # every pending name is held by another pending element: a ring
        n = 0
        temp = "__tmp_%d" % eid
        while _key(temp) in used:
            n += 1
            temp = "__tmp_%d_%d" % (eid, n)
        used.add(_key(temp))
        steps.append([eid, names[eid], temp])
        names[eid] = temp
        temps.append(eid)
    return steps, temps


def compute(read, rows, title=None, skip_owned=False, pattern_errors=None):
    """A change preview from a read result and rows (id, new_name)."""
    kind = read.get("kind") or "sheets"
    unique = kind == "views"
    items = dict((int(i["id"]), i) for i in read["items"])
    warnings = []

    def warn(row, text, blocking=True):
        warnings.append({"row": str(row), "text": text, "blocking": bool(blocking)})

    for eid, text in pattern_errors or []:
        warn(eid, text)
    seen = set()
    wanted, skipped, unchanged, listed = {}, [], 0, []
    for eid, new in rows:
        eid = int(eid)
        if eid in seen:
            warn(eid, "The id %s is in the table twice." % eid)
            continue
        seen.add(eid)
        item = items.get(eid)
        if item is None:
            warn(eid, "The id %s is not in the read scope." % eid)
            continue
        if skip_owned and item.get("status") == "OwnedByOtherUser":
            skipped.append(eid)
            continue
        problem = check_name(new)
        if problem:
            warn(eid, problem)
            listed.append((eid, new))
            continue
        new = new.strip() if new != new.strip() else new
        if new == item["name"]:
            unchanged += 1
            continue
        wanted[eid] = new
        listed.append((eid, new))
        if item.get("status") == "OwnedByOtherUser":
            warn(eid, "Another user owns this element: %s. Revit refuses the change." % (item.get("owner") or "unknown"))

    # Duplicate names.
    final = {}
    for eid, item in items.items():
        final[eid] = wanted.get(eid, item["name"])
    for eid in list(final):
        if eid in skipped:
            final[eid] = items[eid]["name"]
    if unique:
        for c in read.get("context_names") or []:
            final[("ctx", c["id"])] = c["name"]
    groups = {}
    for key, name in final.items():
        groups.setdefault(_key(name), []).append(key)
    for name_key, keys in sorted(groups.items()):
        changed = [k for k in keys if k in wanted]
        if len(keys) < 2 or not changed:
            continue
        for k in changed:
            others = [o for o in keys if o != k]
            who = ", ".join("%s %s" % (kind[:-1], o[1] if isinstance(o, tuple) else o) for o in others)
            text = u"The name \"%s\" is also used by %s." % (wanted[k], who)
            if unique:
                warn(k, text)
            else:
                warn(k, text + " Revit allows two sheets with one name.", False)

    steps, temps = [], []
    if not any(w["blocking"] for w in warnings):
        current = dict((eid, items[eid]["name"]) for eid in wanted)
        # Elements outside the plan keep names, so only changing elements need ordering.
        steps, temps = order_steps(current, wanted, unique)

    changed_ids = sorted(wanted)
    kind_label = "Sheet" if kind == "sheets" else "View"
    columns = ["Element ID", "Number" if kind == "sheets" else "View type", "Name"]
    before, after = [], []
    for eid in changed_ids:
        item = items[eid]
        extra = item.get("number") if kind == "sheets" else item.get("view_type")
        before.append([str(eid), extra, item["name"]])
        after.append([str(eid), extra, wanted[eid]])
    notes = ["%d of %d %s change." % (len(changed_ids), len(items), kind),
             "%d row(s) already have the new name. They stay as they are." % unchanged]
    if skipped:
        notes.append("%d element(s) owned by another user are left out." % len(skipped))
    if temps:
        notes.append("%d element(s) use a temporary name inside the transaction, so a swap makes no "
                     "duplicate. Every name is final after the last step." % len(temps))
    if kind == "sheets":
        notes.append("Sheet numbers do not change. Use the sheet-renumber recipe for numbers.")
    if not changed_ids and not warnings:
        warn("-", "No name changes. Nothing to apply.", True)
    blocked = any(w["blocking"] for w in warnings)
    return {"kind": "change-preview",
            "title": title or ("Rename %s" % kind),
            "names_kind": kind,
            "keyColumn": "Element ID",
            "columns": columns,
            "changedColumns": ["Name"],
            "before": before, "after": after,
            "notes": notes, "warnings": warnings, "blocked": blocked,
            "counts": {"changed": len(changed_ids), "unchanged": unchanged, "skipped": len(skipped),
                       "temporary": len(temps), "in_scope": len(items)},
            "steps": [] if blocked else steps,
            "edited_categories": ["Sheets"] if kind == "sheets" else ["Views"],
            "expected_dependent_categories": ["Sheets", "Viewports"] if kind == "views" else ["Viewports"],
            "ownership_ids": [] if blocked else changed_ids,
            "label": kind_label}


def text_table(preview, edge=10):
    lines = [preview["title"]]
    rows = list(zip(preview["before"], preview["after"]))
    shown = rows if len(rows) <= 2 * edge else rows[:edge] + [None] + rows[-edge:]
    for pair in shown:
        if pair is None:
            lines.append("  ...")
            continue
        b, a = pair
        lines.append(u"  %s | %s -> %s" % (b[0], b[2], a[2]))
    for n in preview["notes"]:
        lines.append("  " + n)
    for w in preview["warnings"]:
        lines.append(u"  %s: row %s: %s" % ("BLOCKED" if w["blocking"] else "Warning", w["row"], w["text"]))
    return u"\n".join(lines)


def actual_names(data):
    """{id: name} from an apply result (rows) or a read result (items)."""
    if isinstance(data, dict) and isinstance(data.get("response"), dict):
        data = data["response"]
    if "result" in data and "rows" not in data and "items" not in data:
        data = data["result"]
    if data is None:
        raise ValueError("The run has no result (check status and error).")
    if "rows" in data:
        esc = data.get("escaped")
        return dict((int(r[0]), ss.unescape(r[1]) if esc else r[1]) for r in data["rows"])
    read = load_read(data)
    return dict((int(i["id"]), i["name"]) for i in read["items"])


def compare(preview, names):
    """Differences between the preview's after rows and the actual names."""
    diffs = []
    for row in preview["after"]:
        eid = int(row[0])
        if eid not in names:
            diffs.append("element %s is missing from the result" % eid)
        elif names[eid] != row[2]:
            diffs.append(u"element %s is \"%s\", preview says \"%s\"" % (eid, names[eid], row[2]))
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("compute")
    c.add_argument("--read", required=True)
    c.add_argument("--table")
    c.add_argument("--pattern")
    c.add_argument("--fields")
    c.add_argument("--skip-owned", action="store_true")
    c.add_argument("--title")
    c.add_argument("--out", required=True)
    v = sub.add_parser("compare")
    v.add_argument("--preview", required=True)
    v.add_argument("--actual", required=True)
    s = sub.add_parser("side-effects")
    s.add_argument("--preview", required=True)
    s.add_argument("--dryrun", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "compute":
            read = load_read(load_json(a.read))
            if bool(a.table) == bool(a.pattern):
                raise ValueError("Give exactly one of --table or --pattern.")
            errors = []
            if a.table:
                with io.open(a.table, "r", encoding="utf-8-sig") as f:
                    rows = parse_table(f.read())
            else:
                fields = load_json(a.fields) if a.fields else {}
                rows, errors = expand_pattern(a.pattern, read["items"], fields)
            preview = compute(read, rows, a.title, a.skip_owned, errors)
            with io.open(a.out, "w", encoding="utf-8") as f:
                f.write(json.dumps(preview, indent=1, ensure_ascii=False))
            print(text_table(preview))
            return 1 if preview["blocked"] else 0
        if a.cmd == "compare":
            preview = load_json(a.preview)
            names = actual_names(load_json(a.actual))
            diffs = compare(preview, names)
            if diffs:
                print("DIFFERENT from preview (%d):" % len(diffs))
                for d in diffs:
                    print("  " + d)
                return 1
            print("MATCHES PREVIEW: %d names checked." % len(preview["after"]))
            return 0
        if a.cmd == "side-effects":
            preview = load_json(a.preview)
            summary = se.summarize(preview, load_json(a.dryrun), preview.get("edited_categories") or ["Views"])
            print(se.text_table(summary))
            return 0
    except (ValueError, KeyError, IOError) as error:
        print("Names stopped: %s" % error, file=sys.stderr)
        return 2
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
