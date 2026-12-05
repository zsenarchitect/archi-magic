"""Replace the data rows of one Word table and copy the format of a template row.

Reads a .docx, clones a template row for each new row, writes the text into the
first run of each cell (so font and size match), and saves to a new file. It never
edits the input file. It refuses merged cells and text-box anchors, and it checks the
row count before and after. Needs python-docx (see requirements-dev.txt). Python 3 only.

Rows come from a JSON file (a list of lists of text) or a CSV file.

Exit codes: 0 done, 1 refused by a check, 2 bad input, 3 python-docx missing.
"""

import argparse
import copy
import csv
import json
import os
import sys

try:
    from docx import Document
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
except ImportError:  # pragma: no cover - the CLI reports it
    Document = None

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
STRIP_FROM_RPR = ("w:rStyle", "w:color", "w:u")


class RowError(ValueError):
    """A check refused the edit."""


def clean_rpr(run):
    """Remove character style, color and underline from a run; keep font and size."""
    rpr = run.find(qn("w:rPr"))
    if rpr is not None:
        for tag in STRIP_FROM_RPR:
            for found in rpr.findall(qn(tag)):
                rpr.remove(found)
    return rpr


def first_run(paragraph):
    return paragraph.find(qn("w:r"))


def check_cell(tc):
    tc_pr = tc.find(qn("w:tcPr"))
    if tc_pr is not None and (tc_pr.find(qn("w:gridSpan")) is not None
                              or tc_pr.find(qn("w:vMerge")) is not None
                              or tc_pr.find(qn("w:hMerge")) is not None):
        raise RowError("the template row has merged cells; not supported")
    for p in tc.iter(qn("w:p")):
        if p.find(".//" + qn("w:txbxContent")) is not None:
            raise RowError("a cell paragraph holds a text box; rewriting it would delete the box")


def neighbor_rpr(tcs, index):
    """Run format of the nearest cell in the row that has a run."""
    order = sorted(range(len(tcs)), key=lambda i: abs(i - index))
    for i in order:
        run = first_run(tcs[i].find(qn("w:p")))
        if run is not None:
            rpr = run.find(qn("w:rPr"))
            return copy.deepcopy(rpr) if rpr is not None else None
    return None


def set_cell_text(tc, text, fallback_rpr):
    paragraphs = tc.findall(qn("w:p"))
    paragraph = paragraphs[0]
    for extra in paragraphs[1:]:
        tc.remove(extra)
    run = first_run(paragraph)
    rpr = None
    if run is not None:
        rpr = copy.deepcopy(clean_rpr(run)) if run.find(qn("w:rPr")) is not None else None
    elif fallback_rpr is not None:
        rpr = copy.deepcopy(fallback_rpr)
        for tag in STRIP_FROM_RPR:
            for found in rpr.findall(qn(tag)):
                rpr.remove(found)
    for child in list(paragraph):
        if child.tag != qn("w:pPr"):
            paragraph.remove(child)
    new_run = OxmlElement("w:r")
    if rpr is not None:
        new_run.append(rpr)
    for number, line in enumerate(str(text).split("\n")):
        if number:
            new_run.append(OxmlElement("w:br"))
        t = OxmlElement("w:t")
        t.set(XML_SPACE, "preserve")
        t.text = line
        new_run.append(t)
    paragraph.append(new_run)


def replace_rows(source, dest, table_index, rows, header_rows=1, template_row=None):
    """Write dest with the data rows of table number table_index (1-based) replaced.

    Return {"rows_before", "rows_after"}. Raise RowError when a check fails.
    """
    if Document is None:
        raise ImportError("python-docx is not installed")
    if os.path.abspath(source) == os.path.abspath(dest):
        raise RowError("output must be a different file than the input")
    doc = Document(source)
    if not 1 <= table_index <= len(doc.tables):
        raise RowError("table %d not found; the document has %d tables" % (table_index, len(doc.tables)))
    tbl = doc.tables[table_index - 1]._tbl
    trs = tbl.tr_lst
    before = len(trs)
    template_index = header_rows if template_row is None else template_row
    if not 0 <= template_index < before:
        raise RowError("template row %d not found; the table has %d rows" % (template_index, before))
    template = trs[template_index]
    tcs = template.tc_lst
    for tc in tcs:
        check_cell(tc)
    for row in rows:
        if len(row) != len(tcs):
            raise RowError("a new row has %d values; the table has %d cells per row" % (len(row), len(tcs)))
    fallbacks = [neighbor_rpr(tcs, i) for i in range(len(tcs))]
    for tr in trs[header_rows:]:
        if any(p.find(".//" + qn("w:txbxContent")) is not None for p in tr.iter(qn("w:p"))) and tr is not template:
            raise RowError("a row to remove holds a text box; not supported")
    clones = []
    for row in rows:
        clone = copy.deepcopy(template)
        for tc, text, fallback in zip(clone.tc_lst, row, fallbacks):
            set_cell_text(tc, text, fallback)
        clones.append(clone)
    anchor = trs[header_rows - 1] if header_rows else None
    for tr in trs[header_rows:]:
        tbl.remove(tr)
    for clone in clones:
        if anchor is not None:
            anchor.addnext(clone)
            anchor = clone
        else:
            tbl.append(clone)
    after = len(tbl.tr_lst)
    if after != header_rows + len(rows):
        raise RowError("row count check failed: %d rows, expected %d" % (after, header_rows + len(rows)))
    doc.save(dest)
    return {"rows_before": before, "rows_after": after}


def read_rows(path):
    if path.lower().endswith(".csv"):
        with open(path, "r", encoding="utf-8", newline="") as handle:
            return [list(row) for row in csv.reader(handle)]
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, list) or not all(isinstance(r, list) for r in data):
        raise ValueError("JSON rows must be a list of lists")
    return [[str(v) for v in row] for row in data]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("source", help="input .docx (not changed)")
    parser.add_argument("dest", help="output .docx (new file)")
    parser.add_argument("--table", type=int, default=1, help="table number, 1-based (default 1)")
    parser.add_argument("--rows", required=True, help="JSON (list of lists) or CSV file with the new data rows")
    parser.add_argument("--header-rows", type=int, default=1, help="rows to keep at the top (default 1)")
    parser.add_argument("--template-row", type=int, help="0-based row to copy the format from (default: first data row)")
    args = parser.parse_args(argv)
    if Document is None:
        print("python-docx is not installed. Install requirements-dev.txt.")
        return 3
    try:
        result = replace_rows(args.source, args.dest, args.table, read_rows(args.rows),
                              args.header_rows, args.template_row)
    except RowError as error:
        print("REFUSED: %s" % error)
        return 1
    except (OSError, ValueError, KeyError) as error:
        print("ERROR: %s" % error)
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
