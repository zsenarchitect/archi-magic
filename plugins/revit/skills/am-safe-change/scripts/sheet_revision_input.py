# -*- coding: utf-8 -*-
"""Sheet list input and paged preview text for the sheet revision recipe.

Pure Python. It never talks to Revit.

  python sheet_revision_input.py match list.txt inventory.json [--json]
  python sheet_revision_input.py pages preview.json [--page 1] [--page-size 25]

"match" reads a pasted list (one sheet number per line, or the first column of
a spreadsheet; an optional second column is the title) and compares it with the
sheets that read_sheets.py returned. It matches on the trimmed, case-insensitive
sheet number. It reports missing numbers, repeated numbers, placeholders and
large title differences. It changes nothing.

"pages" prints a sheet revision preview as text, in pages. Every sheet appears
on exactly one page.
"""

from __future__ import print_function

import argparse
import difflib
import io
import json
import re
import sys

TEXT = (str, type(u""))
HEADER_WORDS = ("sheet number", "sheet no", "sheet no.", "number", "no.", "no", "sheet")
TITLE_LIMIT = 0.5
MAX_LIST = 2000


def normalize_number(value):
    """Trim and fold case. This is the one way to compare sheet numbers."""
    return value.strip().lower()


def normalize_title(value):
    text = re.sub(r"[^0-9a-z]+", " ", value.lower())
    return " ".join(text.split())


def title_similarity(left, right):
    a, b = normalize_title(left), normalize_title(right)
    if not a and not b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def parse_sheet_list(text):
    """Return [{"number": <trimmed>, "raw": <untrimmed cell>, "title": <text or None>}]."""
    entries = []
    for line_number, line in enumerate(text.splitlines()):
        if not line.strip():
            continue
        if "	" in line:
            cells = line.split("	")
            title = cells[1].strip() if len(cells) > 1 and cells[1].strip() else None
            pieces = [(cells[0], title)]
        else:
            parts = re.split(r"[,;]", line)
            if len(parts) > 1 and all(part.strip() and len(part.split()) == 1 for part in parts):
                pieces = [(part, None) for part in parts]
            else:
                pieces = [(line, None)]
        for raw, title in pieces:
            number = raw.strip()
            if line_number == 0 and normalize_number(number) in HEADER_WORDS:
                continue
            if number:
                entries.append({"number": number, "raw": raw, "title": title})
    if len(entries) > MAX_LIST:
        raise ValueError("The list has more than %d sheet numbers." % MAX_LIST)
    return entries


def match_sheets(entries, sheets, title_limit=TITLE_LIMIT):
    """Match listed numbers with model sheets. Both inputs are plain lists of dicts.

    sheets: [{"id", "number", "name", "placeholder"}]. The result lists every
    problem. The caller asks the user about each one before any change."""
    model, ambiguous = {}, []
    for sheet in sheets:
        key = normalize_number(sheet["number"])
        if key in model:
            ambiguous.append(sheet["number"])
        model.setdefault(key, sheet)
    seen, order = {}, []
    for entry in entries:
        key = normalize_number(entry["number"])
        if key not in seen:
            seen[key] = []
            order.append(key)
        seen[key].append(entry)
    matched, missing, placeholders, large, minor = [], [], [], [], 0
    trimmed = 0
    for key in order:
        first = seen[key][0]
        if any(item["raw"] != item["number"] for item in seen[key]):
            trimmed += 1
        sheet = model.get(key)
        if sheet is None:
            missing.append(first["number"])
            continue
        if sheet["placeholder"]:
            placeholders.append(sheet["number"])
            continue
        row = {"id": sheet["id"], "number": sheet["number"], "name": sheet["name"],
               "listed": first["number"], "title": first["title"], "title_similarity": None}
        if first["title"]:
            ratio = round(title_similarity(first["title"], sheet["name"]), 2)
            row["title_similarity"] = ratio
            if ratio < title_limit:
                large.append(row)
            elif ratio < 1.0:
                minor += 1
        matched.append(row)
    duplicates = [{"number": seen[key][0]["number"], "count": len(seen[key])}
                  for key in order if len(seen[key]) > 1]
    report = {"listed": len(order), "matched": matched, "missing": missing, "duplicates": duplicates,
              "placeholders": placeholders, "ambiguous_model_numbers": ambiguous,
              "large_title_differences": large, "minor_title_differences": minor,
              "numbers_with_spaces": trimmed}
    report["needs_decision"] = bool(missing or duplicates or placeholders or ambiguous or large)
    report["numbers"] = [row["number"] for row in matched]
    return report


