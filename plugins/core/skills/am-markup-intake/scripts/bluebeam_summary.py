# -*- coding: utf-8 -*-
"""Read a Bluebeam Revu "Markup Summary" export and write the markup items.

    python bluebeam_summary.py <summary.csv|summary.xml|dump.txt> [--json out.json]
                               [--format auto|csv|xml|dump]

Inputs:
  csv   Markups list -> Summary -> CSV, made by hand in Revu. UTF-8 (with or
        without BOM) or UTF-16. Any delimiter (comma, semicolon, tab).
  xml   The same summary as XML.
  dump  The text that scripts/bluebeam-summary.ps1 saves from ScriptEngine.exe
        (one dictionary for each markup or for each page, as in the Bluebeam
        Script Reference, section "Markups").

The output has the same shape as pdf_annots.py (kind "pdf-annotations"), so
consolidate.py reads it with no change:
  {"kind": "pdf-annotations", "source": "bluebeam-summary", "file": <name>,
   "pageCount": N, "pages": [{"page", "pageLabel", "sheetCandidates"}],
   "annotations": [{"id", "page", "pageLabel", "subtype", "markupType",
                    "intent", "author", "subject", "date", "text",
                    "textSource", "color", "status", "layer", "rect",
                    "rectPt", "inReplyTo", "extras"}]}

- Text is verbatim. The script never changes or cleans a comment.
- A summary has no position. rect and rectPt are null.
- A column that the script does not know goes to "extras" (name -> text).
- A reply keeps its own item with inReplyTo = the id of the parent.
  In CSV a reply needs an id column and a parent column. In XML a markup
  element nested in another markup element is a reply to it.
- Header names are matched without case, spaces, "_" and "-".

Exit codes: 0 ok, 1 bad input (file missing, empty, no markup rows).
Pure CPython 3.6+, stdlib only, ASCII source.
"""
import argparse
import ast
import csv
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime

SHEET_RE = re.compile(r"^[A-Z]{1,3}-?\d{2,4}(?:\.\d{1,2})?[A-Z]?$")

# canonical field -> accepted header names (already normalised: lower case, letters and digits only)
ALIASES = {
    "id": ("id", "markupid", "uniqueid", "uid", "nm", "guid"),
    "parent": ("parent", "parentid", "replyto", "replytoid", "inreplyto", "inreplytoid",
               "irt", "parentmarkup", "parentmarkupid"),
    "subject": ("subject", "markupsubject"),
    "text": ("comments", "comment", "text", "contents", "note", "notes", "markuptext"),
    "author": ("author", "createdby", "user", "username", "reviewer"),
    "date": ("date", "datecreated", "created", "creationdate", "modifieddate",
             "datemodified", "lastmodified"),
    "status": ("status", "state", "reviewstatus"),
    "pageLabel": ("pagelabel", "label", "sheet", "sheetnumber", "sheetno"),
    "pageIndex": ("pageindex", "pageidx"),
    "page": ("page", "pagenumber", "pageno", "pagenum"),
    "layer": ("layer", "layername"),
    "color": ("color", "colour", "linecolor"),
    "type": ("type", "markuptype", "kind"),
}
_ALIAS_LOOKUP = {}
for _canon, _names in ALIASES.items():
    for _n in _names:
        _ALIAS_LOOKUP[_n] = _canon
# the Script Reference calls the creation date "datecreated"; "page" there is an index
DUMP_PAGE_IS_INDEX = True


