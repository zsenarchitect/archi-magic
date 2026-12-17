"""Tests for issues #313 (bookmark vs title block), #314 (source column, plan file),
#315 (edit a built PDF) and #316 (compare with the list, add folders to a plan).
All PDFs are synthetic and made in the test."""
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import compile_set as cs  # noqa: E402
import find_sources as fs  # noqa: E402
import read_sheet_list as rsl  # noqa: E402

pypdf = pytest.importorskip("pypdf")


def make_pages_pdf(path, pages, bookmarks=(), mtime=None):
    """pages: one list of (text, size, x, y) per page (36x24 in sheet, y from the bottom).
    bookmarks: (title, page index) in outline order."""
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = pypdf.PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    fref = w._add_object(font)
    for texts in pages:
        page = w.add_blank_page(width=72 * 36, height=72 * 24)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): fref})})
        ops = "".join("BT /F1 %g Tf %g %g Td (%s) Tj ET " % (size, x, y, text) for text, size, x, y in texts)
        st = DecodedStreamObject()
        st.set_data(ops.encode("latin-1"))
        page[NameObject("/Contents")] = w._add_object(st)
    for title, pg in bookmarks:
        w.add_outline_item(title=title, page_number=pg)
    with open(path, "wb") as fh:
        w.write(fh)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def tb(sheet, label=True):
    """A title block: an optional small "SHEET NO." label above the sheet number."""
    out = [(sheet, 30, 2300, 60)]
    if label:
        out.append(("SHEET NO.", 8, 2300, 110))
    return out


def write_sheets(tmp_path, nums, name="sheets.json", **extra):
    sj = tmp_path / name
    sj.write_text(json.dumps([dict({"sheet": n, "title": "List " + n}, **extra.get(n, {})) for n in nums]),
                  encoding="utf-8")
    return sj


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- #313 bookmark vs title block ----------------------------------------------------------

def shifted_set(path):
    """E-101..E-105. From the third page on, the bookmarks are shifted by one page."""
    make_pages_pdf(path, [tb("E-101"), tb("E-102"), tb("E-103"), tb("E-104"), tb("E-105")],
                   [("E-101 POWER 1", 0), ("E-102 POWER 2", 1), ("E-103 LIGHTING", 2),
                    ("E-104 FIRE ALARM", 2), ("E-105 RISER", 3)], mtime=1_000_000)


