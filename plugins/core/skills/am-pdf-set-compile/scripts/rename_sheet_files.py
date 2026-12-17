"""Rename sheet PDFs in a folder to the naming rule of this skill: "<SHEET> <TITLE>.pdf".

Usage:
  python rename_sheet_files.py <folder>                 (dry run: prints the table, changes nothing)
  python rename_sheet_files.py <folder> --apply         (renames the files)
  python rename_sheet_files.py --undo <undo.csv>        (puts the names back)

Options: --upper (upper case the new names), --space-hyphens (a "-" inside the title becomes a
space), --space-underscores (a "_" inside the title becomes a space), --undo-csv <file>.

The rule (fixed rule 3 of the skill): one space after the sheet number, no leading or trailing
"-" or "_" in the title, single spaces. Inner hyphens, inner underscores, upper and lower case
and the extension stay as they are, unless you give the option above. The folder is not searched
below the top level.

Two files that give one new name are old and new versions of one sheet. The newest file (modified
time) wins. The older file goes to the "_superseded" subfolder (only with --apply), never to the
trash, and its name stays. A file is never overwritten. A second run changes nothing.
Each --apply writes an undo CSV (old path, new path) and prints its path.
Names that do not start with a sheet number are listed as NOT MATCHED and are not touched.

Exit codes: 0 ok, 2 bad arguments, 4 an undo file could not be written.
"""
import argparse
import csv
import datetime
import os
import re
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # also under python -I

SHEET_RE = re.compile(r"^([A-Za-z]{1,3}-?\d{2,4}(?:\.\d+)?[A-Za-z]?)(.*)$", re.S)
HIDDEN_OR_SYSTEM = 0x2 | 0x4
SUPERSEDED = "_superseded"


def new_name(filename, upper=False, space_hyphens=False, space_underscores=False):
    """Pure logic. Returns (new file name, [reasons]) or None when the name does not start with a
    sheet number and a title. The extension is kept as written."""
    stem, ext = os.path.splitext(filename)
    if ext.lower() != ".pdf":
        return None
    m = SHEET_RE.match(stem)
    if not m:
        return None
    sheet, rest = m.group(1), m.group(2)
    if rest and not re.match(r"^[\s\-_]", rest):
        return None                       # "A-1010" style run-on: not a number followed by a title
    title = rest
    reasons = []
    if not re.match(r"^ [^\s\-_]", title):
        reasons.append("separator after the sheet number")
    title = re.sub(r"^[\s_\-]+", "", title)
    if re.search(r"[\s_\-]+$", title):
        reasons.append("trailing - or _")
    title = re.sub(r"[\s_\-]+$", "", title)
    if space_hyphens and "-" in title:
        reasons.append("hyphen in the title")
        title = title.replace("-", " ")
    if space_underscores and "_" in title:
        reasons.append("underscore in the title")
        title = title.replace("_", " ")
    if re.search(r"\s{2,}", title) or re.search(r"\s", title.replace(" ", "")):
        reasons.append("extra spaces")
    title = re.sub(r"\s+", " ", title).strip()
    if not title:
        return None
    result = sheet + " " + title
    if upper and result != result.upper():
        reasons.append("upper case")
        result = result.upper()
    return result + ext, reasons


def plan_renames(entries, upper=False, space_hyphens=False, space_underscores=False):
    """Pure logic. entries: [(file name, mtime)]. Returns (renames, superseded, ok, unmatched):
    renames [(old, new, reasons)], superseded [(old, winner, old mtime, winner mtime)],
    ok [names that already fit], unmatched [names]."""
    groups, unmatched = {}, []
    for name, mt in sorted(entries):
        res = new_name(name, upper, space_hyphens, space_underscores)
        if res is None:
            unmatched.append(name)
            continue
        groups.setdefault(res[0].lower(), []).append((name, mt, res[0], res[1]))
    renames, superseded, ok = [], [], []
    for key, items in sorted(groups.items()):
        # newest wins; on a tie the file that already has the final name; then the first by name
        items.sort(key=lambda it: (-it[1], it[0] != it[2], it[0]))
        win = items[0]
        if win[0] == win[2]:
            ok.append(win[0])
        else:
            renames.append((win[0], win[2], win[3]))
        for lose in items[1:]:
            superseded.append((lose[0], win[2], lose[1], win[1]))
    return renames, superseded, ok, unmatched