def norm_key(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


# ------------------------------------------------------------------ reading text
def decode_bytes(raw):
    """UTF-8 (BOM or not) or UTF-16 (BOM or not) -> str. Falls back to cp1252."""
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16")  # the codec reads the BOM and drops it
    if len(raw) >= 4 and raw[1:2] == b"\x00" and raw[3:4] == b"\x00":
        return raw.decode("utf-16-le")
    if len(raw) >= 4 and raw[0:1] == b"\x00" and raw[2:3] == b"\x00":
        return raw.decode("utf-16-be")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def sniff_format(text, name=""):
    ext = os.path.splitext(name)[1].lower()
    head = text.lstrip()[:200]
    if ext == ".xml" or head.startswith("<"):
        return "xml"
    if ext == ".csv":
        return "csv"
    if head.startswith("{") or head.startswith("["):
        return "dump"
    first = head.split("\n", 1)[0]
    if "," in first or ";" in first or "\t" in first:
        return "csv"
    return "dump"


# ------------------------------------------------------------------ item building
_DATE_FORMATS = (
    "%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %I:%M %p", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
    "%m/%d/%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M:%S", "%d.%m.%Y",
)


def iso_date(raw):
    """Known date text -> ISO 8601. Anything else stays as it is. '' stays ''."""
    s = (raw or "").strip()
    if not s:
        return ""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%dT%H:%M:%S")
        except ValueError:
            continue
    return s


def _int_or_none(v):
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def build_item(fields, extras, index, page_is_index=False):
    """fields: canonical name -> text. extras: header -> text."""
    subject = fields.get("subject", "")
    mtype = fields.get("type", "") or subject
    page_idx = _int_or_none(fields.get("pageIndex"))
    page_num = _int_or_none(fields.get("page"))
    if page_num is not None and page_is_index:
        page_num += 1
    if page_idx is not None:
        page_num = page_idx + 1
    label = fields.get("pageLabel", "")
    if page_num is not None:
        page = page_num
    else:
        page = label  # no number in the file: the label stands for the page
    return {
        "id": fields.get("id") or "bb-%d" % index,
        "page": page,
        "pageLabel": label,
        "subtype": "",
        "markupType": mtype.lower(),
        "intent": "",
        "author": fields.get("author", ""),
        "subject": subject,
        "date": iso_date(fields.get("date", "")),
        "text": fields.get("text", ""),
        "textSource": "bluebeam-summary",
        "color": fields.get("color", ""),
        "status": fields.get("status", ""),
        "layer": fields.get("layer", ""),
        "rect": None,
        "rectPt": None,
        "inReplyTo": fields.get("parent", ""),
        "extras": extras,
    }


def split_row(row, page_is_index=False, index=1):
    """One mapping header -> value into (canonical fields, extras)."""
    fields, extras = {}, {}
    for k, v in row.items():
        if k is None:  # csv module: cells beyond the header
            continue
        v = "" if v is None else str(v)
        canon = _ALIAS_LOOKUP.get(norm_key(k))
        if canon and canon not in fields:
            fields[canon] = v
        elif v != "":
            extras[str(k).strip()] = v
    return build_item(fields, extras, index, page_is_index)


# ------------------------------------------------------------------ csv
def parse_csv(text):
    first = text.split("\n", 1)[0]
    counts = dict((d, first.count(d)) for d in (",", ";", "\t"))
    delim = max(counts, key=lambda d: counts[d])
    if counts[delim] == 0:
        delim = ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delim)
    rows = [r for r in reader]
    # drop a leading title line that is not the header: the header is the first row
    # that has a known column name
    hdr_at = None
    for i, r in enumerate(rows[:10]):
        if any(norm_key(c) in _ALIAS_LOOKUP for c in r):
            hdr_at = i
            break
    if hdr_at is None:
        raise ValueError("no header row with a known column (Subject, Comments, Author ...)")
    header = [c.strip() for c in rows[hdr_at]]
    items = []
    for r in rows[hdr_at + 1:]:
        if not any(c.strip() for c in r):
            continue
        row = dict((header[i], r[i]) for i in range(min(len(header), len(r))) if header[i])
        items.append(split_row(row, index=len(items) + 1))
    return items


# ------------------------------------------------------------------ xml
def _local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _is_markup_element(el):
    """An element is a markup when it has a known field as attribute or as a child element."""
    names = [norm_key(k) for k in el.attrib]
    names += [norm_key(_local(c.tag)) for c in el if len(c) == 0]
    known = [n for n in names if _ALIAS_LOOKUP.get(n) in ("subject", "text", "author", "date", "status")]
    return len(known) >= 1


def _element_row(el):
    row = dict(el.attrib)
    for c in el:
        if len(c) == 0:
            row[_local(c.tag)] = c.text or ""
    return row


def parse_xml(text):
    # ElementTree rejects a str that carries an encoding declaration
    text = re.sub(r"^\s*<\?xml[^>]*\?>", "", text, count=1)
    root = ET.fromstring(text)
    items = []

    def walk(el, parent_id):
        for c in el:
            if _is_markup_element(c):
                row = _element_row(c)
                item = split_row(row, index=len(items) + 1)
                if parent_id and not item["inReplyTo"]:
                    item["inReplyTo"] = parent_id
                items.append(item)
                walk(c, item["id"])
            else:
                walk(c, parent_id)

    walk(root, "")
    return items


