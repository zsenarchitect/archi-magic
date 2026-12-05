"""Assert that one protected column of a workbook did not change between two copies.

Use it for the answers column of an open-items workbook. It compares every cell of
the column (by row) in the "before" copy and the "after" copy, and reports changed,
added and removed values. It reads files and changes nothing. Stdlib only. Python 3 only.

Choose the column by letter (--column E) or by the text of its header cell
(--header "Answer" with --header-row 1).

Exit codes: 0 the column is unchanged, 1 it changed, 2 bad input.
"""

import argparse
import json
import os
import re
import sys
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import change_sweep as cs  # noqa: E402

S = cs.S
REF = re.compile(r"^([A-Z]+)(\d+)$")


def cell_text(cell, strings):
    kind = cell.get("t")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(S + "t"))
    v = cell.find(S + "v")
    text = v.text if v is not None and v.text else ""
    if kind == "s" and text.isdigit() and int(text) < len(strings):
        return strings[int(text)]
    return text


def read_cells(path, sheet):
    """Return {(column letters, row number): text} for non-empty cells of one sheet."""
    with ZipFile(path) as archive:
        strings = cs.shared_strings(archive)
        parts = dict(cs.sheet_parts(archive))
        if sheet not in parts:
            raise KeyError("sheet not found: %s (sheets: %s)" % (sheet, ", ".join(parts)))
        root = cs.read_part(archive, parts[sheet])
    cells = {}
    for cell in root.iter(S + "c"):
        match = REF.match(cell.get("r", ""))
        if not match:
            continue
        text = cell_text(cell, strings)
        if text != "":
            cells[(match.group(1), int(match.group(2)))] = text
    return cells


def find_column(cells, header, header_row):
    for (column, row), text in sorted(cells.items(), key=lambda item: (item[0][1], len(item[0][0]), item[0][0])):
        if row == header_row and text.strip().lower() == header.strip().lower():
            return column
    raise KeyError("header %r not found in row %d" % (header, header_row))


def column_values(cells, column, skip_rows):
    return {row: text for (col, row), text in cells.items() if col == column and row not in skip_rows}


def compare(before, after, sheet, column=None, header=None, header_row=1, include_header=False):
    """Return {"ok", "column", "changes": [...]}."""
    cells_before = read_cells(before, sheet)
    cells_after = read_cells(after, sheet)
    if column is None:
        if not header:
            raise ValueError("give --column or --header")
        column = find_column(cells_before, header, header_row)
        if find_column(cells_after, header, header_row) != column:
            return {"ok": False, "column": column,
                    "changes": [{"cell": "header", "problem": "the column moved in the after copy"}]}
    column = column.upper()
    skip = set() if include_header or header is None else {header_row}
    old = column_values(cells_before, column, skip)
    new = column_values(cells_after, column, skip)
    changes = []
    for row in sorted(set(old) | set(new)):
        ref = "%s!%s%d" % (sheet, column, row)
        if row not in new:
            changes.append({"cell": ref, "problem": "removed", "before": old[row]})
        elif row not in old:
            changes.append({"cell": ref, "problem": "added", "after": new[row]})
        elif old[row] != new[row]:
            changes.append({"cell": ref, "problem": "changed", "before": old[row], "after": new[row]})
    return {"ok": not changes, "column": column, "cells_checked": len(old), "changes": changes}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("before", help="workbook before the edit (.xlsx)")
    parser.add_argument("after", help="workbook after the edit (.xlsx)")
    parser.add_argument("--sheet", required=True, help="sheet name")
    parser.add_argument("--column", help="column letter, for example E")
    parser.add_argument("--header", help="text of the header cell of the column")
    parser.add_argument("--header-row", type=int, default=1, help="row of the header cells (default 1)")
    parser.add_argument("--include-header", action="store_true", help="compare the header cell too")
    args = parser.parse_args(argv)
    for path in (args.before, args.after):
        if not os.path.isfile(path):
            print("ERROR: file not found: %s" % path)
            return 2
    try:
        result = compare(args.before, args.after, args.sheet, args.column, args.header,
                         args.header_row, args.include_header)
    except (KeyError, ValueError, BadZipFile, ElementTree.ParseError, OSError) as error:
        print("ERROR: %s" % error)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
