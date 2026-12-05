"""Tests for compile_set.py --edit --set-bookmarks / --bookmarks-from-title-block and
title_block_titles.py. All PDFs are made in the test."""
import csv
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import compile_set as cs  # noqa: E402
import title_block_titles as tbt  # noqa: E402
from test_bookmarks_edit_and_list import digest, make_pages_pdf, tb, write_sheets  # noqa: E402

pypdf = pytest.importorskip("pypdf")


def titled(sheet, title, size=18):
    """A title block with the sheet number, its label, the title text and small noise text."""
    return tb(sheet) + [(title, size, 2000, 200), ("SCALE 1:100", 8, 2000, 120), ("DATE", 8, 2000, 90)]


def build_set(tmp_path, nums=("X-101", "X-102", "X-103"), titles=None):
    src = tmp_path / "src"
    src.mkdir()
    titles = titles or {}
    for n in nums:
        make_pages_pdf(src / ("%s PLAN.pdf" % n), [titled(n, titles.get(n, "FLOOR PLAN"))], mtime=1_000_000)
    sj = write_sheets(tmp_path, list(nums))
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out), "--no-title-block"]) == 0
    return out


def write_csv(path, rows, header=None):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        if header:
            w.writerow(header)
        w.writerows(rows)


def titles_of(pdf):
    return [o.title for o in pypdf.PdfReader(str(pdf)).outline]


def test_set_bookmarks_changes_only_listed_rows(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["Sheet", "Wanted"], ["X-102", "X-102 SECOND FLOOR PLAN"], ["x-103", "X-103 PLAN"]])
    res = tmp_path / "new.pdf"
    before = digest(out)
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res)]) == 0
    text = capsys.readouterr().out
    assert "CHANGED   p2  X-102: 'X-102 PLAN' -> 'X-102 SECOND FLOOR PLAN'" in text
    assert "BOOKMARKS changed 1, same 1" in text and "OK" in text
    assert titles_of(res) == ["X-101 PLAN", "X-102 SECOND FLOOR PLAN", "X-103 PLAN"]
    r = pypdf.PdfReader(str(res))
    assert len(r.pages) == 3
    assert [r.get_destination_page_number(o) for o in r.outline] == [0, 1, 2]
    assert [m["bookmark"] for m in cs.read_manifest(str(res))] == titles_of(res)       # page list updated
    assert digest(out) == before


def test_case_only_rows_are_not_changes(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["X-101", "x-101 plan"]])
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res)]) == 0
    text = capsys.readouterr().out
    assert "CASE ONLY  p1 X-101: 'X-101 PLAN' = 'x-101 plan' (not changed)" in text
    assert "NOTHING TO CHANGE" in text
    assert not res.exists()


def test_unknown_sheet_exit_8_writes_nothing(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["X-101", "X-101 NEW"], ["Q-999", "Q-999 NOPE"]])
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res)]) == 8
    assert "NOT IN PDF  Q-999" in capsys.readouterr().out
    assert not res.exists()
    # --skip-unknown keeps going
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res), "--skip-unknown"]) == 0
    assert titles_of(res)[0] == "X-101 NEW"


def test_dry_writes_no_file(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["X-101", "X-101 NEW"]])
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res), "--dry"]) == 0
    assert "CHANGED   p1  X-101" in capsys.readouterr().out
    assert not res.exists()
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--dry"]) == 2   # no --out, no --overwrite
    assert titles_of(out) == ["X-101 PLAN", "X-102 PLAN", "X-103 PLAN"]


def test_overwrite_keeps_backup_and_xlsx_table(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    out = build_set(tmp_path)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Sheet", "Old", "x", "Wanted"])
    ws.append(["X-103", "X-103 PLAN", "", "X-103 ROOF PLAN"])
    table = tmp_path / "t.xlsx"
    wb.save(str(table))
    before = digest(out)
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--sheet-col", "A", "--title-col", "D",
                    "--overwrite"]) == 0
    backups = [p for p in tmp_path.iterdir() if p.name.startswith("Set.backup-")]
    assert len(backups) == 1 and digest(backups[0]) == before
    assert titles_of(out)[2] == "X-103 ROOF PLAN"


