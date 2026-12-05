"""Build one package drawing list (Excel) from several issue columns, with a Check tab.

Usage:
  python build_package_list.py --from "<xlsx>|<tab>|<number-col>|<title-col>|<mark-col>=<label>" ...
         [--win "<SHEET>..<SHEET>=<label>"] [--drop <SHEET>] [--add "<SHEET>=<title>=<label>"]
         [--default-win last|first] [--newer-than "YYYY-MM-DD HH:MM"] [--two-column]
         --out <list.xlsx> [--overwrite]

--from (repeat, one for each issue): a column of an Excel list that marks the sheets of that issue.
  The fields are split by "|" (a Windows path holds ":"). The mark column can be "-": then every
  row with a sheet number counts as marked. A sixth field gives the header rows (default 3):
  "<xlsx>|<tab>|B|C|M|3=CD #1". The label after the last "=" names the issue.
Order: the order of the first --from. Sheets that only a later --from marks follow, in their own
  order. Sheets from --add come last.
Which issue wins (for the title and the Source column): the last --from that marks the sheet
  (--default-win first: the first). --win "A-101..A-199=<label>" makes one issue win for the sheets
  from A-101 to A-199 in the list order (or one sheet: "A-101=<label>"). It takes effect only for
  sheets that issue marks.
--drop removes a sheet. --add adds a sheet that no list marks. --newer-than lists each source file
  that was changed after the given time.

Output "Sheets": Sheet, Title, Source, Group (header in row 1: read it with
  read_sheet_list.py --tab Sheets --number-col A --title-col B --source-col C --all-rows --header-rows 1).
  --two-column writes Sheet and Title only. Output "Check": one row for each thing to look at:
  IN TWO SOURCES, NOT MARKED, TITLE DIFFERS, DROPPED, ADDED, WIN NOT MARKED, DUPLICATE IN SOURCE,
  FILE NEWER. The input files are only read. The output is not replaced without --overwrite.

Exit codes: 0 ok, 2 bad arguments or bad file, 3 openpyxl is missing, 4 the output exists.
"""
import argparse
import datetime
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also under python -I

import read_sheet_list as rsl  # noqa: E402


def key_of(sheet):
    """'XX1.0', 'XX1-0' and 'xx 1 0' are one sheet. Pure logic."""
    return re.sub(r"[\s\-\.]", "", sheet or "").upper()


def same_text(a, b):
    return re.sub(r"\s+", " ", a or "").strip().upper() == re.sub(r"\s+", " ", b or "").strip().upper()


def parse_from(text):
    """'path|tab|B|C|M[|3]=label' -> dict. Raises ValueError for a bad value."""
    spec, sep, label = text.rpartition("=")
    if not sep or not label.strip():
        raise ValueError("--from needs a label after '=': %r" % text)
    parts = [p.strip() for p in spec.split("|")]
    if len(parts) not in (5, 6) or not all(parts[:4]):
        raise ValueError("--from is <xlsx>|<tab>|<number-col>|<title-col>|<mark-col>[|<header rows>]=<label>: %r" % text)
    mark = None if parts[4] in ("-", "") else rsl.col_index(parts[4])
    return {"path": parts[0], "tab": parts[1], "number": rsl.col_index(parts[2]), "title": rsl.col_index(parts[3]),
            "mark": mark, "header": int(parts[5]) if len(parts) == 6 else 3, "label": label.strip()}


def read_source(rows, src):
    """Pure logic. rows: row tuples of the tab. Returns (marked items, all items). Each item has
    sheet, title, group, row. A group header row (a number cell that is not a sheet number) sets the group."""
    allrows = rsl.extract(rows, src["number"], src["title"], None, src["header"])
    if src["mark"] is None:
        return allrows, allrows
    marked = rsl.extract(rows, src["number"], src["title"], src["mark"], src["header"])
    group = {i["row"]: i.get("group", "") for i in allrows}
    for m in marked:
        m["group"] = group.get(m["row"], "")
    return marked, allrows


def parse_win(text):
    """'A-101..A-199=CD3' -> (first, last, label); 'A-101=CD3' -> ('A-101', 'A-101', 'CD3')."""
    spec, sep, label = text.rpartition("=")
    if not sep or not label.strip() or not spec.strip():
        raise ValueError("--win is <SHEET>..<SHEET>=<label> or <SHEET>=<label>: %r" % text)
    first, dots, last = spec.partition("..")
    return first.strip(), (last if dots else first).strip(), label.strip()


