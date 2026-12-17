"""Check a PDF table of contents against the headings of the Word file it came from.

For each heading of the .docx (paragraph style "Heading 1" to "Heading 9"), the check
reads the page number that the PDF table of contents gives, finds the page where the
heading really is, and reports every difference. It reads files and changes nothing.
Needs pypdf. Python 3 only.

Exit codes: 0 all headings match, 1 a difference was found, 2 bad input, 3 pypdf missing.
"""

import argparse
import json
import os
import re
import sys
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LEADER = r"(?:\s*[.…·_]{2,}\s*|\s+)"
NUMBERING = r"(?:\S{1,12}\s+)?"


def norm(text):
    return re.sub(r"\s+", " ", text.replace(" ", " ")).strip().lower()


def docx_headings(path, max_level=9):
    """Return [(level, text)] for the heading paragraphs, in document order."""
    with ZipFile(path) as archive:
        names = {}
        if "word/styles.xml" in archive.namelist():
            for style in ElementTree.fromstring(archive.read("word/styles.xml")).iter(W + "style"):
                name = style.find(W + "name")
                if name is not None:
                    names[style.get(W + "styleId")] = name.get(W + "val", "")
        root = ElementTree.fromstring(archive.read("word/document.xml"))
    result = []
    for p in root.iter(W + "p"):
        style = p.find(W + "pPr/" + W + "pStyle")
        if style is None:
            continue
        label = names.get(style.get(W + "val"), style.get(W + "val", ""))
        match = re.match(r"(?i)^heading\s*(\d)$", label.strip())
        if not match or int(match.group(1)) > max_level:
            continue
        text = "".join(t.text or "" for t in p.iter(W + "t")).strip()
        if text:
            result.append((int(match.group(1)), text))
    return result


def pdf_lines(path):
    """Return (page count, [[line, ...] for each page]) using pypdf."""
    from pypdf import PdfReader
    reader = PdfReader(path)
    pages = []
    for page in reader.pages:
        text = page.extract_text() or ""
        pages.append([norm(line) for line in text.splitlines() if line.strip()])
    return len(pages), pages


def check(docx_path, pdf_path, page_offset=0, max_level=9, expect_pages=None):
    """Return a report dict: {"pages", "rows": [...], "ok", "problems"}."""
    headings = docx_headings(docx_path, max_level)
    count, pages = pdf_lines(pdf_path)
    rows = []
    toc_pages = set()
    for level, text in headings:
        h = re.escape(norm(text))
        toc_rx = re.compile("^" + NUMBERING + h + LEADER + r"(\d{1,4})$")
        body_rx = re.compile("^" + NUMBERING + h + "$")
        printed, toc_page = None, None
        for index, lines in enumerate(pages, 1):
            for line in lines:
                match = toc_rx.match(line)
                if match:
                    printed, toc_page = int(match.group(1)), index
                    break
            if printed is not None:
                break
        if toc_page:
            toc_pages.add(toc_page)
        rows.append({"level": level, "heading": text, "toc_page": printed, "_toc_index": toc_page,
                     "_body_rx": body_rx})
    for row in rows:
        actual = None
        for index, lines in enumerate(pages, 1):
            if index in toc_pages:
                continue
            if any(row["_body_rx"].match(line) for line in lines):
                actual = index - page_offset
                break
        row["actual_page"] = actual
        if row["toc_page"] is None:
            row["status"] = "no table of contents entry"
        elif actual is None:
            row["status"] = "heading not found in the body"
        elif actual != row["toc_page"]:
            row["status"] = "wrong page"
        else:
            row["status"] = "ok"
        del row["_toc_index"], row["_body_rx"]
    problems = ["%s: %s" % (r["heading"], r["status"]) for r in rows if r["status"] != "ok"]
    if not headings:
        problems.append("no heading paragraphs found in the .docx")
    if expect_pages is not None and expect_pages != count:
        problems.append("PDF has %d pages, expected %d" % (count, expect_pages))
    return {"pages": count, "rows": rows, "ok": not problems, "problems": problems}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("docx", help="the Word file")
    parser.add_argument("pdf", help="the PDF exported from it")
    parser.add_argument("--page-offset", type=int, default=0,
                        help="PDF pages before the page that is printed as page 1 (default 0)")
    parser.add_argument("--max-level", type=int, default=9, help="deepest heading level to check (default 9)")
    parser.add_argument("--expect-pages", type=int, help="fail when the PDF has another page count")
    args = parser.parse_args(argv)
    try:
        import pypdf  # noqa: F401
    except ImportError:
        print("pypdf is not installed. Install requirements-dev.txt.")
        return 3
    for path in (args.docx, args.pdf):
        if not os.path.isfile(path):
            print("ERROR: file not found: %s" % path)
            return 2
    try:
        report = check(args.docx, args.pdf, args.page_offset, args.max_level, args.expect_pages)
    except (BadZipFile, KeyError, ElementTree.ParseError, ValueError, OSError) as error:
        print("ERROR: %s" % error)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