def test_table_conflict_and_bad_column(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["X-101", "X-101 A"], ["X-101", "X-101 B"]])
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(tmp_path / "n.pdf")]) == 8
    assert "TABLE CONFLICT  X-101" in capsys.readouterr().out
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--title-col", "1",
                    "--out", str(tmp_path / "n.pdf")]) == 2


def test_low_confidence_rows_of_a_csv_are_not_applied(tmp_path, capsys):
    out = build_set(tmp_path)
    table = tmp_path / "t.csv"
    write_csv(table, [["X-101", "X-101 HIGH ONE", "high"], ["X-102", "X-102 LOW ONE", "low"]],
              header=["sheet", "bookmark", "confidence"])
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(table), "--out", str(res)]) == 0
    assert "LOW CONFIDENCE  X-102" in capsys.readouterr().out
    assert titles_of(res) == ["X-101 HIGH ONE", "X-102 PLAN", "X-103 PLAN"]


# ---- the title block reader -----------------------------------------------------------------

def test_pick_title_pure_logic():
    def w(text, size, x, top):
        return {"text": text, "size": size, "x0": x, "top": top}
    words = [w("X-101", 30, 100, 300), w("SHEET", 8, 100, 270), w("FIRST", 18, 100, 200), w("FLOOR", 18, 150, 200),
             w("PLAN", 18, 200, 200), w("SCALE", 8, 100, 240)]
    assert tbt.pick_title(words, "X-101") == ("FIRST FLOOR PLAN", "high", "")
    # sheet number not on the page: low
    assert tbt.pick_title(words, "X-999")[1] == "low"
    # a second line of the same size is part of the title
    words2 = words + [w("LEVEL", 18, 100, 222), w("1", 18, 160, 222)]
    assert tbt.pick_title(words2, "X-101")[0] == "FIRST FLOOR PLAN LEVEL 1"
    # other text nearly as big: low
    words3 = words + [w("CHECKED", 17, 100, 120)]
    assert tbt.pick_title(words3, "X-101")[1] == "low"
    assert tbt.pick_title([], "X-101")[1] == "low"


def test_title_block_titles_csv_and_apply(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    out = build_set(tmp_path, titles={"X-101": "GROUND FLOOR PLAN", "X-102": "ROOF PLAN"})
    csv_path = tmp_path / "titles.csv"
    before = digest(out)
    assert tbt.main([str(out), "--csv", str(csv_path)]) == 0
    assert digest(out) == before
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig", newline="")))
    by = {r["sheet"]: r for r in rows}
    assert by["X-101"]["bookmark"] == "X-101 GROUND FLOOR PLAN"
    assert by["X-101"]["title_block_text"] == "GROUND FLOOR PLAN" and by["X-101"]["confidence"] == "high"
    assert by["X-101"]["current_bookmark"] == "X-101 PLAN" and by["X-101"]["page"] == "1"
    assert tbt.main([str(out), "--csv", str(csv_path)]) == 4          # never replaces a file
    # the CSV works as a table for --set-bookmarks
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--set-bookmarks", str(csv_path), "--out", str(res)]) == 0
    assert titles_of(res) == ["X-101 GROUND FLOOR PLAN", "X-102 ROOF PLAN", "X-103 FLOOR PLAN"]


def test_bookmarks_from_title_block_skips_low_confidence(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src = tmp_path / "src"
    src.mkdir()
    make_pages_pdf(src / "X-101 PLAN.pdf", [titled("X-101", "GROUND FLOOR PLAN")], mtime=1_000_000)
    # Second page: the "title" is as big as other text, so the read is low.
    make_pages_pdf(src / "X-102 PLAN.pdf", [tb("X-102") + [("ROOF PLAN", 18, 2000, 200), ("OTHER TEXT", 17, 2000, 120)]],
                   mtime=1_000_000)
    sj = write_sheets(tmp_path, ["X-101", "X-102"])
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out), "--no-title-block"]) == 0
    capsys.readouterr()
    res = tmp_path / "new.pdf"
    assert cs.main(["--edit", str(out), "--bookmarks-from-title-block", "--out", str(res), "--dry"]) == 0
    assert not res.exists()
    assert cs.main(["--edit", str(out), "--bookmarks-from-title-block", "--out", str(res)]) == 0
    text = capsys.readouterr().out
    assert "LOW CONFIDENCE  p2 X-102" in text
    assert titles_of(res) == ["X-101 GROUND FLOOR PLAN", "X-102 PLAN"]