def merge(sources, wins=(), drops=(), adds=(), default_win="last"):
    """Pure logic. sources: [{"label", "marked": [item], "all": [item]}] in --from order.
    wins: [(first, last, label)]. drops: [sheet]. adds: [(sheet, title, label)].
    Returns (sheets [{"sheet", "title", "source", "group"}], check [(type, sheet, detail)]).
    Raises ValueError for a win range whose end is not in the list."""
    check = []
    order, info = [], {}
    for s in sources:
        seen = set()
        for it in s["marked"]:
            k = key_of(it["sheet"])
            if k in seen:
                check.append(("DUPLICATE IN SOURCE", it["sheet"], "%s lists it twice (row %s)" % (s["label"], it.get("row", "?"))))
                continue
            seen.add(k)
            if k not in info:
                info[k] = {"sheet": it["sheet"], "marks": {}, "group": it.get("group", "")}
                order.append(k)
            info[k]["marks"][s["label"]] = it.get("title", "")
            if not info[k]["group"]:
                info[k]["group"] = it.get("group", "")
    labels = [s["label"] for s in sources]
    # which issue wins
    winner = {}
    for k in order:
        have = [lb for lb in labels if lb in info[k]["marks"]]
        winner[k] = have[-1] if default_win == "last" else have[0]
    for first, last, label in wins:
        if label not in labels:
            raise ValueError("--win names an issue that no --from has: %s" % label)
        ka, kb = key_of(first), key_of(last)
        for end in (ka, kb):
            if end not in info:
                raise ValueError("--win range end %s is not in the list" % end)
        i, j = order.index(ka), order.index(kb)
        if i > j:
            i, j = j, i
        for k in order[i:j + 1]:
            if label in info[k]["marks"]:
                winner[k] = label
            else:
                check.append(("WIN NOT MARKED", info[k]["sheet"], "%s does not mark it; %s stays" % (label, winner[k])))
    drop_keys = {key_of(d) for d in drops}
    for d in drops:
        if key_of(d) not in info:
            check.append(("DROPPED", d, "not in any source: nothing to drop"))
    sheets = []
    for k in order:
        inf = info[k]
        if k in drop_keys:
            check.append(("DROPPED", inf["sheet"], "marked in %s" % ", ".join(inf["marks"])))
            continue
        w = winner[k]
        title = inf["marks"][w] or next((t for t in inf["marks"].values() if t), "")
        if len(inf["marks"]) > 1:
            check.append(("IN TWO SOURCES", inf["sheet"], "marked in %s; wins: %s" % (", ".join(inf["marks"]), w)))
            titles = [(lb, t) for lb, t in inf["marks"].items() if t]
            if any(not same_text(titles[0][1], t) for lb, t in titles[1:]):
                check.append(("TITLE DIFFERS", inf["sheet"], " | ".join("%s: %s" % (lb, t) for lb, t in titles)))
        sheets.append({"sheet": inf["sheet"], "title": title, "source": w, "group": inf["group"]})
    in_out = {key_of(s["sheet"]) for s in sheets}
    for s in sources:
        for it in s["all"]:
            k = key_of(it["sheet"])
            if k in info or k in in_out or k in drop_keys:
                continue
            if k in {key_of(a[0]) for a in adds}:
                continue
            if not any(c[0] == "NOT MARKED" and key_of(c[1]) == k for c in check):
                where = [x["label"] for x in sources if any(key_of(y["sheet"]) == k for y in x["all"])]
                check.append(("NOT MARKED", it["sheet"], "listed in %s, marked in no source" % ", ".join(where)))
    for sheet, title, label in adds:
        k = key_of(sheet)
        if k in {key_of(s["sheet"]) for s in sheets}:
            check.append(("ADDED", sheet, "already in the list: not added"))
            continue
        sheets.append({"sheet": sheet, "title": title, "source": label, "group": ""})
        check.append(("ADDED", sheet, "added by the user (%s)" % label))
    return sheets, check