# ------------------------------------------------------------------ dump
def _load_dict_text(s):
    try:
        return json.loads(s)
    except ValueError:
        pass
    try:
        return ast.literal_eval(s)
    except (ValueError, SyntaxError):
        return None


def _flatten_dump(obj, out, key_id=""):
    """A dump value is one markup dictionary, a dictionary of markups, or a list of both."""
    if isinstance(obj, list):
        for o in obj:
            _flatten_dump(o, out)
    elif isinstance(obj, dict):
        known = [k for k in obj if _ALIAS_LOOKUP.get(norm_key(k)) in ("subject", "text", "author")]
        if known:
            d = dict(obj)
            if key_id and not any(_ALIAS_LOOKUP.get(norm_key(k)) == "id" for k in d):
                d["id"] = key_id
            out.append(d)
        else:
            for k, v in obj.items():
                if isinstance(v, (dict, list)):
                    _flatten_dump(v, out, str(k))


def parse_dump(text):
    objs = []
    whole = _load_dict_text(text.strip()) if text.strip()[:1] in "{[" else None
    if whole is not None:
        _flatten_dump(whole, objs)
    else:
        for line in text.splitlines():
            s = line.strip()
            if s[:1] in ("{", "["):
                val = _load_dict_text(s)
                if val is not None:
                    _flatten_dump(val, objs)
    return [split_row(d, page_is_index=DUMP_PAGE_IS_INDEX, index=i + 1) for i, d in enumerate(objs)]


# ------------------------------------------------------------------ document
def parse_text(text, fmt="auto", name=""):
    if fmt == "auto":
        fmt = sniff_format(text, name)
    items = {"csv": parse_csv, "xml": parse_xml, "dump": parse_dump}[fmt](text)
    return fmt, items


def build_document(items, name, fmt):
    pages, seen = [], set()
    for it in items:
        key = (it["page"], it["pageLabel"])
        if key in seen:
            continue
        seen.add(key)
        label = it["pageLabel"]
        pages.append({"page": it["page"], "pageLabel": label,
                      "sheetCandidates": [label] if SHEET_RE.match(label or "") else []})
    nums = [p["page"] for p in pages if isinstance(p["page"], int)]
    return {"kind": "pdf-annotations", "source": "bluebeam-summary", "format": fmt,
            "file": name, "pageCount": max(nums) if nums else 0, "pages": pages,
            "annotations": items}


def read_summary(path, fmt="auto"):
    with open(path, "rb") as f:
        raw = f.read()
    text = decode_bytes(raw)
    if not text.strip():
        raise ValueError("the file is empty")
    used, items = parse_text(text, fmt, os.path.basename(path))
    if not items:
        raise ValueError("no markup rows found")
    return build_document(items, os.path.basename(path), used)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read a Bluebeam Markup Summary (CSV, XML) or a ScriptEngine dump.")
    ap.add_argument("file")
    ap.add_argument("--json", help="write the result to this file (UTF-8, no BOM)")
    ap.add_argument("--format", default="auto", choices=("auto", "csv", "xml", "dump"))
    args = ap.parse_args(argv)
    if not os.path.isfile(args.file):
        sys.stderr.write("ERROR: file not found: %s\n" % args.file)
        return 1
    try:
        doc = read_summary(args.file, args.format)
    except (ValueError, ET.ParseError, csv.Error) as e:
        sys.stderr.write("ERROR: %s: %s\n" % (args.file, e))
        return 1
    out = json.dumps(doc, indent=2, ensure_ascii=False)
    if args.json:
        with io.open(args.json, "w", encoding="utf-8", newline="\n") as f:
            f.write(out + "\n")
        n = len(doc["annotations"])
        replies = sum(1 for a in doc["annotations"] if a["inReplyTo"])
        sys.stdout.write("%d markup(s), %d reply(ies), format %s -> %s\n" % (n, replies, doc["format"], args.json))
    else:
        try:
            sys.stdout.write(out + "\n")
        except UnicodeEncodeError:
            sys.stdout.write(json.dumps(doc, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
