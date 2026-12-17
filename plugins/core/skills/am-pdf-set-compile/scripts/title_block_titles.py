"""Read the sheet title text from the title block of each page of a built PDF. Read only.

Usage:
  python title_block_titles.py <built.pdf> --csv <out.csv>

The script finds each page's sheet number from the stored page list (or the bookmarks), reads the
lower-right part of the page with pdfplumber, and takes the biggest text line that is not the
sheet number as the title. The CSV has these columns:
  sheet, bookmark, title_block_text, confidence, current_bookmark, page
"bookmark" is the proposed bookmark: "<SHEET> <TITLE>" on the naming rule of the skill (upper
case, single spaces). "confidence" is "high" or "low". A read is low when the sheet number is
not found on the page, or when the title line is not clearly bigger than the other text.
Review the CSV. Then run `compile_set.py --edit <pdf> --set-bookmarks <csv>`: it uses only the rows
marked "high", and it shows the changes before it writes.

Exit codes: 0 ok, 2 bad arguments or bad file, 3 pypdf or pdfplumber missing.
"""
import argparse
import csv
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also under python -I

RATIO = 1.25   # the title line must be this much bigger than the next biggest other line


def group_lines(words):
    """Pure logic. words: [{"text", "size", "x0", "top"}]. Returns lines top to bottom:
    [{"text", "size", "top", "words"}]. Words on one line start within half a font size of each other."""
    lines = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        for ln in lines:
            if abs(ln["top"] - w["top"]) <= 0.5 * max(ln["size"], w["size"]):
                ln["words"].append(w)
                ln["size"] = max(ln["size"], w["size"])
                break
        else:
            lines.append({"top": w["top"], "size": w["size"], "words": [w]})
    for ln in lines:
        ln["words"].sort(key=lambda w: w["x0"])
        ln["text"] = " ".join(w["text"] for w in ln["words"])
    lines.sort(key=lambda ln: ln["top"])
    return lines


def pick_title(words, sheet):
    """Pure logic. Returns (text, confidence, why). The title is the biggest line that does not
    hold the sheet number. Lines of nearly the same size that touch it join it (a title on two lines)."""
    key = re.sub(r"[\s\-\.]", "", sheet or "").upper()
    found = any(re.sub(r"[\s\-\.]", "", w["text"]).upper() == key for w in words)
    lines = [ln for ln in group_lines(words)
             if not any(re.sub(r"[\s\-\.]", "", w["text"]).upper() == key for w in ln["words"])]
    if not lines:
        return "", "low", "no text found"
    top = max(ln["size"] for ln in lines)
    chosen = [ln for ln in lines if ln["size"] >= 0.9 * top]
    # keep only the group of lines that touch each other, starting at the first biggest line
    group = [chosen[0]]
    for ln in chosen[1:]:
        if ln["top"] - group[-1]["top"] <= 2.5 * top:
            group.append(ln)
    others = [ln["size"] for ln in lines if ln not in group]
    text = " ".join(ln["text"] for ln in group).strip()
    if not found:
        return text, "low", "sheet number not found on the page"
    if others and top < RATIO * max(others):
        return text, "low", "the title line is not clearly bigger than other text"
    if len(chosen) != len(group):
        return text, "low", "more than one big text block"
    return text, "high", ""


def title_words(path, index):
    """Words of the lower-right part of one page, with font size. Returns a list or None."""
    try:
        import logging
        logging.disable(logging.CRITICAL)
        import pdfplumber
        from compile_set import long_path
        with pdfplumber.open(long_path(path), pages=[index + 1]) as pdf:
            pg = pdf.pages[0]
            x0, top, x1, bottom = pg.bbox
            box = (x0 + (x1 - x0) * 0.6, top + (bottom - top) * 0.5, x1, bottom)
            words = pg.within_bbox(box).extract_words(extra_attrs=["size"])
    except Exception:
        return None
    return [{"text": w["text"].strip(), "size": float(w["size"]), "x0": float(w["x0"]), "top": float(w["top"])}
            for w in words if w["text"].strip()]


def read_title(path, index, sheet):
    """Returns (title text, confidence, why) for page `index` (0 = first page)."""
    words = title_words(path, index)
    if words is None:
        return "", "low", "page not read"
    return pick_title(words, sheet)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--csv", required=True, help="output table (never replaces an existing file without --overwrite)")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    from winpath import fix_args
    fix_args(a, ("pdf", "csv"))
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        from pypdf import PdfReader
        import pdfplumber  # noqa: F401
    except ImportError as e:
        print("%s is missing. Install it with: python -m pip install --user %s" % (e.name, e.name))
        return 3
    import compile_set as cs
    cs.raise_pypdf_limits()
    if os.path.exists(a.csv) and not a.overwrite:
        print("STOP: %s exists. Use a new name, or --overwrite." % a.csv)
        return 4
    try:
        r = PdfReader(cs.long_path(a.pdf))
    except Exception as e:
        print("PDF NOT READ  %s" % e)
        return 2
    n = len(r.pages)
    outline = cs.outline_flat(r)
    manifest = cs.read_manifest(cs.long_path(a.pdf))
    use_manifest = cs.manifest_matches(manifest, n, outline)
    pages_of, names, sheets_on = cs.locate_pages(n, outline, manifest, use_manifest)
    first = {}
    for title, pg in outline:
        first.setdefault(pg, title)
    rows, lows = [], 0
    for pg in sorted(sheets_on):
        if len(sheets_on[pg]) != 1:
            print("PAGE WITH TWO BOOKMARKS  p%d: skipped" % (pg + 1))
            continue
        sh = names[sheets_on[pg][0]]
        text, conf, why = read_title(a.pdf, pg, sh)
        bm = (sh + " " + cs.normalize_title(text)) if text else ""
        if conf != "high":
            lows += 1
            print("LOW CONFIDENCE  p%d %s: %r (%s)" % (pg + 1, sh, text, why))
        rows.append([sh, bm, text, conf, first.get(pg, ""), pg + 1])
    with open(a.csv, "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["sheet", "bookmark", "title_block_text", "confidence", "current_bookmark", "page"])
        wr.writerows(rows)
    print("ROWS      %d, high %d, low %d" % (len(rows), len(rows) - lows, lows))
    print("OUTPUT    " + a.csv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
