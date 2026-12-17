import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import compile_set as cs  # noqa: E402
import read_sheet_list as rsl  # noqa: E402

pypdf = pytest.importorskip("pypdf")


def make_pdf(path, pages=1, mtime=None):
    w = pypdf.PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=72 * 36, height=72 * 24)
    with open(path, "wb") as fh:
        w.write(fh)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


SHEETS = [
    {"sheet": "T-001", "title": "Title Sheet"},
    {"sheet": "G-001", "title": "General Notes"},
    {"sheet": "G-002", "title": "Life Safety"},
    {"sheet": "A-101", "title": "Plan"},
]


@pytest.mark.parametrize("name,expected", [
    ("A-101 FIRST FLOOR PLAN.pdf", ("A-101", "FIRST FLOOR PLAN")),
    ("A-101-FIRST FLOOR PLAN.pdf", ("A-101", "FIRST FLOOR PLAN")),
    ("A-101 - FIRST FLOOR PLAN.pdf", ("A-101", "FIRST FLOOR PLAN")),
    ("A-370 - DETAILS - DOORS.pdf", ("A-370", "DETAILS - DOORS")),
    ("dm-100 demo plan.pdf", ("DM-100", "demo plan")),
    ("notes.pdf", None),
])
def test_parse_name(name, expected):
    assert cs.parse_name(name) == expected


def test_newest_wins_unlisted_left_out_missing_reported(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "T-001 TITLE SHEET.pdf")
    make_pdf(src / "G-001 OLD NOTES.pdf", mtime=1_000_000)
    make_pdf(src / "G-001-NEW NOTES.pdf", mtime=2_000_000)
    make_pdf(src / "A-101 PLAN.pdf")
    make_pdf(src / "A-999 NOT IN LIST.pdf")
    files, unparsed = cs.scan_folder(str(src))
    plan, missing, dups, excluded = cs.build_plan(SHEETS, files)
    assert [p["sheet"] for p in plan] == ["T-001", "G-001", "A-101"]
    assert plan[1]["file"] == "G-001-NEW NOTES.pdf"
    assert plan[1]["bookmark"] == "G-001 NEW NOTES"
    assert missing == ["G-002 Life Safety"]
    assert dups[0]["ignored"] == ["G-001 OLD NOTES.pdf"]
    assert excluded == ["A-999 NOT IN LIST.pdf"]


def test_compile_verify_refuse_overwrite_and_diff(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    for s in SHEETS:
        make_pdf(src / ("%s %s.pdf" % (s["sheet"], s["title"].upper())), mtime=1_000_000)
    sheets = tmp_path / "sheets.json"
    sheets.write_text(json.dumps(SHEETS), encoding="utf-8")
    out = tmp_path / "out" / "Set.pdf"
    out.parent.mkdir()
    args = [str(src), str(sheets), str(out)]

    assert cs.main(args + ["--dry"]) == 0
    assert not out.exists()
    assert cs.main(args) == 0
    r = pypdf.PdfReader(str(out))
    assert len(r.pages) == 4
    assert [o.title for o in r.outline] == ["T-001 TITLE SHEET", "G-001 GENERAL NOTES", "G-002 LIFE SAFETY", "A-101 PLAN"]
    assert "VERIFY    pages 4, bookmarks 4, plan 4, OK" in capsys.readouterr().out

    # Second run without --overwrite must stop and keep the file.
    before = out.read_bytes()
    assert cs.main(args) == 4
    assert out.read_bytes() == before

    # Update one sheet, add a hyphen-named newer copy: diff reports it, overwrite rebuilds.
    make_pdf(src / "A-101-PLAN REV.pdf", mtime=2_000_000)
    assert cs.main(args + ["--overwrite"]) == 0
    text = capsys.readouterr().out
    assert "UPDATED  A-101" in text
    assert "RENAMED  bookmark 'A-101 PLAN' -> 'A-101 PLAN REV'" in text
    assert pypdf.PdfReader(str(out)).outline[3].title == "A-101 PLAN REV"


@pytest.mark.parametrize("raw,expected", [
    ("_ENLARGED PLANS-SHARED LOUNGES B", "ENLARGED PLANS-SHARED LOUNGES B"),
    ("- MILLWORK DETAILS - LIBRARY", "MILLWORK DETAILS - LIBRARY"),
    ("MEZZANINE  PLAN", "MEZZANINE PLAN"),
    ("9th FLOOR FURNITURE PLAN", "9TH FLOOR FURNITURE PLAN"),
])
def test_normalize_title(raw, expected):
    assert cs.normalize_title(raw) == expected


def test_fallback_folder_and_user_exclude(tmp_path, capsys):
    main, old = tmp_path / "main", tmp_path / "old"
    main.mkdir()
    old.mkdir()
    make_pdf(main / "T-001 TITLE SHEET.pdf", mtime=2_000_000)
    make_pdf(old / "T-001 TITLE SHEET.pdf", mtime=3_000_000)  # newer, but main folder wins
    make_pdf(old / "G-001 _GENERAL  NOTES.pdf")
    make_pdf(main / "A-101 PLAN.pdf")
    sheets = tmp_path / "s.json"
    sheets.write_text(json.dumps(SHEETS), encoding="utf-8")
    out = tmp_path / "set.pdf"
    rc = cs.main([str(main), str(sheets), str(out), "--fallback", str(old), "--exclude", "g-002"])
    assert rc == 0
    text = capsys.readouterr().out
    assert "REMOVED BY USER  G-002" in text
    assert "FALLBACK  G-001" in text
    assert "MISSING" not in text
    assert [o.title for o in pypdf.PdfReader(str(out)).outline] == ["T-001 TITLE SHEET", "G-001 GENERAL NOTES", "A-101 PLAN"]


def test_multi_page_source_stops(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "T-001 TITLE.pdf", pages=2)
    sheets = tmp_path / "s.json"
    sheets.write_text(json.dumps(SHEETS[:1]), encoding="utf-8")
    assert cs.main([str(src), str(sheets), str(tmp_path / "o.pdf")]) == 6
    assert not (tmp_path / "o.pdf").exists()


def test_diff_manifest_order_and_removed():
    old = [{"sheet": "A", "file": "a", "mtime": "1", "bookmark": "A x"},
           {"sheet": "B", "file": "b", "mtime": "1", "bookmark": "B y"}]
    new = [{"sheet": "B", "file": "b", "mtime": "1", "bookmark": "B y"},
           {"sheet": "C", "file": "c", "mtime": "2", "bookmark": "C z"}]
    lines = cs.diff_manifest(old, new)
    assert any(l.startswith("ADDED    C") for l in lines)
    assert any(l.startswith("REMOVED  A") for l in lines)


def test_sheet_list_extract_and_columns():
    rows = [
        (None, None, "2026-01-01", "2026-02-01"),
        (None, None, "SD", "CD"),
        (None, None, None, "Issued for Bid"),
        ("T Series", "Title", None, None),
        ("T-001", "Title Sheet", "X", "X"),
        ("G-001", "Notes", "X", None),
        ("A-101", "Plan", None, "x"),
    ]
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=3)
    assert [g["sheet"] for g in got] == ["T-001", "A-101"]
    assert got[0]["row"] == 5
    assert rsl.col_index("M") == 12 and rsl.col_index("AA") == 26
    assert rsl.col_letter(12) == "M" and rsl.col_letter(26) == "AA"


