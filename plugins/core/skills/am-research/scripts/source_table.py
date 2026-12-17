#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Check, render and compare a research source table (CSV or JSON).

Python 3, standard library only. Runs on the user's computer, never in Revit.

Commands:
  validate <table>                  check columns, dates, values and links
  dedupe   <table> -o <out>         drop repeated links (CSV or JSON by the -o extension)
  render   <table> -o <out.md>      write a Markdown file: Official, then Community
  diff     <old> <new> [--date D]   print a daily note: Added, Removed, Re-checked

Exit codes: 0 = clean, 1 = the table has problems, 2 = bad input (file or columns).
"""
import argparse
import csv
import json
import os
import re
import sys
from datetime import date, datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

COLUMNS = ["title", "link", "published", "source_type", "access", "last_checked", "summary"]
SOURCE_TYPES = ("official", "community")
ACCESS_VALUES = ("free", "paid", "unknown", "not opened")
ALIASES = {
    "published_date": "published",
    "date": "published",
    "url": "link",
    "type": "source_type",
    "checked": "last_checked",
}


class InputError(Exception):
    """The file or its columns cannot be read (exit code 2)."""


def _canon(name):
    key = re.sub(r"[\s\-]+", "_", str(name).strip().lower())
    return ALIASES.get(key, key)


def _clean_row(raw):
    row = {}
    for k, v in raw.items():
        if k is None:
            continue
        row[_canon(k)] = "" if v is None else str(v).strip()
    return row


def load_table(path):
    """Return a list of row dicts with canonical keys. Raise InputError on bad input."""
    if not os.path.isfile(path):
        raise InputError("file not found: %s" % path)
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError("cannot read %s: %s" % (path, exc))
    if path.lower().endswith(".json"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise InputError("%s is not valid JSON: %s" % (path, exc))
        if isinstance(data, dict):
            data = data.get("sources", data.get("rows"))
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise InputError("%s: JSON must be a list of objects (or {\"sources\": [...]})" % path)
        rows = [_clean_row(r) for r in data]
        header = set()
        for r in rows:
            header.update(r.keys())
    else:
        reader = csv.DictReader(text.splitlines())
        if reader.fieldnames is None:
            raise InputError("%s is empty" % path)
        header = set(_canon(f) for f in reader.fieldnames if f is not None)
        rows = [_clean_row(r) for r in reader]
    missing = [c for c in COLUMNS if c not in header]
    if missing and (rows or not path.lower().endswith(".json")):
        raise InputError("%s: missing columns: %s" % (path, ", ".join(missing)))
    for r in rows:
        for c in COLUMNS:
            r.setdefault(c, "")
    return rows


def normalize_url(url):
    """Key for one web page: lowercase host, no fragment, no trailing slash, no utm_* values.

    The scheme is ignored, so http and https of one page give the same key.
    """
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.port and parts.port not in (80, 443):
        host = "%s:%d" % (host, parts.port)
    path = parts.path.rstrip("/")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    return host + path + ("?" + urlencode(query) if query else "")


def _valid_date(text, allow_unknown):
    if allow_unknown and text.lower() == "unknown":
        return True
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return False
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _valid_link(text):
    try:
        parts = urlsplit(text)
        return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


def find_problems(rows, check_duplicates=True):
    """Return a list of (row_number, message). Row 1 is the first data row."""
    problems = []
    seen = {}
    for i, r in enumerate(rows, 1):
        if not r["title"]:
            problems.append((i, "title is empty"))
        if not _valid_link(r["link"]):
            problems.append((i, "link must start with http:// or https:// (got %r)" % r["link"]))
        elif check_duplicates:
            key = normalize_url(r["link"])
            if key in seen:
                problems.append((i, "duplicate of row %d (same link after cleaning)" % seen[key]))
            else:
                seen[key] = i
        if not _valid_date(r["published"], True):
            problems.append((i, "published must be YYYY-MM-DD or unknown (got %r)" % r["published"]))
        if not _valid_date(r["last_checked"], False):
            problems.append((i, "last_checked must be YYYY-MM-DD (got %r)" % r["last_checked"]))
        if r["source_type"] not in SOURCE_TYPES:
            problems.append((i, "source_type must be official or community (got %r)" % r["source_type"]))
        if r["access"] not in ACCESS_VALUES:
            problems.append((i, "access must be free, paid, unknown or not opened (got %r)" % r["access"]))
        if not r["summary"]:
            problems.append((i, "summary is empty"))
    return problems


def dedupe(rows):
    """Keep the first row of each normalized link. Rows without a usable link are kept."""
    seen = set()
    out = []
    for r in rows:
        if not _valid_link(r["link"]):
            out.append(r)
            continue
        key = normalize_url(r["link"])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out


def _cell(text):
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def render_markdown(rows, title="Source table"):
    rows = dedupe(rows)
    lines = ["# %s" % title, ""]
    for heading, kind in (("Official sources", "official"), ("Community sources", "community")):
        lines.append("## %s" % heading)
        lines.append("")
        subset = sorted((r for r in rows if r["source_type"] == kind),
                        key=lambda r: (r["title"].casefold(), r["link"]))
        if not subset:
            lines.append("None yet.")
            lines.append("")
            continue
        lines.append("| Title | Published | Access | Last checked | Summary |")
        lines.append("|---|---|---|---|---|")
        for r in subset:
            lines.append("| [%s](%s) | %s | %s | %s | %s |" % (
                _cell(r["title"]).replace("]", "\\]"), r["link"].replace(")", "%29"),
                r["published"], r["access"], r["last_checked"], _cell(r["summary"])))
        lines.append("")
    return "\n".join(lines)


def _index(rows):
    """Map normalized link -> first row. Rows without a usable link are skipped."""
    idx = {}
    for r in rows:
        if _valid_link(r["link"]):
            idx.setdefault(normalize_url(r["link"]), r)
    return idx


def daily_note(old_rows, new_rows, when):
    old, new = _index(old_rows), _index(new_rows)
    added = sorted((new[k] for k in new if k not in old), key=lambda r: r["title"].casefold())
    removed = sorted((old[k] for k in old if k not in new), key=lambda r: r["title"].casefold())
    rechecked = sorted((new[k] for k in new
                        if k in old and new[k]["last_checked"] != old[k]["last_checked"]),
                       key=lambda r: r["title"].casefold())
    lines = ["# Daily note %s" % when, ""]
    for heading, items in (("Added", added), ("Removed", removed), ("Re-checked", rechecked)):
        lines.append("## %s (%d)" % (heading, len(items)))
        lines.append("")
        if not items:
            lines.append("- None")
        for r in items:
            tail = ""
            if heading == "Re-checked":
                tail = " - last checked %s" % r["last_checked"]
            elif heading == "Added":
                tail = " (%s, %s)" % (r["source_type"], r["access"])
            lines.append("- %s <%s>%s" % (r["title"], r["link"], tail))
        lines.append("")
    return "\n".join(lines)


def _write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def _write_table(path, rows):
    if path.lower().endswith(".json"):
        _write_text(path, json.dumps(rows, indent=2, ensure_ascii=False))
        return
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _print_problems(path, problems):
    for num, msg in problems:
        print("%s: row %d: %s" % (path, num, msg))
    print("%d problem(s) in %s" % (len(problems), path))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check, render and compare a research source table.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("validate", help="check a CSV or JSON source table")
    p.add_argument("table")
    p = sub.add_parser("dedupe", help="drop rows with a repeated link")
    p.add_argument("table")
    p.add_argument("-o", "--out", required=True)
    p = sub.add_parser("render", help="write a Markdown file with Official and Community sections")
    p.add_argument("table")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--title", default="Source table")
    p = sub.add_parser("diff", help="print a daily note: Added, Removed, Re-checked")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("--date", default=None, help="date in the note title (default: today)")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "validate":
            problems = find_problems(load_table(args.table))
            if problems:
                _print_problems(args.table, problems)
                return 1
            print("OK: %s" % args.table)
            return 0
        if args.cmd == "dedupe":
            rows = load_table(args.table)
            kept = dedupe(rows)
            _write_table(args.out, kept)
            print("Kept %d of %d rows: %s" % (len(kept), len(rows), args.out))
            return 0
        if args.cmd == "render":
            rows = load_table(args.table)
            problems = find_problems(rows, check_duplicates=False)
            if problems:
                _print_problems(args.table, problems)
                return 1
            _write_text(args.out, render_markdown(rows, args.title))
            print("Wrote %s" % args.out)
            return 0
        if args.cmd == "diff":
            when = args.date or date.today().isoformat()
            if not _valid_date(when, False):
                raise InputError("--date must be YYYY-MM-DD")
            print(daily_note(load_table(args.old), load_table(args.new), when))
            return 0
    except InputError as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
