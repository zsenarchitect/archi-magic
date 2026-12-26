"""Match a specification list in Excel to a folder of spec PDFs (issue #691).

  plan   Read the list and the folder. Write a table (CSV). Change nothing.
         python spec_files.py plan <list.xlsx> <pdf folder> --tab "<tab>"
             --number-col A --title-col B --first-row 2 --out plan.csv
  rename Rename the files that the plan marks "rename". Writes an undo CSV.
         python spec_files.py rename plan.csv --undo-csv undo.csv
         python spec_files.py rename --undo undo.csv
  mark   Write "yes" or "no" for each list row in one empty column, in a NEW workbook.
         python spec_files.py mark <list.xlsx> plan.csv --tab "<tab>" --col F
             --out <new.xlsx> [--yes "<text>"] [--no "<text>"]

The plan has one row for each list row (match, rename, missing, two files, no number, same
number twice) and one row for each PDF that is not in the list (extra file). A new name is
"<number> - <title>.pdf". Section numbers are compared by their digits: "08 71 00",
"087100" and "08-71-00" are the same; "08 71 00.13" is another section.

mark edits only the cells of that column inside the .xlsx package. All other parts of the
file stay byte for byte the same. So conditional formatting, charts and slicers are not
lost. It needs no Excel and it never closes an Excel window.

Exit codes: 0 done, 2 bad input, 3 refused (a file is open, a name is taken, a cell is not
empty, the output exists). Uses openpyxl to read the list.
"""
import argparse
import csv
import os
import re
import sys
import zipfile
from xml.sax.saxutils import escape

SECTION_RE = re.compile(r"^\s*(\d{2})[\s._-]?(\d{2})[\s._-]?(\d{2})(?:\.(\d{2}))?(?!\d)")
FIELDS = ["list_row", "number", "title", "status", "old_name", "new_name", "folder"]
BAD_NAME = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class Refused(Exception):
    pass


def section_key(text):
    m = SECTION_RE.match(str(text or ""))
    return "".join(part or "" for part in m.groups()) if m else None


def section_label(key):
    label = "%s %s %s" % (key[:2], key[2:4], key[4:6])
    return label + ("." + key[6:] if len(key) > 6 else "")


def new_name(key, title):
    title = re.sub(r"\s+", " ", BAD_NAME.sub(" ", title)).strip(" .")
    return "%s - %s.pdf" % (section_label(key), title) if title else None


def make_plan(rows, names, folder):
    """rows: [(row number, number text, title)]. names: the PDF names in the folder."""
    files = {}
    for name in sorted(names):
        files.setdefault(section_key(name), []).append(name)
    counts = {}
    for _row, number, _title in rows:
        key = section_key(number)
        counts[key] = counts.get(key, 0) + 1
    plan, used = [], set()
    for row, number, title in rows:
        key = section_key(number)
        item = dict.fromkeys(FIELDS, "")
        item.update(list_row=row, number=number, title=title, folder=folder)
        found = files.get(key, []) if key else []
        used.update(found)
        if key is None:
            item["status"] = "no number"
        elif counts[key] > 1:
            item["status"] = "same number twice"
        elif not found:
            item["status"] = "missing"
        elif len(found) > 1:
            item["status"], item["old_name"] = "two files", " | ".join(found)
        else:
            wanted = new_name(key, title) or found[0]
            item["old_name"], item["new_name"] = found[0], wanted
            item["status"] = "match" if wanted == found[0] else "rename"
        plan.append(item)
    for name in sorted(names):
        if name not in used:
            item = dict.fromkeys(FIELDS, "")
            item.update(status="extra file", old_name=name, folder=folder)
            plan.append(item)
    return plan


def read_list(path, tab, number_col, title_col, first_row):
    import openpyxl
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if tab not in book.sheetnames:
            raise ValueError("no tab %r. Tabs: %s" % (tab, ", ".join(book.sheetnames)))
        n, t = column_number(number_col), column_number(title_col)
        rows = []
        for at, cells in enumerate(book[tab].iter_rows(min_row=first_row, values_only=True), first_row):
            number = cells[n - 1] if len(cells) >= n else None
            title = cells[t - 1] if len(cells) >= t else None
            if number is not None and str(number).strip():
                rows.append((at, str(number).strip(), str(title or "").strip()))
        return rows
    finally:
        book.close()