def test_sheet_list_from_xlsx(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DRAWINGS"
    for r in [(None, None, "SD", "CD"), (None, None, None, None), (None, None, None, None),
              ("T-001", "Title", "X", "X"), ("A-101", "Plan", None, "X")]:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "DRAWINGS", "--number-col", "A", "--title-col", "B",
                     "--mark-col", "D", "--json", str(out)]) == 0
    assert [s["sheet"] for s in json.loads(out.read_text(encoding="utf-8"))] == ["T-001", "A-101"]


# ---- many folders, combined PDFs, source chart -------------------------------------------

import find_sources as fs  # noqa: E402
import source_chart as sc  # noqa: E402

LIST2 = ["A-101", "M-101", "FS1.0", "P-900.00", "TA-101M", "S-001", "S-002", "S-003", "C-100"]
WANT2 = {fs.norm(s): s for s in LIST2}


@pytest.mark.parametrize("text,expected", [
    ("A-101 - FIRST FLOOR PLAN", ("A-101", "FIRST FLOOR PLAN")),
    ("Firm_Proj - Sheet - M-101 - MECHANICAL PLAN", ("M-101", "MECHANICAL PLAN")),
    ("Consultant_Job - Sheet - FS1-0 - EQUIPMENT PLAN", ("FS1.0", "EQUIPMENT PLAN")),
    ("Firm - Sheet - P-900 - DEMOLITION PLAN", ("P-900.00", "DEMOLITION PLAN")),
    ("TA-101M - AV PLAN - MEZZANINE", ("TA-101M", "AV PLAN - MEZZANINE")),
    ("PDF - Sheet - S-001 - GENERAL NOTES I", ("S-001", "GENERAL NOTES I")),
    ("Specifications 033000", (None, None)),
])
def test_find_sheet_in_any_name(text, expected):
    assert fs.find_sheet(text, WANT2) == expected


def test_fill_by_position():
    order = ["S-001", "S-002", "S-003"]
    assert fs.fill_by_position({0: "S-001", 1: None, 2: "S-003"}, order) == {1: "S-002"}
    assert fs.fill_by_position({0: "S-001", 1: None, 2: None}, order) == {}