def write_workbook(path, sheets, check, two_column=False):
    import openpyxl
    from openpyxl.styles import Font
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheets"
    ws.append(["Sheet", "Title"] if two_column else ["Sheet", "Title", "Source", "Group"])
    for s in sheets:
        ws.append([s["sheet"], s["title"]] if two_column else [s["sheet"], s["title"], s["source"], s["group"]])
    ck = wb.create_sheet("Check")
    ck.append(["Check", "Sheet", "Detail"])
    for row in check:
        ck.append(list(row))
    for sh, widths in ((ws, (14, 48, 18, 22)), (ck, (22, 14, 90))):
        for cell in sh[1]:
            cell.font = Font(bold=True)
        for i, wd in enumerate(widths):
            sh.column_dimensions[chr(65 + i)].width = wd
        sh.freeze_panes = "A2"
    tmp = path + ".partial"
    wb.save(tmp)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--from", dest="sources", action="append", default=[], metavar="SPEC")
    ap.add_argument("--win", action="append", default=[])
    ap.add_argument("--drop", action="append", default=[])
    ap.add_argument("--add", action="append", default=[], metavar="SHEET=TITLE=LABEL")
    ap.add_argument("--default-win", choices=("last", "first"), default="last")
    ap.add_argument("--newer-than", help='"YYYY-MM-DD HH:MM": list each source file changed after this time')
    ap.add_argument("--two-column", action="store_true", help="Sheets tab with Sheet and Title only")
    ap.add_argument("--out")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    from winpath import windows_path
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        import openpyxl
    except ImportError:
        print(rsl.missing_message("openpyxl"))
        return 3
    if a.check:
        print("openpyxl", openpyxl.__version__)
        return 0
    if not a.sources or not a.out:
        print("Give at least one --from and --out.")
        return 2
    try:
        specs = []
        for text in a.sources:
            sp = parse_from(text)
            sp["path"] = windows_path(sp["path"])
            specs.append(sp)
        if len({s["label"] for s in specs}) != len(specs):
            raise ValueError("two --from have the same label")
        wins = [parse_win(w) for w in a.win]
        adds = []
        for text in a.add:
            parts = text.split("=")
            if len(parts) < 3 or not parts[0].strip():
                raise ValueError("--add is <SHEET>=<title>=<label>: %r" % text)
            adds.append((parts[0].strip(), "=".join(parts[1:-1]).strip(), parts[-1].strip()))
        newer = datetime.datetime.strptime(a.newer_than, "%Y-%m-%d %H:%M").timestamp() if a.newer_than else None
    except ValueError as e:
        print("BAD ARGUMENT  %s" % e)
        return 2
    out = windows_path(a.out)
    if os.path.exists(out) and not a.overwrite:
        print("STOP: %s exists. Use a new name, or --overwrite." % out)
        return 4
    sources, extra = [], []
    for sp in specs:
        if not os.path.isfile(sp["path"]):
            print("FILE NOT FOUND  " + sp["path"])
            return 2
        wb = openpyxl.load_workbook(sp["path"], read_only=True, data_only=True)
        if sp["tab"] not in wb.sheetnames:
            print("TAB NOT FOUND  %s in %s. Tabs: %s" % (sp["tab"], os.path.basename(sp["path"]), ", ".join(wb.sheetnames)))
            return 2
        rows = list(wb[sp["tab"]].iter_rows(values_only=True))
        wb.close()
        marked, allrows = read_source(rows, sp)
        sources.append({"label": sp["label"], "marked": marked, "all": allrows})
        mt = os.path.getmtime(sp["path"])
        print("SOURCE    %s: %d marked, %d listed (%s)" % (sp["label"], len(marked), len(allrows), os.path.basename(sp["path"])))
        if newer is not None and mt > newer:
            extra.append(("FILE NEWER", "", "%s: %s changed %s, after %s" % (
                sp["label"], os.path.basename(sp["path"]),
                datetime.datetime.fromtimestamp(mt).strftime("%Y-%m-%d %H:%M"), a.newer_than)))
    try:
        sheets, check = merge(sources, wins, a.drop, adds, a.default_win)
    except ValueError as e:
        print("BAD ARGUMENT  %s" % e)
        return 2
    check += extra
    write_workbook(out, sheets, check, a.two_column)
    for typ, sh, detail in check:
        print("%-20s %s  %s" % (typ, sh, detail))
    print("SHEETS    %d" % len(sheets))
    print("CHECK     %d rows" % len(check))
    print("OUTPUT    " + out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
