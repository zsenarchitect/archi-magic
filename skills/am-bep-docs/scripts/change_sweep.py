"""Search files for terms and report hit counts and locations (read only, stdlib only).

Supports .docx, .xlsx, .html, .htm, .md, .txt and .csv. Use it before and after an
edit to prove what changed. A positive-control term must be found in every file.
Python 3 only.
"""

import argparse
import json
import os
import re
import sys
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RO = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
MAX_PART = 64 * 1024 * 1024
MAX_LOCATIONS = 50
TEXT_KINDS = (".html", ".htm", ".md", ".txt", ".csv")
DOCX_PARTS = re.compile(
    r"^word/(document|footnotes|endnotes|comments|header\d*|footer\d*)\.xml$")


def read_part(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_PART:
        raise ValueError("part too large: " + name)
    return ElementTree.fromstring(archive.read(name))


def para_text(p):
    """Text of one paragraph. Text-box paragraphs belong to their own entry."""
    out = []

    def walk(node):
        for child in node:
            if child.tag == W + "txbxContent":
                continue
            if child.tag == W + "t" and child.text:
                out.append(child.text)
            elif child.tag == W + "tab":
                out.append("\t")
            walk(child)

    walk(p)
    return "".join(out)


def docx_units(path):
    """Yield (location, text) for each paragraph, in document order."""
    with ZipFile(path) as archive:
        names = sorted(n for n in archive.namelist() if DOCX_PARTS.match(n))
        for name in names:
            label = name[len("word/"):-len(".xml")]
            root = read_part(archive, name)
            for number, p in enumerate(root.iter(W + "p"), 1):
                yield "%s paragraph %d" % (label, number), para_text(p)


def shared_strings(archive):
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    root = read_part(archive, "xl/sharedStrings.xml")
    return ["".join(t.text or "" for t in si.iter(S + "t")) for si in root.iter(S + "si")]


def sheet_parts(archive):
    """Return [(sheet name, part name)] in workbook order."""
    book = read_part(archive, "xl/workbook.xml")
    rels = read_part(archive, "xl/_rels/workbook.xml.rels")
    targets = {r.get("Id"): r.get("Target") for r in rels.iter(PR + "Relationship")}
    result = []
    for sheet in book.iter(S + "sheet"):
        target = targets.get(sheet.get(RO + "id"))
        if not target:
            continue
        part = target.lstrip("/") if target.startswith("/") else "xl/" + target
        result.append((sheet.get("name"), part))
    return result


def xlsx_units(path):
    """Yield (location, text) for each cell that holds text or a value."""
    with ZipFile(path) as archive:
        strings = shared_strings(archive)
        for sheet, part in sheet_parts(archive):
            root = read_part(archive, part)
            for cell in root.iter(S + "c"):
                kind = cell.get("t")
                if kind == "inlineStr":
                    text = "".join(t.text or "" for t in cell.iter(S + "t"))
                else:
                    v = cell.find(S + "v")
                    text = v.text if v is not None and v.text else ""
                    if kind == "s" and text.isdigit() and int(text) < len(strings):
                        text = strings[int(text)]
                if text:
                    yield "%s!%s" % (sheet, cell.get("r", "?")), text


def text_units(path):
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for number, line in enumerate(handle, 1):
            yield "line %d" % number, line.rstrip("\r\n")


def units(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".docx":
        return docx_units(path)
    if ext == ".xlsx":
        return xlsx_units(path)
    if ext in TEXT_KINDS:
        return text_units(path)
    raise ValueError("unsupported file type: " + (ext or "none"))


def count_hits(text, term, ignore_case):
    if not term:
        return 0
    if ignore_case:
        return text.lower().count(term.lower())
    return text.count(term)


def sweep(files, terms, control=None, ignore_case=True):
    """Return {"control": term, "files": {path: {"error": str} or {"terms": {...}}}}.

    Each term entry has "count" and "locations" (at most MAX_LOCATIONS).
    The control term is added to the term list. A file reports "control_ok".
    """
    all_terms = list(terms)
    if control is not None and control not in all_terms:
        all_terms.append(control)
    report = {"control": control, "files": {}}
    for path in files:
        try:
            result = {t: {"count": 0, "locations": []} for t in all_terms}
            for location, text in units(path):
                for term in all_terms:
                    n = count_hits(text, term, ignore_case)
                    if n:
                        entry = result[term]
                        entry["count"] += n
                        if len(entry["locations"]) < MAX_LOCATIONS:
                            entry["locations"].append(location)
            item = {"terms": result}
            if control is not None:
                item["control_ok"] = result[control]["count"] > 0
            report["files"][path] = item
        except (OSError, ValueError, BadZipFile, ElementTree.ParseError, KeyError) as exc:
            report["files"][path] = {"error": "%s: %s" % (type(exc).__name__, exc)}
    return report


def compare(before, after):
    """Rows of (file, term, found before, changed, found after).

    "changed" is the number of hits that are gone after the edit (never below 0).
    """
    rows = []
    for path, old in before["files"].items():
        new = after["files"].get(path, {})
        for term, entry in old.get("terms", {}).items():
            b = entry["count"]
            a = new.get("terms", {}).get(term, {}).get("count")
            rows.append((path, term, b, None if a is None else max(b - a, 0), a))
    return rows


def format_table(report):
    lines = ["file | term | hits | locations"]
    for path, item in report["files"].items():
        if "error" in item:
            lines.append("%s | - | ERROR | %s" % (path, item["error"]))
            continue
        for term, entry in item["terms"].items():
            tag = " (control)" if term == report["control"] else ""
            lines.append("%s | %s%s | %d | %s" % (
                path, term, tag, entry["count"], "; ".join(entry["locations"]) or "-"))
    return "\n".join(lines)


def format_compare(rows):
    lines = ["file | term | found before | changed | found after"]
    for path, term, b, changed, a in rows:
        lines.append("%s | %s | %d | %s | %s" % (
            path, term, b, "-" if changed is None else changed, "-" if a is None else a))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--term", action="append", default=[], help="term to search (repeat)")
    ap.add_argument("--control", help="positive-control term that must be found in every file")
    ap.add_argument("--case-sensitive", action="store_true")
    ap.add_argument("--save", help="write the JSON report to this file")
    ap.add_argument("--before", help="JSON report from an earlier run; print found before, changed, found after")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    args = ap.parse_args(argv)
    if not args.term and not args.control:
        ap.error("give at least one --term or a --control")
    report = sweep(args.files, args.term, args.control, not args.case_sensitive)
    if args.save:
        with open(args.save, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    if args.before:
        with open(args.before, "r", encoding="utf-8") as handle:
            rows = compare(json.load(handle), report)
        print(json.dumps(rows) if args.json else format_compare(rows))
    else:
        print(json.dumps(report, indent=2) if args.json else format_table(report))
    bad = any("error" in i for i in report["files"].values())
    missing = args.control is not None and any(
        not i.get("control_ok", False) for i in report["files"].values() if "error" not in i)
    if missing:
        print("CONTROL TERM NOT FOUND in at least one file: the search is not trusted.", file=sys.stderr)
    return 2 if bad else (1 if missing else 0)


if __name__ == "__main__":
    sys.exit(main())