def test_shifted_bookmarks_title_block_wins(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    shifted_set(src / "Elec Set.pdf")
    sj = write_sheets(tmp_path, ["E-101", "E-102", "E-103", "E-104", "E-105"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    text = capsys.readouterr().out
    assert "BOOKMARK MISMATCH  Elec Set.pdf p4: bookmark E-105, title block E-104" in text
    assert "BOOKMARK MISMATCH  Elec Set.pdf p3: bookmark E-104, title block E-103" in text   # the extra bookmark
    assert "PAGE WITH TWO BOOKMARKS  Elec Set.pdf p3: E-103, E-104" in text
    assert "BOOKMARK WITHOUT PAGE" not in text
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert [by[s]["page"] for s in ("E-101", "E-102", "E-103", "E-104", "E-105")] == [0, 1, 2, 3, 4]
    assert by["E-104"]["bookmark"] == "E-104 FIRE ALARM"          # title of the bookmark that names E-104
    assert by["E-105"]["bookmark"] == "E-105 RISER"
    assert by["E-104"]["how"] == "title block"

    # --trust bookmark keeps the old behavior, but still reports the mismatch.
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--trust", "bookmark", "--plan", str(pj)]) == 0
    text = capsys.readouterr().out
    assert "BOOKMARK MISMATCH  Elec Set.pdf p4: bookmark E-105, title block E-104" in text
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert by["E-105"]["page"] == 3


def test_one_page_shift_prints_mismatch_for_every_shifted_page(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    # One bookmark per page. From E-203 on, each bookmark points one page too far.
    make_pages_pdf(src / "Set.pdf", [tb("E-201"), tb("E-202"), tb("E-203"), tb("E-204"), tb("E-205")],
                   [("E-201 A", 0), ("E-202 B", 1), ("E-203 C", 3), ("E-204 D", 4)])
    sj = write_sheets(tmp_path, ["E-201", "E-202", "E-203", "E-204", "E-205"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    text = capsys.readouterr().out
    assert [l for l in text.splitlines() if l.startswith("BOOKMARK MISMATCH")] == [
        "BOOKMARK MISMATCH  Set.pdf p4: bookmark E-203, title block E-204",
        "BOOKMARK MISMATCH  Set.pdf p5: bookmark E-204, title block E-205"]
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert [by[s]["page"] for s in ("E-201", "E-202", "E-203", "E-204", "E-205")] == [0, 1, 2, 3, 4]
    assert [by[s]["bookmark"] for s in ("E-203", "E-204", "E-205")] == ["E-203 C", "E-204 D", "E-205 LIST E-205"]


def test_bookmark_without_page(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    make_pages_pdf(src / "Set.pdf", [tb("A-101"), tb("A-102"), tb("A-104")],
                   [("A-101 PLAN 1", 0), ("A-102 PLAN 2", 1), ("A-103 PLAN 3", 1), ("A-104 PLAN 4", 2)])
    sj = write_sheets(tmp_path, ["A-101", "A-102", "A-103", "A-104"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    text = capsys.readouterr().out
    assert "BOOKMARK WITHOUT PAGE  Set.pdf: A-103" in text
    assert "MISSING   A-103" in text


@pytest.mark.parametrize("tokens,expected", [
    # key plan number bigger than the sheet number, but the label points at the sheet number
    ([["A-102", 60, 1800, 1268], ["A-101", 30, 2300, 1647], ["SHEET", 8, 2300, 1610, "label"]], ("A-101", True)),
    # no label, two listed numbers: biggest wins, but not sure
    ([["A-102", 60, 1800, 1268], ["A-101", 30, 2300, 1647]], ("A-102", False)),
    # one listed number: sure
    ([["A-101", 30, 2300, 1647]], ("A-101", True)),
    # old cache format (text, size) still works
    ([["A-101", 30]], ("A-101", True)),
    ([], (None, False)),
])
def test_pick_title_block_ex(tokens, expected):
    want = {fs.norm(s): s for s in ("A-101", "A-102")}
    assert fs.pick_title_block_ex(tokens, want) == expected


def test_key_plan_number_is_not_read_as_sheet(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    key_plan = ("A-102", 60, 1800, 400)
    make_pages_pdf(src / "Set.pdf", [tb("A-101") + [key_plan], tb("A-102"), [("A-103", 50, 2300, 60), ("A-101", 30, 1800, 400)]])
    sj = write_sheets(tmp_path, ["A-101", "A-102", "A-103"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    text = capsys.readouterr().out
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert by["A-101"]["page"] == 0 and by["A-102"]["page"] == 1
    assert by["A-103"]["page"] == 2 and by["A-103"]["check"] is True
    assert "READ BY TITLE BLOCK (CHECK) A-103  Set.pdf p3" in text   # no label, two numbers: a guess, flagged
    assert "(CHECK) A-101" not in text and "(CHECK) A-102" not in text


def test_unused_pages_and_count(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    make_pages_pdf(src / "Set.pdf", [tb("A-101"), tb("A-102"), tb("Z-999")],
                   [("A-101 PLAN 1", 0), ("A-102 PLAN 2", 1)])
    sj = write_sheets(tmp_path, ["A-101", "A-102"])
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(tmp_path / "p.json")]) == 0
    text = capsys.readouterr().out
    assert "COMBINED  Set.pdf: 3 pages, 2 used, 0 from other sources, 1 unused" in text
    assert "UNUSED    Set.pdf p3 Z-999" in text


def test_old_cache_entries_are_read_again(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_pages_pdf(src / "Set.pdf", [tb("A-101"), tb("A-102")], [("A-101 PLAN 1", 0), ("A-102 PLAN 2", 1)])
    sj = write_sheets(tmp_path, ["A-101", "A-102"])
    pj, cache = tmp_path / "p.json", tmp_path / "c.json"
    key = fs.Cache.key(str(src / "Set.pdf"))
    cache.write_text(json.dumps({key: {"pages": 2, "outline": [["A-101 OLD", 0], ["A-102 OLD", 1]]}}), encoding="utf-8")
    assert fs.main([str(sj), "--folder", str(src), "--no-text", "--cache", str(cache), "--plan", str(pj)]) == 0
    assert "CACHE     0 files reused, 1 read" in capsys.readouterr().out
    by = {p["sheet"]: p for p in json.loads(pj.read_text(encoding="utf-8"))["plan"]}
    assert by["A-101"]["bookmark"] == "A-101 PLAN 1"


# ---- #314 source from the drawing list -----------------------------------------------------

def test_read_sheet_list_source_column(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    for r in [("NUMBER", "NAME", "SOURCE"), ("X-101", "Plan", "CD #1"), ("X-102", "Plan 2", None)]:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "SET", "--number-col", "A", "--title-col", "B", "--all-rows",
                     "--header-rows", "1", "--source-col", "C", "--json", str(out)]) == 0
    got = json.loads(out.read_text(encoding="utf-8"))
    assert [(g["sheet"], g.get("source")) for g in got] == [("X-101", "CD #1"), ("X-102", "")]
    assert rsl.main([str(p), "--tab", "SET", "--block", "A:B", "--all-rows", "--source-col", "C",
                     "--json", str(out)]) == 2


def test_source_from_list(tmp_path, capsys):
    cd1, cd2 = tmp_path / "CD 1", tmp_path / "CD 2"
    cd1.mkdir()
    cd2.mkdir()
    from test_pdf_set_compile import make_pdf
    make_pdf(cd1 / "X-101 PLAN OLD.pdf", mtime=1_000_000)
    make_pdf(cd2 / "X-101 PLAN NEW.pdf", mtime=2_000_000)
    make_pdf(cd1 / "X-102 PLAN 2.pdf", mtime=1_000_000)
    make_pdf(cd2 / "X-103 PLAN 3.pdf", mtime=2_000_000)
    sj = write_sheets(tmp_path, ["X-101", "X-102", "X-103"],
                      **{"X-101": {"source": "CD #1"}, "X-102": {"source": "CD #2"}, "X-103": {"source": ""}})
    pj = tmp_path / "p.json"
    base = [str(sj), "--folder", str(cd1), "--folder", str(cd2), "--no-text", "--no-cache", "--plan", str(pj)]
    assert fs.main(base + ["--source-map", "CD #1=%s" % cd1, "--source-map", "cd #2=%s" % cd2]) == 0
    text = capsys.readouterr().out
    d = json.loads(pj.read_text(encoding="utf-8"))
    by = {p["sheet"]: p for p in d["plan"]}
    assert os.path.basename(by["X-101"]["file"]) == "X-101 PLAN OLD.pdf"     # named source, not newest
    assert by["X-101"]["source_from_list"] == "CD #1"
    assert "X-102" not in by and [m["sheet"] for m in d["missing"]] == ["X-102"]   # never from another folder
    assert "NOT IN NAMED SOURCE  X-102 (CD #2); found in: " in text and "X-102 PLAN 2.pdf" in text
    assert os.path.basename(by["X-103"]["file"]) == "X-103 PLAN 3.pdf"      # no source: normal rules
    assert "SOURCE FROM LIST  CD #1 -> " in text
    # A named source inside a folder that is normally skipped ("Archive") is still scanned.
    arch = cd1 / "Archive" / "CD 0"
    arch.mkdir(parents=True)
    make_pdf(arch / "X-102 PLAN 2 OLD.pdf", mtime=500_000)
    sj2 = write_sheets(tmp_path, ["X-102"], name="s2.json", **{"X-102": {"source": "CD #0"}})
    assert fs.main([str(sj2), "--folder", str(cd1), "--no-text", "--no-cache", "--plan", str(pj),
                    "--source-map", "CD #0=%s" % arch]) == 0
    d = json.loads(pj.read_text(encoding="utf-8"))
    assert [os.path.basename(p["file"]) for p in d["plan"]] == ["X-102 PLAN 2 OLD.pdf"]
    capsys.readouterr()
    # A source value with no --source-map entry stops the run.
    assert fs.main(base + ["--source-map", "CD #1=%s" % cd1]) == 2
    assert "SOURCE NOT MAPPED  CD #2" in capsys.readouterr().out


# ---- #315 edit a built PDF -----------------------------------------------------------------

def build_set(tmp_path, nums=("X-101", "X-102", "X-103", "X-104")):
    src = tmp_path / "src"
    src.mkdir()
    for n in nums:
        make_pages_pdf(src / ("%s PLAN.pdf" % n), [tb(n)], mtime=1_000_000)
    sj = write_sheets(tmp_path, list(nums))
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out), "--no-title-block"]) == 0
    return out


def test_edit_remove_sheets_to_new_file(tmp_path, capsys):
    out = build_set(tmp_path)
    before, old_manifest = digest(out), cs.read_manifest(str(out))
    new = tmp_path / "Set edited.pdf"
    assert cs.main(["--edit", str(out), "--remove", "X-102", "--remove", "x-103", "--out", str(new)]) == 0
    text = capsys.readouterr().out
    assert "REMOVED   X-102  p2" in text and "REMOVED   X-103  p3" in text
    assert "VERIFY    pages 2, bookmarks 2" in text and "OK" in text
    r = pypdf.PdfReader(str(new))
    assert len(r.pages) == 2
    assert [o.title for o in r.outline] == ["X-101 PLAN", "X-104 PLAN"]
    assert cs.read_manifest(str(new)) == [old_manifest[0], old_manifest[3]]  # entries unchanged
    assert digest(out) == before                                             # original unchanged


def test_edit_not_in_pdf_writes_nothing(tmp_path, capsys):
    out = build_set(tmp_path)
    new = tmp_path / "Set edited.pdf"
    assert cs.main(["--edit", str(out), "--remove", "X-102", "--remove", "Q-999", "--out", str(new)]) == 8
    assert "NOT IN PDF  Q-999" in capsys.readouterr().out
    assert not new.exists()
    assert cs.main(["--edit", str(out), "--remove", "X-102"]) == 2           # no --out, no --overwrite


def test_edit_overwrite_keeps_backup_next_to_original(tmp_path, capsys):
    out = build_set(tmp_path)
    before = digest(out)
    assert cs.main(["--edit", str(out), "--remove", "X-104", "--overwrite"]) == 0
    backups = [p for p in tmp_path.iterdir() if p.name.startswith("Set.backup-") and p.suffix == ".pdf"]
    assert len(backups) == 1 and digest(backups[0]) == before
    assert len(pypdf.PdfReader(str(out)).pages) == 3
    assert "BACKUP    " in capsys.readouterr().out


def test_edit_without_manifest_checks_title_block(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    pdf = tmp_path / "Issued.pdf"
    # Not made by this skill: no manifest, and the bookmark of X-103 points at the X-102 page.
    make_pages_pdf(pdf, [tb("X-101"), tb("X-102"), tb("X-103")],
                   [("X-101 PLAN", 0), ("X-103 PLAN 3", 1), ("X-102 PLAN 2", 2)])
    new = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(pdf), "--remove", "X-103", "--out", str(new)]) == 8
    assert "BOOKMARK MISMATCH  Issued.pdf p2: bookmark X-103, title block X-102" in capsys.readouterr().out
    assert not new.exists()
    assert cs.main(["--edit", str(pdf), "--remove", "X-101", "--out", str(new)]) == 0
    r = pypdf.PdfReader(str(new))
    assert [o.title for o in r.outline] == ["X-103 PLAN 3", "X-102 PLAN 2"]
    assert cs.read_manifest(str(new)) == []                                   # no invented manifest


def test_edit_ignores_stale_manifest(tmp_path, capsys):
    out = build_set(tmp_path)
    w = pypdf.PdfWriter(clone_from=str(out))
    w.remove_page(0)                                  # edited elsewhere: manifest now says 4, file has 3
    w.add_metadata({"/SheetManifest": json.dumps(cs.read_manifest(str(out)))})
    stale = tmp_path / "stale.pdf"
    w.write(str(stale))
    new = tmp_path / "new.pdf"
    rc = cs.main(["--edit", str(stale), "--remove", "X-102", "--out", str(new), "--no-title-block"])
    text = capsys.readouterr().out
    assert "MANIFEST NOT USED" in text
    assert rc == 0 and len(pypdf.PdfReader(str(new)).pages) == 2


# ---- #316 compare with the list, add folders to a plan ------------------------------------

def test_check_list_prints_missing_and_extra_only(tmp_path, capsys):
    out = build_set(tmp_path, ("X-101", "X-102", "X-103"))
    sj = write_sheets(tmp_path, ["X-101", "X-102", "X-105"], name="list2.json")
    st = out.stat()
    before = digest(out)
    capsys.readouterr()
    assert cs.main(["--check-list", str(sj), str(out)]) == 0
    lines = [l for l in capsys.readouterr().out.splitlines() if l.strip()]
    assert lines == ["IN LIST NOT IN PDF  X-105", "IN PDF NOT IN LIST  X-103",
                     "COUNT     list 3, PDF 3, in both 2"]
    assert digest(out) == before and out.stat().st_mtime == st.st_mtime


def test_check_list_number_format_and_order(tmp_path, capsys):
    out = build_set(tmp_path, ("X-101", "X-102"))
    sj = write_sheets(tmp_path, ["X102", "X-101"], name="list2.json")
    capsys.readouterr()
    assert cs.main(["--check-list", str(sj), str(out)]) == 0
    text = capsys.readouterr().out
    assert "NUMBER FORMAT DIFFERS  list X102, PDF X-102" in text
    assert "ORDER DIFFERS" in text
    assert "IN LIST NOT IN PDF" not in text


def test_add_to_plan_then_rebuild_adds_only_those(tmp_path, capsys):
    from test_pdf_set_compile import make_pdf
    a, b = tmp_path / "arch", tmp_path / "consultant"
    a.mkdir()
    b.mkdir()
    make_pdf(a / "A-101 PLAN.pdf", mtime=1_000_000)
    make_pdf(a / "A-103 PLAN 3.pdf", mtime=1_000_000)
    make_pdf(b / "XX1-0 EQUIPMENT.pdf", mtime=1_000_000)
    make_pdf(b / "A-102 PLAN 2.pdf", mtime=1_000_000)
    make_pdf(b / "A-103 PLAN 3 OTHER.pdf", mtime=9_000_000)   # not missing: must not replace the old entry
    sj = write_sheets(tmp_path, ["A-101", "XX1.0", "A-102", "A-103"])
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(a), "--prefer", str(a), "--trust", "bookmark",
                    "--no-text", "--no-cache", "--plan", str(pj)]) == 0
    out = tmp_path / "Set.pdf"
    assert cs.main(["--plan", str(pj), str(out)]) == 0
    old_plan = json.loads(pj.read_text(encoding="utf-8"))["plan"]
    capsys.readouterr()

    assert fs.main([str(sj), "--add-to-plan", str(pj), "--folder", str(b), "--no-text", "--no-cache"]) == 0
    text = capsys.readouterr().out
    assert "ADDED TO PLAN  XX1.0" in text and "ADDED TO PLAN  A-102" in text
    assert "ADDED TO PLAN  A-103" not in text
    assert "NUMBER FORMAT DIFFERS  XX1.0: source says XX1-0" in text
    d = json.loads(pj.read_text(encoding="utf-8"))
    assert [p["sheet"] for p in d["plan"]] == ["A-101", "XX1.0", "A-102", "A-103"]
    assert d["missing"] == []
    by = {p["sheet"]: p for p in d["plan"]}
    assert by["A-101"] == old_plan[0] and by["A-103"] == old_plan[1]
    assert sorted(d["folders"]) == sorted([str(a), str(b)])
    assert d["prefer"] == str(a) and d["trust"] == "bookmark"           # options of the first scan stay

    assert cs.main(["--plan", str(pj), str(out), "--overwrite"]) == 0
    changes = [l for l in capsys.readouterr().out.splitlines() if l.startswith("CHANGE")]
    assert len(changes) == 2 and all(c.startswith("CHANGE    ADDED") for c in changes)
    assert any(" XX1.0 " in c for c in changes) and any(" A-102 " in c for c in changes)