def format_match_report(report):
    lines = ["%d numbers listed. %d match a sheet in the model." % (report["listed"], len(report["matched"]))]
    if report["numbers_with_spaces"]:
        lines.append("%d listed numbers had extra spaces. They were trimmed before matching."
                     % report["numbers_with_spaces"])
    if report["minor_title_differences"]:
        lines.append("%d titles differ a little (wording or case). The number decides the match."
                     % report["minor_title_differences"])
    if report["missing"]:
        lines.append("NOT IN THE MODEL (%d): %s" % (len(report["missing"]), ", ".join(report["missing"])))
    if report["duplicates"]:
        lines.append("LISTED MORE THAN ONCE (%d): %s" % (len(report["duplicates"]), ", ".join(
            "%s x%d" % (row["number"], row["count"]) for row in report["duplicates"])))
    if report["placeholders"]:
        lines.append("PLACEHOLDER SHEETS, left out (%d): %s" % (len(report["placeholders"]),
                                                               ", ".join(report["placeholders"])))
    if report["ambiguous_model_numbers"]:
        lines.append("MODEL NUMBERS THAT DIFFER ONLY BY CASE OR SPACES: " + ", ".join(report["ambiguous_model_numbers"]))
    if report["large_title_differences"]:
        lines.append("LARGE TITLE DIFFERENCES (%d). Ask the user about each one:" % len(report["large_title_differences"]))
        for row in report["large_title_differences"]:
            lines.append("  %s | list: %s | model: %s | match %.2f" % (
                row["number"], row["title"], row["name"], row["title_similarity"]))
    lines.append("Ask the user before any change." if report["needs_decision"] else "No problem found in the list.")
    return "\n".join(lines)


def unescape(text):
    """Reverse the ASCII escaping of read_sheets.py under IronPython."""
    return re.sub(r"\\(\\|u[0-9a-fA-F]{4})",
                  lambda m: "\\" if m.group(1) == "\\" else unichr_(int(m.group(1)[1:], 16)), text)


def unichr_(code):
    return chr(code) if sys.version_info[0] >= 3 else unichr(code)  # noqa: F821


def load_inventory(record):
    """Accept a bare read result, or one wrapped in a pyRevit response or result."""
    body = record.get("response", record)
    if "result" in body and isinstance(body["result"], dict):
        body = body["result"]
    sheets = body["sheets"]
    escaped = bool(body.get("escaped"))
    rows = []
    for sheet in sheets:
        number, name = sheet["number"], sheet["name"]
        if escaped:
            number, name = unescape(number), unescape(name)
        rows.append({"id": str(sheet["id"]), "number": number, "name": name,
                     "placeholder": bool(sheet["placeholder"])})
    return rows


def preview_rows(preview):
    """One row per sheet, sorted by sheet number. Returns (rows, summary)."""
    changing = set(step["sheet_id"] for step in preview["steps"])
    after = dict((row[0], row) for row in preview["after"])
    rows = []
    for row in preview["before"]:
        key = row[0]
        new = after[key]
        rows.append({"id": key, "number": row[1], "name": row[2], "change": key in changing,
                     "manual": (row[3], new[3]), "schedule": (row[4], new[4])})
    rows.sort(key=lambda item: (item["number"].lower(), item["number"]))
    summary = {"sheets": len(rows), "change": len(changing), "same": len(rows) - len(changing),
               "warnings": len(preview.get("warnings", []))}
    return rows, summary


def page_rows(rows, page, page_size):
    if page_size < 1 or page < 1:
        raise ValueError("Page and page size start at 1.")
    pages = max(1, (len(rows) + page_size - 1) // page_size)
    if page > pages:
        raise ValueError("The preview has %d pages." % pages)
    start = (page - 1) * page_size
    return rows[start:start + page_size], {"page": page, "pages": pages, "first": start + 1 if rows else 0,
                                           "last": min(start + page_size, len(rows)), "total": len(rows)}


def yes_no(value):
    return "yes" if value else "no"


def format_preview_page(preview, page=1, page_size=25):
    rows, summary = preview_rows(preview)
    chunk, info = page_rows(rows, page, page_size)
    revision = preview.get("revision", {})
    lines = ["%s revision %s (sequence %s). %d sheets: %d change, %d already match. %d warnings." % (
        preview.get("intent", {}).get("operation", "change").upper(), revision.get("description", ""),
        revision.get("sequence", "?"), summary["sheets"], summary["change"], summary["same"], summary["warnings"]),
        "Page %d of %d, sheets %d to %d of %d." % (info["page"], info["pages"], info["first"], info["last"],
                                                  info["total"])]
    for row in chunk:
        lines.append("%s | %s | %s | added by hand: %s -> %s | on schedule: %s -> %s" % (
            "CHANGE" if row["change"] else "same  ", row["number"], row["name"],
            yes_no(row["manual"][0]), yes_no(row["manual"][1]),
            yes_no(row["schedule"][0]), yes_no(row["schedule"][1])))
    if info["page"] < info["pages"]:
        lines.append("More sheets on the next page. Show every page before the user confirms.")
    return "\n".join(lines)


def read_json(path):
    with io.open(path, "r", encoding="utf-8-sig") as stream:
        return json.load(stream)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command")
    match = sub.add_parser("match")
    match.add_argument("list_file")
    match.add_argument("inventory")
    match.add_argument("--json", action="store_true")
    pages = sub.add_parser("pages")
    pages.add_argument("preview")
    pages.add_argument("--page", type=int, default=1)
    pages.add_argument("--page-size", type=int, default=25)
    args = parser.parse_args(argv)
    try:
        if args.command == "match":
            with io.open(args.list_file, "r", encoding="utf-8-sig") as stream:
                entries = parse_sheet_list(stream.read())
            report = match_sheets(entries, load_inventory(read_json(args.inventory)))
            print(json.dumps(report, indent=1, sort_keys=True) if args.json else format_match_report(report))
        elif args.command == "pages":
            print(format_preview_page(read_json(args.preview), args.page, args.page_size))
        else:
            parser.print_usage(sys.stderr)
            return 2
    except (ValueError, KeyError, TypeError, IOError) as error:
        print("Sheet list check failed: " + str(error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