def write_csv(path, fields, rows):
    with open(path, "x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def same_file(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


def rename(pairs, undo_csv):
    """Check every pair first. Then rename. A file that is open is reported; the others go on."""
    targets = set()
    for old, new in pairs:
        if not os.path.isfile(old):
            raise Refused("not found: %s" % old)
        key = os.path.normcase(new)
        if key in targets or (os.path.exists(new) and not same_file(old, new)):
            raise Refused("the new name is taken: %s" % new)
        targets.add(key)
    done, locked = [], []
    if undo_csv:
        write_csv(undo_csv, ["old", "new"], [])
    for old, new in pairs:
        try:
            os.rename(old, new)
        except PermissionError:
            locked.append(old)
            continue
        done.append((old, new))
        if undo_csv:  # after each file, so that a stop in the middle can be undone
            with open(undo_csv, "a", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerow([old, new])
    return done, locked


def column_number(letters):
    if not re.match(r"^[A-Za-z]{1,3}$", letters):
        raise ValueError("bad column: %s" % letters)
    total = 0
    for ch in letters.upper():
        total = total * 26 + ord(ch) - 64
    return total


def set_cells(xml, letters, values):
    """Put text in empty cells of one column. values: {row number: text}. Returns the new XML."""
    letters, column = letters.upper(), column_number(letters)
    left = dict(values)

    def edit_row(m):
        head, body = m.group(1), m.group(3) or ""
        number = re.search(r'\br="(\d+)"', head)
        row = int(number.group(1)) if number else None
        if row not in left:
            return m.group(0)
        text = left.pop(row)
        at, style = len(body), ""
        for cell in re.finditer(r"<c\b([^>]*?)(?:/>|>(.*?)</c>)", body, re.S):
            ref = re.search(r'\br="([A-Z]+)\d+"', cell.group(1))
            if not ref:
                raise Refused("row %d has a cell without a reference" % row)
            here = column_number(ref.group(1))
            if here == column:
                if (cell.group(2) or "").strip():
                    raise Refused("cell %s%d is not empty" % (letters, row))
                found = re.search(r'\bs="\d+"', cell.group(1))
                style = " " + found.group(0) if found else ""
                body, at = body[:cell.start()] + body[cell.end():], cell.start()
                break
            if here > column:
                at = cell.start()
                break
        new = '<c r="%s%d"%s t="inlineStr"><is><t>%s</t></is></c>' % (letters, row, style, escape(text))
        head = re.sub(r'\s+spans="[^"]*"', "", head).rstrip()
        return "<row%s>%s</row>" % (head, body[:at] + new + body[at:])

    xml = re.sub(r"<row\b([^>]*?)(/>|>(.*?)</row>)", edit_row, xml, flags=re.S)
    if left:
        raise Refused("rows not found in the sheet: %s" % ", ".join(str(r) for r in sorted(left)))
    return xml


def attribute(tag, name):
    m = re.search(r'\b%s="([^"]*)"' % re.escape(name), tag)
    return m.group(1) if m else None


def sheet_part(package, tab):
    book = package.read("xl/workbook.xml").decode("utf-8")
    links = package.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    for tag in re.findall(r"<sheet\b[^>]*>", book):
        if attribute(tag, "name") == escape(tab, {'"': "&quot;"}):
            wanted = attribute(tag, "r:id")
            for link in re.findall(r"<Relationship\b[^>]*>", links):
                if attribute(link, "Id") == wanted:
                    target = attribute(link, "Target")
                    return target.lstrip("/") if target.startswith("/") else "xl/" + target
    raise ValueError("no tab %r in the workbook" % tab)


def mark(source, out, tab, letters, values):
    if not source.lower().endswith(".xlsx"):
        raise ValueError("mark works with .xlsx only")
    if os.path.exists(out):
        raise Refused("the output exists: %s" % out)
    lock = os.path.join(os.path.dirname(os.path.abspath(source)), "~$" + os.path.basename(source))
    if os.path.exists(lock):
        raise Refused("the workbook is open in Excel. Ask the user to save and close it")
    with zipfile.ZipFile(source) as package:
        part = sheet_part(package, tab)
        changed = set_cells(package.read(part).decode("utf-8"), letters, values)
        temp = out + ".tmp"
        try:
            with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as target:
                for info in package.infolist():
                    data = changed.encode("utf-8") if info.filename == part else package.read(info)
                    target.writestr(info, data)
            os.rename(temp, out)
        finally:
            if os.path.exists(temp):
                os.remove(temp)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("workbook")
    p.add_argument("folder")
    p.add_argument("--tab", required=True)
    p.add_argument("--number-col", required=True)
    p.add_argument("--title-col", required=True)
    p.add_argument("--first-row", type=int, default=2)
    p.add_argument("--out", required=True)
    p = sub.add_parser("rename")
    p.add_argument("plan", nargs="?")
    p.add_argument("--undo-csv")
    p.add_argument("--undo")
    p = sub.add_parser("mark")
    p.add_argument("workbook")
    p.add_argument("plan")
    p.add_argument("--tab", required=True)
    p.add_argument("--col", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--yes", default="\u2713")
    p.add_argument("--no", default="\u2717")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            folder = os.path.abspath(args.folder)
            names = [n for n in os.listdir(folder) if n.lower().endswith(".pdf")]
            plan = make_plan(read_list(args.workbook, args.tab, args.number_col, args.title_col,
                                       args.first_row), names, folder)
            write_csv(args.out, FIELDS, plan)
            for item in plan:
                print("%-17s | %s | %s -> %s" % (item["status"], item["number"], item["old_name"], item["new_name"]))
            print("PLAN: %s. Nothing was changed." % args.out)
        elif args.command == "rename":
            if args.undo:
                pairs = [(r["new"], r["old"]) for r in reversed(read_csv(args.undo))]
            elif args.plan and args.undo_csv:
                pairs = [(os.path.join(r["folder"], r["old_name"]), os.path.join(r["folder"], r["new_name"]))
                         for r in read_csv(args.plan) if r["status"] == "rename"]
            else:
                raise ValueError("give a plan and --undo-csv, or --undo")
            done, locked = rename(pairs, None if args.undo else args.undo_csv)
            print("RENAMED: %d" % len(done))
            for path in locked:
                print("OPEN IN ANOTHER PROGRAM, not renamed: %s" % path)
            return 3 if locked else 0
        else:
            values = {int(r["list_row"]): args.yes if r["status"] in ("match", "rename") else args.no
                      for r in read_csv(args.plan) if r["list_row"]}
            mark(args.workbook, args.out, args.tab, args.col, values)
            print("MARKED: %d row(s) in %s" % (len(values), args.out))
        return 0
    except Refused as exc:
        print("REFUSED: %s" % exc)
        return 3
    except (OSError, ValueError, KeyError, ImportError, zipfile.BadZipFile) as exc:
        print("ERROR: %s" % exc)
        if isinstance(exc, ImportError):
            print("Install openpyxl for this user, and run without -I and -s.")
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
