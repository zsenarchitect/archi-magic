"""Tests for build_package_list.py. Workbooks are made in tmp_path with openpyxl."""
import hashlib
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

openpyxl = pytest.importorskip("openpyxl")

import build_package_list as bp  # noqa: E402
import read_sheet_list as rsl  # noqa: E402


def make_list(path, rows, tab="Sheets"):
    """Columns: A blank, B number, C title, D mark of issue 1, E mark of issue 2. One header row."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = tab
    ws.append(["", "Number", "Title", "Issue 1", "Issue 2"])
    for r in rows:
        ws.append(r)
    wb.save(str(path))
    return path


def digest(p):
    return hashlib.sha256(open(str(p), "rb").read()).hexdigest()


def sheets_tab(path):
    ws = openpyxl.load_workbook(str(path))["Sheets"]
    return [list(r) for r in ws.iter_rows(values_only=True)]


def check_rows(path):
    ws = openpyxl.load_workbook(str(path))["Check"]
    return [tuple(r) for r in ws.iter_rows(min_row=2, values_only=True)]


def src(f, col, label):
    return "%s|Sheets|B|C|%s|1=%s" % (f, col, label)


def test_marks_order_precedence_and_check_rows(tmp_path):
    f1 = make_list(tmp_path / "list1.xlsx", [
        ["", "A-101", "Plan Level 1", "x", ""], ["", "A-102", "Plan Level 2", "x", ""],
        ["", "A-103", "Roof Plan", "", ""], ["", "A-104", "Sections", "x", ""]])
    f2 = make_list(tmp_path / "list2.xlsx", [
        ["", "A-102", "PLAN  LEVEL 2 REV", "", "x"], ["", "A-104", "Sections", "", "x"],
        ["", "A-105", "Details", "", "x"]])
    out = tmp_path / "o.xlsx"
    h1, h2 = digest(f1), digest(f2)
    assert bp.main(["--from", src(f1, "D", "CD1"), "--from", src(f2, "E", "CD2"), "--out", str(out)]) == 0
    rows = sheets_tab(out)
    assert rows[0] == ["Sheet", "Title", "Source", "Group"]
    by = {r[0]: r for r in rows[1:]}
    assert list(by) == ["A-101", "A-102", "A-104", "A-105"]            # first list order, then new; A-103 has no mark
    assert by["A-102"][2] == "CD2" and by["A-102"][1] == "PLAN  LEVEL 2 REV"    # the later issue wins
    assert by["A-101"][2] == "CD1" and by["A-105"][2] == "CD2"
    kinds = {(c[0], c[1]) for c in check_rows(out)}
    assert ("IN TWO SOURCES", "A-102") in kinds and ("IN TWO SOURCES", "A-104") in kinds
    assert ("TITLE DIFFERS", "A-102") in kinds and ("TITLE DIFFERS", "A-104") not in kinds
    assert ("NOT MARKED", "A-103") in kinds
    assert digest(f1) == h1 and digest(f2) == h2                       # inputs unchanged


def test_win_range_drop_add_and_first_rule(tmp_path):
    f1 = make_list(tmp_path / "l1.xlsx", [["", "A-10%d" % i, "T%d" % i, "x", ""] for i in range(1, 5)])
    f2 = make_list(tmp_path / "l2.xlsx", [["", "A-10%d" % i, "T%db" % i, "", "x"] for i in range(1, 5)])
    out = tmp_path / "o.xlsx"
    assert bp.main(["--from", src(f1, "D", "CD1"), "--from", src(f2, "E", "CD2"), "--default-win", "first",
                    "--win", "A-102..A-103=CD2", "--drop", "a-104", "--add", "G-001=Cover Sheet=NEW",
                    "--out", str(out)]) == 0
    by = {r[0]: r for r in sheets_tab(out)[1:]}
    assert list(by) == ["A-101", "A-102", "A-103", "G-001"]            # A-104 dropped, the added sheet last
    assert [by[k][2] for k in by] == ["CD1", "CD2", "CD2", "NEW"]
    assert by["A-102"][1] == "T2b" and by["A-101"][1] == "T1" and by["G-001"][1] == "Cover Sheet"
    kinds = {(c[0], c[1]) for c in check_rows(out)}
    assert ("DROPPED", "A-104") in kinds and ("ADDED", "G-001") in kinds


def test_win_for_issue_that_does_not_mark_the_sheet(tmp_path):
    f1 = make_list(tmp_path / "l1.xlsx", [["", "A-101", "T1", "x", ""], ["", "A-102", "T2", "x", "x"]])
    f2 = make_list(tmp_path / "l2.xlsx", [["", "A-102", "T2b", "", "x"]])
    out = tmp_path / "o.xlsx"
    assert bp.main(["--from", src(f1, "D", "CD1"), "--from", src(f2, "E", "CD2"),
                    "--win", "A-101..A-102=CD2", "--out", str(out)]) == 0
    by = {r[0]: r for r in sheets_tab(out)[1:]}
    assert by["A-101"][2] == "CD1" and by["A-102"][2] == "CD2"
    assert ("WIN NOT MARKED", "A-101") in {(c[0], c[1]) for c in check_rows(out)}
    bad = tmp_path / "o2.xlsx"
    assert bp.main(["--from", src(f1, "D", "CD1"), "--win", "A-101..Z-999=CD1", "--out", str(bad)]) == 2
    assert not bad.exists()


def test_refuses_overwrite_and_output_reads_back(tmp_path):
    f1 = make_list(tmp_path / "l1.xlsx", [["", "A-101", "T1", "x", ""], ["", "A-102", "T2", "x", ""]])
    out = tmp_path / "o.xlsx"
    args = ["--from", src(f1, "D", "CD1"), "--out", str(out)]
    assert bp.main(args) == 0
    first = digest(out)
    assert bp.main(args) == 4 and digest(out) == first
    assert bp.main(args + ["--overwrite"]) == 0
    jp = tmp_path / "s.json"
    assert rsl.main([str(out), "--tab", "Sheets", "--number-col", "A", "--title-col", "B", "--source-col", "C",
                     "--all-rows", "--header-rows", "1", "--json", str(jp)]) == 0
    d = json.loads(jp.read_text(encoding="utf-8"))
    assert [(x["sheet"], x["title"], x["source"]) for x in d] == [("A-101", "T1", "CD1"), ("A-102", "T2", "CD1")]


def test_all_rows_source_groups_and_two_column(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheets"
    ws.append(["Number", "Title"])
    ws.append(["GENERAL", ""])
    ws.append(["G-001", "Cover"])
    ws.append(["ARCHITECTURAL", ""])
    ws.append(["A-101", "Plan"])
    f = tmp_path / "one.xlsx"
    wb.save(str(f))
    spec = "%s|Sheets|A|B|-|1=ISSUE" % f
    out = tmp_path / "o.xlsx"
    assert bp.main(["--from", spec, "--out", str(out)]) == 0
    assert [(r[0], r[3]) for r in sheets_tab(out)[1:]] == [("G-001", "GENERAL"), ("A-101", "ARCHITECTURAL")]
    out2 = tmp_path / "o2.xlsx"
    assert bp.main(["--from", spec, "--two-column", "--out", str(out2)]) == 0
    assert sheets_tab(out2) == [["Sheet", "Title"], ["G-001", "Cover"], ["A-101", "Plan"]]


def test_newer_than_and_bad_arguments(tmp_path):
    f1 = make_list(tmp_path / "l1.xlsx", [["", "A-101", "T1", "x", ""]])
    os.utime(str(f1), (2_000_000_000, 2_000_000_000))
    out = tmp_path / "o.xlsx"
    assert bp.main(["--from", src(f1, "D", "CD1"), "--newer-than", "2020-01-01 00:00", "--out", str(out)]) == 0
    assert "FILE NEWER" in [c[0] for c in check_rows(out)]
    x = str(tmp_path / "x.xlsx")
    assert bp.main(["--from", "nope", "--out", x]) == 2
    assert bp.main(["--from", "%s|NoTab|B|C|D|1=CD1" % f1, "--out", x]) == 2
    assert bp.main(["--from", src(f1, "D", "CD1"), "--from", src(f1, "D", "CD1"), "--out", x]) == 2
    assert bp.main([]) == 2
    assert not os.path.exists(x)