def stamp(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d %H:%M")


def scan(folder):
    out = []
    for n in sorted(os.listdir(folder)):
        p = os.path.join(folder, n)
        if not os.path.isfile(p) or not n.lower().endswith(".pdf"):
            continue
        if getattr(os.stat(p), "st_file_attributes", 0) & HIDDEN_OR_SYSTEM:
            continue
        out.append((n, os.path.getmtime(p)))
    return out


def safe_move(src, dst):
    """Rename without overwriting. A change of case only goes through a temporary name, because
    Windows treats the two names as one file. Returns False when dst exists."""
    if os.path.normcase(src) == os.path.normcase(dst):
        if src == dst:
            return True
        tmp = src + ".renaming-tmp"
        os.rename(src, tmp)
        os.rename(tmp, dst)
        return True
    if os.path.exists(dst):
        return False
    os.rename(src, dst)
    return True


def free_name(folder, name):
    """A name that does not exist in folder: name, or "<stem> (2)<ext>" and so on."""
    stem, ext = os.path.splitext(name)
    cand, i = name, 1
    while os.path.exists(os.path.join(folder, cand)):
        i += 1
        cand = "%s (%d)%s" % (stem, i, ext)
    return cand


def apply_plan(folder, renames, superseded):
    """Do the moves. Returns (done [(old path, new path)], blocked [(old, new)]). The older files
    move first, so their names are free. A rename that waits for another rename runs in a later pass."""
    done = []
    sup = os.path.join(folder, SUPERSEDED)
    for old, win, omt, wmt in superseded:
        os.makedirs(sup, exist_ok=True)
        dst = os.path.join(sup, free_name(sup, old))
        src = os.path.join(folder, old)
        os.rename(src, dst)
        done.append((src, dst))
    pending = list(renames)
    while pending:
        left = []
        for old, new, reasons in pending:
            src, dst = os.path.join(folder, old), os.path.join(folder, new)
            if safe_move(src, dst):
                done.append((src, dst))
            else:
                left.append((old, new, reasons))
        if len(left) == len(pending):
            return done, [(o, n) for o, n, r in left]
        pending = left
    return done, []


def write_undo(path, done):
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["old_path", "new_path"])
        w.writerows(done)


def undo(path):
    """Put names back, newest move first. Never overwrites. Returns (restored, skipped)."""
    with open(path, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    restored, skipped = 0, []
    for row in reversed(rows):
        old, new = row["old_path"], row["new_path"]
        if not os.path.exists(new):
            skipped.append("%s: not found" % new)
        elif os.path.exists(old) and os.path.normcase(old) != os.path.normcase(new):
            skipped.append("%s: the old name exists" % old)
        else:
            safe_move(new, old)
            restored += 1
    return restored, skipped


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--apply", action="store_true", help="rename the files (default: dry run)")
    ap.add_argument("--dry", action="store_true", help="dry run (this is the default)")
    ap.add_argument("--upper", action="store_true", help="upper case the new names")
    ap.add_argument("--space-hyphens", action="store_true", help='a "-" inside the title becomes a space')
    ap.add_argument("--space-underscores", action="store_true", help='a "_" inside the title becomes a space')
    ap.add_argument("--undo-csv", help="where to write the undo file (default: in the folder)")
    ap.add_argument("--undo", metavar="UNDO_CSV", help="put the names back from an undo file")
    a = ap.parse_args(argv)
    from winpath import fix_args
    fix_args(a, ("folder", "undo_csv", "undo"))
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if a.undo:
        if not os.path.isfile(a.undo):
            print("UNDO FILE NOT FOUND  " + a.undo)
            return 2
        restored, skipped = undo(a.undo)
        for s in skipped:
            print("SKIPPED   " + s)
        print("RESTORED  %d" % restored)
        return 0
    if not a.folder or not os.path.isdir(a.folder):
        print("Give the folder with the sheet PDFs.")
        return 2
    if a.apply and a.dry:
        print("Give --apply or --dry, not both.")
        return 2
    renames, superseded, ok, unmatched = plan_renames(scan(a.folder), a.upper, a.space_hyphens, a.space_underscores)
    for old, new, reasons in renames:
        print("RENAME    %s -> %s  (%s)" % (old, new, ", ".join(reasons) or "none"))
    for old, win, omt, wmt in superseded:
        print("SUPERSEDED  %s (%s) is older than %s (%s)%s" % (
            old, stamp(omt), win, stamp(wmt), "" if a.apply else "  [moves to %s with --apply]" % SUPERSEDED))
    for n in unmatched:
        print("NOT MATCHED  %s: no sheet number (like A-101) and title at the start. Left as it is." % n)
    print("COUNT     rename %d, superseded %d, already fine %d, not matched %d" % (
        len(renames), len(superseded), len(ok), len(unmatched)))
    if not a.apply:
        print("DRY RUN   nothing changed. Run again with --apply to rename.")
        return 0
    if not renames and not superseded:
        print("NOTHING TO DO")
        return 0
    done, blocked = apply_plan(a.folder, renames, superseded)
    for old, new in blocked:
        print("BLOCKED   %s -> %s: the new name exists. Left as it is." % (old, new))
    undo_path = a.undo_csv or os.path.join(a.folder, "rename_undo_%s.csv" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    try:
        write_undo(undo_path, done)
    except OSError as e:
        print("UNDO FILE NOT WRITTEN  %s" % e)
        return 4
    print("DONE      %d moves" % len(done))
    print("UNDO FILE " + undo_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