def make_combined(path, titles, mtime=None):
    w = pypdf.PdfWriter()
    for _ in titles:
        w.add_blank_page(width=72 * 36, height=72 * 24)
    for i, t in enumerate(titles):
        if t:
            w.add_outline_item(title=t, page_number=i)
    with open(path, "wb") as fh:
        w.write(fh)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def test_find_sources_many_folders_combined_prefer_and_build(tmp_path, capsys):
    new, old = tmp_path / "issue 2", tmp_path / "issue 1"
    (new / "arch").mkdir(parents=True)
    (old / "Archive").mkdir(parents=True)
    make_pdf(new / "arch" / "A-101 PLAN.pdf", mtime=1_000_000)
    make_pdf(old / "A-101 PLAN NEWER BUT NOT PREFERRED.pdf", mtime=5_000_000)
    make_pdf(old / "Archive" / "M-101 OLD.pdf", mtime=9_000_000)          # skipped folder
    make_pdf(old / "Firm - Sheet - M-101 - MECH PLAN.pdf", mtime=1_000_000)
    make_combined(new / "Mech Compiled.pdf", ["Firm - Sheet - M-101 - MECH PLAN REV"], mtime=2_000_000)  # 1 page -> single
    make_combined(old / "Structural Set.pdf", ["PDF - Sheet - S-001 - NOTES", None, "PDF - Sheet - S-003 - PLAN"], mtime=1_000_000)
    make_combined(old / "Group.pdf", ["SERIES S-001", "SERIES S-001"], mtime=3_000_000)  # group label: not used
    sheets = [{"sheet": s, "title": "List " + s, "group": "G"} for s in LIST2]
    sj = tmp_path / "sheets.json"
    sj.write_text(json.dumps(sheets), encoding="utf-8")
    plan_path = tmp_path / "plan.json"
    rc = fs.main([str(sj), "--folder", str(new), "--folder", str(old), "--prefer", str(new / "arch"),
                  "--prefer-prefix", "A", "--no-text", "--plan", str(plan_path)])
    assert rc == 0
    d = json.loads(plan_path.read_text(encoding="utf-8"))
    by = {p["sheet"]: p for p in d["plan"]}
    assert os.path.basename(by["A-101"]["file"]) == "A-101 PLAN.pdf"            # preferred folder first
    assert by["M-101"]["bookmark"] == "M-101 MECH PLAN REV"                     # newest wins
    assert by["S-001"]["kind"] == "page" and by["S-001"]["bookmark"] == "S-001 NOTES"
    assert by["S-002"]["how"] == "position" and by["S-002"]["title_from"] == "drawing list"
    assert by["S-002"]["bookmark"] == "S-002 LIST S-002"
    assert [m["sheet"] for m in d["missing"]] == ["FS1.0", "P-900.00", "TA-101M", "C-100"]

    out = tmp_path / "Set.pdf"
    assert cs_main_plan(plan_path, out) == 0
    r = pypdf.PdfReader(str(out))
    assert [o.title for o in r.outline] == ["A-101 PLAN", "M-101 MECH PLAN REV", "S-001 NOTES", "S-002 LIST S-002", "S-003 PLAN"]
    text = capsys.readouterr().out
    assert "VERIFY    pages 5, bookmarks 5, plan 5, OK" in text
    assert "MISSING   FS1.0" in text
    assert cs_main_plan(plan_path, out) == 4                                    # never overwrite

    openpyxl = pytest.importorskip("openpyxl")
    chart = tmp_path / "chart.xlsx"
    assert sc.main([str(plan_path), str(chart), "--pdf-name", "Set.pdf", "--base", str(tmp_path)]) == 0
    ws = openpyxl.load_workbook(chart)["Sheet Sources"]
    status = [ws.cell(r, 5).value for r in range(6, 6 + len(LIST2))]
    assert status == ["Included", "Included", "MISSING", "MISSING", "MISSING", "Included", "Included", "Included", "MISSING"]
    assert ws.cell(6, 9).value == "NO - check"                                  # "PLAN" vs "List A-101"
    assert sc.main([str(plan_path), str(chart)]) == 4


def cs_main_plan(plan_path, out):
    return cs.main(["--plan", str(plan_path), str(out)])


def test_sheet_list_all_rows_with_group():
    rows = [("DISC", "NUMBER", "NAME"),
            (None, "T-001", "Title"),
            ("GENERAL", "G-001", "Notes"),
            (None, "G-002 ", "Codes"),
            ("ARCH", None, None),
            (None, "A-101", "Plan")]
    got = rsl.extract(rows, number_col=1, title_col=2, mark_col=None, header_rows=1, group_col=0)
    assert [(g["sheet"], g["group"]) for g in got] == [("T-001", ""), ("G-001", "GENERAL"), ("G-002", "GENERAL"), ("A-101", "ARCH")]


def test_compiled_pdf_loses_to_sources_in_its_own_folder(tmp_path):
    issue, other = tmp_path / "issue", tmp_path / "other"
    (issue / "arch").mkdir(parents=True)
    other.mkdir()
    make_pdf(issue / "arch" / "A-101 PLAN.pdf", mtime=1_000_000)
    make_combined(issue / "Whole Set.pdf", ["A-101 PLAN (COMPILED)", "M-101 MECH"], mtime=9_000_000)  # compiled later
    make_pdf(other / "M-101 MECH OLD.pdf", mtime=1_000_000)
    sheets = [{"sheet": "A-101", "title": "Plan"}, {"sheet": "M-101", "title": "Mech"}]
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps(sheets), encoding="utf-8")
    pj = tmp_path / "p.json"
    assert fs.main([str(sj), "--folder", str(issue), "--folder", str(other), "--no-text", "--plan", str(pj)]) == 0
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert by["A-101"]["kind"] == "single"                    # same folder tree: the single wins
    assert by["M-101"]["kind"] == "page"                      # other tree: newest wins
    assert fs.inside(str(issue / "arch"), str(issue)) and not fs.inside(str(other), str(issue))


def test_non_ascii_file_name_with_cp1252_console(tmp_path):
    """A file name with characters outside the Windows console code page must not crash the summary."""
    import subprocess
    src = tmp_path / "src"
    src.mkdir()
    make_combined(src / ("Lighting " + chr(0x2013) + " Set " + chr(0xFFFD) + ".pdf"), ["A-101 PLAN", "A-102 PLAN"])
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps([{"sheet": "A-101", "title": "Plan"}, {"sheet": "A-102", "title": "Plan 2"}]), encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    script = os.path.join(HERE, "..", "scripts", "find_sources.py")
    r = subprocess.run([sys.executable, script, str(sj), "--folder", str(src), "--no-text", "--plan", str(tmp_path / "p.json")],
                       capture_output=True, env=env)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert b"FOUND     2" in r.stdout


# ---- round 4: multi-block lists, title-block numbers, cache, prefer for all, notes, compress -----

def make_text_pdf(path, big, small="", mtime=None, repeat=1):
    """One 36x24 sheet with `big` in large type in the title block corner (bottom right)."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    page = w.add_blank_page(width=72 * 36, height=72 * 24)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})})
    ops = "BT /F1 36 Tf 2300 60 Td (%s) Tj ET " % big
    if small:
        ops += "BT /F1 8 Tf 2300 30 Td (%s) Tj ET " % small
    ops += "BT /F1 8 Tf 100 1600 Td (GENERAL NOTES TEXT LINE) Tj ET " * (repeat - 1)
    st = DecodedStreamObject()
    st.set_data(ops.encode("latin-1"))
    page[NameObject("/Contents")] = w._add_object(st)
    with open(path, "wb") as fh:
        w.write(fh)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


TWO_BLOCKS = [
    ("", "NUMBER", "NAME", None, None, None, None, None, "NUMBER", "NAME"),
    ("", "GENERAL", None, None, None, None, None, None, "ARCHITECTURAL", None),
    ("", "G-001", "Cover", None, None, None, None, None, "A-101", "Plan 1"),
    ("", "G-002", "Notes", None, None, None, None, None, "A-102", "Plan 2"),
    ("", "ZONING", None, None, None, None, None, None, None, None),
    ("", "Z-001", "Zoning", None, None, None, None, None, "A-201", "Elevations"),
]


def test_sheet_list_two_blocks_and_group_headers():
    headers = {}
    blocks = [(1, 2, None), (8, 9, None)]
    got = rsl.extract_blocks(TWO_BLOCKS, blocks, header_rows=1, headers=headers)
    assert [(g["sheet"], g["group"], g["block"]) for g in got] == [
        ("G-001", "GENERAL", 1), ("G-002", "GENERAL", 1), ("Z-001", "ZONING", 1),
        ("A-101", "ARCHITECTURAL", 2), ("A-102", "ARCHITECTURAL", 2), ("A-201", "ARCHITECTURAL", 2)]
    assert headers == {1: [(2, "GENERAL"), (5, "ZONING")], 2: [(2, "ARCHITECTURAL")]}
    assert rsl.parse_block("i:j") == (8, 9, None) and rsl.parse_block("B:C:M") == (1, 2, 12)
    assert rsl.sheet_columns(TWO_BLOCKS, header_rows=1) == [1, 8]


TICK_BLOCKS = [
    ("", "NUMBER", "NAME", "ISSUE 1", "ISSUE 2", "ISSUE 3", None, None,
     "NUMBER", "NAME", "ISSUE 1", "ISSUE 2", "ISSUE 3"),
    ("", "G-001", "Cover", None, "X", None, None, None, "A-101", "Plan 1", None, None, "X"),
    ("", "G-002", "Notes", None, None, None, None, None, "A-102", "Plan 2", None, None, None),
    ("", "G-003", "Index", "X", None, "X", None, None, "A-103", "Elevations", "X", "X", None),
    ("", None, "Orphan Plan", "X", None, None, None, None, None, None, None, None, None),
]


def test_sheet_list_tick_cols_two_blocks(tmp_path, capsys):
    # One tick column per issue date, in two side-by-side blocks: a sheet goes in when
    # any tick column of its block is not empty, in list order (issue #300).
    problems = {}
    blocks = [(1, 2, None), (8, 9, None)]
    got = rsl.extract_blocks(TICK_BLOCKS, blocks, header_rows=1, problems=problems,
                             tick_cols_list=[[3, 4, 5], [10, 11, 12]])
    assert [(g["sheet"], g["ticks"], g["block"]) for g in got] == [
        ("G-001", ["E"], 1), ("G-003", ["D", "F"], 1),
        ("A-101", ["M"], 2), ("A-103", ["K", "L"], 2)]
    assert problems[1] == [("ORPHAN TITLE", 5, "Orphan Plan")] and problems[2] == []
    assert rsl.parse_tick_cols("e, F,g") == [4, 5, 6]
    # End to end through the CLI, with one --tick-cols per --block.
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    for r in TICK_BLOCKS:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "SET", "--block", "B:C", "--block", "I:J",
                     "--tick-cols", "D,E,F", "--tick-cols", "K,L,M",
                     "--header-rows", "1", "--debug", "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert "TICKS  G-003  D,F" in text and "ORPHAN TITLE  5 Orphan Plan" in text
    assert [s["sheet"] for s in json.loads(out.read_text(encoding="utf-8"))] == [
        "G-001", "G-003", "A-101", "A-103"]
    # One --tick-cols for two blocks, and --tick-cols with --mark-col, are bad arguments.
    assert rsl.main([str(p), "--tab", "SET", "--block", "B:C", "--block", "I:J",
                     "--tick-cols", "D,E,F", "--header-rows", "1", "--json", str(out)]) == 2
    assert rsl.main([str(p), "--tab", "SET", "--number-col", "B", "--title-col", "C",
                     "--mark-col", "D", "--tick-cols", "D,E,F",
                     "--header-rows", "1", "--json", str(out)]) == 2


@pytest.mark.parametrize("text,ok", [("A-101", True), ("FS1.0", True), ("TA-101M", True), ("A101", True),
                                     ("P-900.00", True), ("GENERAL", False), ("T Series", False), ("ZONING", False)])
def test_looks_like_sheet(text, ok):
    assert rsl.looks_like_sheet(text) is ok


def test_sheet_list_blocks_from_xlsx(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    for r in TWO_BLOCKS:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    assert rsl.main([str(p), "--columns", "--header-rows", "1"]) == 0
    assert "HINT  sheet numbers in columns B, I" in capsys.readouterr().out
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "SET", "--block", "B:C", "--block", "I:J", "--all-rows",
                     "--header-rows", "1", "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert "GROUP HEADER  2 GENERAL" in text and "GROUP HEADER  2 ARCHITECTURAL" in text
    got = json.loads(out.read_text(encoding="utf-8"))
    assert [s["sheet"] for s in got] == ["G-001", "G-002", "Z-001", "A-101", "A-102", "A-201"]


def test_orphan_title_and_number_are_reported():
    # Title and mark on row N, the sheet number alone on row N+1: neither row may drop
    # in silence (the user found the sheet only after the PDF compare said it was missing).
    rows = [("NUMBER", "NAME", "CD"),
            ("A-101", "Plan", "X"),
            (None, "Equipment Plan", "X"),
            ("A-102", None, None),
            ("A-103", "Roof Plan", "X")]
    problems = []
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=2, header_rows=1, problems=problems)
    assert [g["sheet"] for g in got] == ["A-101", "A-103"]
    assert problems == [("ORPHAN TITLE", 3, "Equipment Plan"), ("ORPHAN NUMBER", 4, "A-102")]
    # Same pair with --all-rows: the number row goes in, but both rows still print.
    problems = []
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=None, header_rows=1, problems=problems)
    assert [g["sheet"] for g in got] == ["A-101", "A-102", "A-103"]
    assert problems == [("ORPHAN TITLE", 3, "Equipment Plan"), ("ORPHAN NUMBER", 4, "A-102")]
    # A title with no mark is not an orphan, and a title-less marked sheet is not one either.
    problems = []
    rows = [("A-101", None, "X"), (None, "Note only", None)]
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=2, header_rows=0, problems=problems)
    assert [g["sheet"] for g in got] == ["A-101"] and problems == []


def test_total_and_formula_rows_are_not_sheets(tmp_path, capsys):
    rows = [("A-101", "Plan", "X"),
            ("XX1.0", "Equipment", "X"),
            ("TOTAL", None, "=COUNTA(A1:A2)"),
            ("=COUNTA(A1:A2)", None, None)]
    problems = []
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=2, header_rows=0, problems=problems)
    assert [g["sheet"] for g in got] == ["A-101", "XX1.0"]
    assert problems == [("TOTAL ROW", 3, "TOTAL"), ("FORMULA ROW", 4, "=COUNTA(A1:A2)")]
    # A real sheet wins over both guards: a TOTAL title and a tick formula in the mark cell.
    rows = [("A-104", "Total Demolition Plan", "X"), ("A-105", "Plan", '=IF(B1="","X","")')]
    problems = []
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=2, header_rows=0, problems=problems)
    assert [g["sheet"] for g in got] == ["A-104", "A-105"] and problems == []
    # With --all-rows the TOTAL row is not a group header either: the group stays GENERAL.
    rows = [("GENERAL", None, None), ("A-101", "Plan", None), ("TOTAL", None, "=COUNTA(A2:A2)"),
            ("A-102", "Roof", None)]
    headers, problems = [], []
    got = rsl.extract(rows, number_col=0, title_col=1, mark_col=None, header_rows=0,
                      headers=headers, problems=problems)
    assert [(g["sheet"], g["group"]) for g in got] == [("A-101", "GENERAL"), ("A-102", "GENERAL")]
    assert headers == [(1, "GENERAL")] and problems == [("TOTAL ROW", 3, "TOTAL")]
    # End to end: a real TOTAL + COUNTA row under the list. data_only reads the formula as
    # its cached value (or None), so the script must still skip the row and say so.
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    for r in [("NUMBER", "NAME", "CD"), ("A-101", "Plan", "X"), (None, "Equipment Plan", "X"),
              ("A-102", None, None), ("TOTAL", None, "=COUNTA(A2:A4)")]:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "SET", "--number-col", "A", "--title-col", "B",
                     "--mark-col", "C", "--header-rows", "1", "--json", str(out)]) == 0
    text = capsys.readouterr().out
    assert [s["sheet"] for s in json.loads(out.read_text(encoding="utf-8"))] == ["A-101"]
    assert "ORPHAN TITLE  3 Equipment Plan" in text
    assert "ORPHAN NUMBER  4 A-102" in text
    assert "TOTAL ROW  5 TOTAL" in text


def test_dot_number_in_list_matches_dash_in_file_name(tmp_path, capsys):
    assert rsl.looks_like_sheet("XX1.0")
    assert cs.parse_name("XX1-0 EQUIPMENT.pdf") == ("XX1-0", "EQUIPMENT")
    assert cs.parse_name("XX1.0 EQUIPMENT.pdf") == ("XX1.0", "EQUIPMENT")
    sheets = [{"sheet": "XX1.0", "title": "Equipment"}, {"sheet": "A-101", "title": "Plan"}]
    files = {"XX1-0": [(2_000_000, "XX1-0 EQUIPMENT.pdf", "EQUIPMENT")],
             "A-101": [(1_000_000, "A-101 PLAN.pdf", "PLAN")]}
    plan, missing, dups, excluded = cs.build_plan(sheets, files)
    assert missing == [] and excluded == []
    assert plan[0]["sheet"] == "XX1.0" and plan[0]["bookmark"] == "XX1.0 EQUIPMENT"
    assert plan[0]["number_in_source"] == "XX1-0"
    # End to end in one-folder mode: no MISSING, no NOT LISTED, one NUMBER FORMAT DIFFERS.
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "XX1-0 EQUIPMENT.pdf")
    make_pdf(src / "A-101 PLAN.pdf")
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps(sheets), encoding="utf-8")
    assert cs.main([str(src), str(sj), str(tmp_path / "set.pdf"), "--dry"]) == 0
    text = capsys.readouterr().out
    assert "NUMBER FORMAT DIFFERS  XX1.0: source says XX1-0" in text
    assert "MISSING" not in text and "NOT LISTED" not in text


def cand(path, mtime, title="T"):
    return {"kind": "single", "file": path, "page": 0, "title": title, "mtime": mtime, "how": "file name"}


def test_renumber_by_title_block_pure():
    single = {"X-221": [cand("d/X-221 - DETAIL-B.pdf", 1, "DETAIL-B"), cand("d/X-221 - DETAIL-C.pdf", 2, "DETAIL-C"),
                        cand("d/X-221 - DETAIL-D.pdf", 3, "DETAIL-D")],
              "Y-100": [cand("d/Y-100 PLAN.pdf", 1, "PLAN"), cand("d/Y-100 PLAN REV.pdf", 2, "PLAN REV")],
              "Z-100": [cand("d/Z-100 A.pdf", 1, "A"), cand("d/Z-100 B.pdf", 2, "B")]}
    assert sorted(fs.same_number_groups(single)) == sorted(c["file"] for v in single.values() for c in v)
    tb = {"d/X-221 - DETAIL-B.pdf": "X-221", "d/X-221 - DETAIL-C.pdf": "X-222", "d/X-221 - DETAIL-D.pdf": "X-223",
          "d/Y-100 PLAN.pdf": "Y-100", "d/Y-100 PLAN REV.pdf": "Y-100", "d/Z-100 A.pdf": None, "d/Z-100 B.pdf": "Z-100"}
    out, moved, check = fs.renumber_by_title_block(single, tb)
    assert [c["file"] for c in out["X-222"]] == ["d/X-221 - DETAIL-C.pdf"]
    assert out["X-223"][0]["note"] == "file name says X-221, title block says X-223"
    assert len(out["X-221"]) == 1 and len(out["Y-100"]) == 2
    assert ("d/X-221 - DETAIL-D.pdf", "X-221", "X-223") in moved
    assert check == [("Z-100", ["d/Z-100 A.pdf", "d/Z-100 B.pdf"])]


def test_same_number_groups_skips_plain_versions_in_other_folders():
    single = {"A-101": [cand(os.path.join("issue1", "A-101 PLAN.pdf"), 1, "PLAN"),
                        cand(os.path.join("issue2", "A-101 PLAN.pdf"), 2, "PLAN")]}
    assert fs.same_number_groups(single) == []


def write_sheets(tmp_path, nums):
    sj = tmp_path / "sheets.json"
    sj.write_text(json.dumps([{"sheet": n, "title": "List " + n} for n in nums]), encoding="utf-8")
    return sj


def test_find_sources_number_from_title_block(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    make_text_pdf(src / "X-221 - DETAIL-B.pdf", "X-221", mtime=1_000_000)
    make_text_pdf(src / "X-221 - DETAIL-C.pdf", "X-222", small="X-221", mtime=1_000_030)
    make_text_pdf(src / "X-221 - DETAIL-D.pdf", "X-223", mtime=1_000_060)
    make_text_pdf(src / "Y-100 PLAN.pdf", "Y-100", mtime=1_000_000)          # two real versions
    make_text_pdf(src / "Y-100 PLAN REV.pdf", "Y-100", mtime=2_000_000)
    sj = write_sheets(tmp_path, ["X-221", "X-222", "X-223", "Y-100"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    d = json.loads(pj.read_text(encoding="utf-8"))
    by = {p["sheet"]: p for p in d["plan"]}
    assert d["missing"] == []
    assert os.path.basename(by["X-221"]["file"]) == "X-221 - DETAIL-B.pdf"
    assert os.path.basename(by["X-222"]["file"]) == "X-221 - DETAIL-C.pdf"
    assert by["X-222"]["bookmark"] == "X-222 DETAIL-C"
    assert by["X-223"]["note"] == "file name says X-221, title block says X-223"
    assert os.path.basename(by["Y-100"]["file"]) == "Y-100 PLAN REV.pdf"    # newest still wins
    text = capsys.readouterr().out
    assert "NUMBER FROM TITLE BLOCK  X-221 - DETAIL-D.pdf -> X-223 (file name says X-221)" in text
    assert "SAME NUMBER, CHECK" not in text
    # Second run reads nothing again: everything comes from the cache next to the plan.
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    assert "CACHE     5 files reused, 0 read" in capsys.readouterr().out
    assert json.loads(pj.read_text(encoding="utf-8"))["plan"] == d["plan"]


def test_find_sources_same_number_unreadable_title_block(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "X-221 - DETAIL-B.pdf", mtime=1_000_000)               # blank: nothing to read
    make_pdf(src / "X-221 - DETAIL-C.pdf", mtime=1_000_060)
    sj = write_sheets(tmp_path, ["X-221"])
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--no-cache", "--plan", str(tmp_path / "p.json")]) == 0
    text = capsys.readouterr().out
    assert "SAME NUMBER, CHECK  X-221" in text or "pdfplumber missing" in text


def test_cache_is_reused_and_refreshed_on_change(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_combined(src / "Set.pdf", ["A-101 PLAN", "A-102 PLAN 2"], mtime=1_000_000)
    make_pdf(src / "A-103 PLAN 3.pdf", mtime=1_000_000)
    sj = write_sheets(tmp_path, ["A-101", "A-102", "A-103"])
    pj, cache = tmp_path / "plan.json", tmp_path / "c.json"
    args = [str(sj), "--folder", str(src), "--no-text", "--cache", str(cache), "--plan", str(pj)]
    assert fs.main(args) == 0
    assert "CACHE     0 files reused, 2 read" in capsys.readouterr().out
    assert fs.main(args) == 0
    assert "CACHE     2 files reused, 0 read" in capsys.readouterr().out
    make_combined(src / "Set.pdf", ["A-101 PLAN", "A-102 PLAN 2 REV"], mtime=2_000_000)   # changed file
    assert fs.main(args) == 0
    assert "CACHE     1 files reused, 1 read" in capsys.readouterr().out
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert by["A-102"]["bookmark"] == "A-102 PLAN 2 REV"


def test_max_mb_leaves_big_files_unopened(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_combined(src / "Spec Book.pdf", ["A-101 PLAN", "A-102 PLAN"])
    sj = write_sheets(tmp_path, ["A-101", "A-102"])
    pj = tmp_path / "p.json"
    assert fs.main([str(sj), "--folder", str(src), "--no-text", "--no-cache", "--max-mb", "0.0001", "--plan", str(pj)]) == 0
    d = json.loads(pj.read_text(encoding="utf-8"))
    assert d["plan"] == [] and len(d["too_big"]) == 1
    assert "NOT READ (over 0.0001 MB)" in capsys.readouterr().out


def inside_dir(f, d):
    return fs.inside(os.path.dirname(f), str(d))


def test_prefer_all_prefixes_and_subfolders(tmp_path):
    main, old = tmp_path / "main", tmp_path / "old"
    (main / "arch").mkdir(parents=True)
    (main / "mep").mkdir()
    old.mkdir()
    make_pdf(main / "arch" / "A-101 PLAN.pdf", mtime=1_000_000)
    make_pdf(main / "mep" / "M-101 MECH.pdf", mtime=1_000_000)
    make_pdf(old / "A-101 PLAN.pdf", mtime=5_000_000)
    make_pdf(old / "M-101 MECH.pdf", mtime=5_000_000)
    make_pdf(old / "T-001 TITLE.pdf", mtime=5_000_000)
    sj = write_sheets(tmp_path, ["T-001", "A-101", "M-101"])

    def run(*extra):
        pj = tmp_path / "p.json"
        assert fs.main([str(sj), "--folder", str(main), "--folder", str(old), "--prefer", str(main),
                        "--no-text", "--no-cache", "--plan", str(pj)] + list(extra)) == 0
        return json.loads(pj.read_text(encoding="utf-8"))

    star, listed, none = run("--prefer-prefix", "*"), run("--prefer-prefix", "T,A,M"), run()
    assert star["plan"] == listed["plan"] == none["plan"]
    by = {p["sheet"]: p for p in star["plan"]}
    assert inside_dir(by["A-101"]["file"], main) and inside_dir(by["M-101"]["file"], main)
    assert inside_dir(by["T-001"]["file"], old)                    # not in main: newest elsewhere
    assert star["prefer_prefix"] == ["*"]
    assert fs.parse_prefixes("a, g") == {"A", "G"} and fs.parse_prefixes("*") is None and fs.parse_prefixes("") is None


def test_source_chart_notes(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    main, old = tmp_path / "main", tmp_path / "old"
    main.mkdir()
    old.mkdir()
    make_pdf(main / "A-101 PLAN.pdf", mtime=1_000_000)
    make_pdf(old / "A-120 DETAILS.pdf", mtime=1_000_000)
    sj = write_sheets(tmp_path, ["A-101", "A-120", "A-130"])
    pj = tmp_path / "p.json"
    assert fs.main([str(sj), "--folder", str(main), "--folder", str(old), "--prefer", str(main),
                    "--no-text", "--no-cache", "--plan", str(pj)]) == 0
    notes = tmp_path / "notes.json"
    notes.write_text(json.dumps({"A-130": "waiting for consultant"}), encoding="utf-8")
    chart = tmp_path / "chart.xlsx"
    assert sc.main([str(pj), str(chart), "--base", str(tmp_path), "--note", "A-120=older copy",
                    "--notes", str(notes), "--note", "Q-999=not listed"]) == 0
    text = capsys.readouterr().out
    assert "NOTE NOT USED  Q-999" in text and "notes 2" in text
    ws = openpyxl.load_workbook(chart)["Sheet Sources"]
    assert ws.cell(5, 17).value == "Note"
    col = {ws.cell(r, 3).value: ws.cell(r, 17).value for r in range(6, 9)}
    assert col["A-101"] is None
    assert col["A-120"] == "Not in the preferred folder; taken from old; older copy"
    assert col["A-130"] == "waiting for consultant"
    assert sc.parse_notes(["a-1=x = y"]) == {"A-1": "x = y"}
    with pytest.raises(ValueError):
        sc.parse_notes(["no equals sign"])


def test_compile_one_folder_title_block_with_fake_reader():
    files = {"X-221": [(3, "X-221 - D.pdf", "D", 0), (2, "X-221 - C.pdf", "C", 0), (1, "X-221 - B.pdf", "B", 0)]}
    says = {"X-221 - B.pdf": "X-221", "X-221 - C.pdf": "X-222", "X-221 - D.pdf": "X-223"}
    out, moved, check, note = cs.check_same_number(files, {"X-221", "X-222", "X-223"}, ["src"],
                                                   reader=lambda p, w: says[os.path.basename(p)])
    assert note is None and check == []
    sheets = [{"sheet": s, "title": ""} for s in ("X-221", "X-222", "X-223")]
    plan, missing, dups, excluded = cs.build_plan(sheets, out)
    assert [p["bookmark"] for p in plan] == ["X-221 B", "X-222 C", "X-223 D"]
    assert missing == [] and dups == [] and excluded == []
    assert plan[1]["note"] == "file name says X-221, title block says X-222"
    _, _, check, _ = cs.check_same_number(files, {"X-221"}, ["src"], reader=lambda p, w: None)
    assert check == [("X-221", ["X-221 - D.pdf", "X-221 - C.pdf", "X-221 - B.pdf"])]


def test_compile_one_folder_title_block_real_pdfs(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    make_text_pdf(src / "X-221 - DETAIL-B.pdf", "X-221", mtime=1_000_000)
    make_text_pdf(src / "X-221 - DETAIL-C.pdf", "X-222", mtime=1_000_030)
    make_text_pdf(src / "X-221 - DETAIL-D.pdf", "X-223", mtime=1_000_060)
    sj = write_sheets(tmp_path, ["X-221", "X-222", "X-223"])
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out)]) == 0
    assert [o.title for o in pypdf.PdfReader(str(out)).outline] == ["X-221 DETAIL-B", "X-222 DETAIL-C", "X-223 DETAIL-D"]
    text = capsys.readouterr().out
    assert "NUMBER FROM TITLE BLOCK  X-221 - DETAIL-C.pdf -> X-222" in text
    assert "MISSING" not in text and "NEWEST" not in text


def test_compress_makes_smaller_and_verifies(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    for n in ("A-101", "A-102"):
        make_text_pdf(src / ("%s PLAN.pdf" % n), n, repeat=400)
    sj = write_sheets(tmp_path, ["A-101", "A-102"])
    plain, small = tmp_path / "plain.pdf", tmp_path / "small.pdf"
    assert cs.main([str(src), str(sj), str(plain), "--no-title-block"]) == 0
    assert cs.main([str(src), str(sj), str(small), "--no-title-block", "--compress"]) == 0
    text = capsys.readouterr().out
    assert text.count("plan 2, OK") == 2 and "(compressed)" in text
    assert small.stat().st_size < plain.stat().st_size / 2
    assert [o.title for o in pypdf.PdfReader(str(small)).outline] == ["A-101 PLAN", "A-102 PLAN"]
