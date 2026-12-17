"""Issue #411: bookmark name from a list column, a locked drawing list, a moved output folder."""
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


def make_pdf(path, mtime=None):
    w = pypdf.PdfWriter()
    w.add_blank_page(width=72 * 36, height=72 * 24)
    with open(path, "wb") as fh:
        w.write(fh)
    if mtime is not None:
        os.utime(path, (mtime, mtime))


@pytest.mark.parametrize("sheet,name,want", [
    ("A-101", "A-101 FIRST FLOOR PLAN", "A-101 FIRST FLOOR PLAN"),
    ("A-101", "a-101 - first  floor plan", "A-101 FIRST FLOOR PLAN"),
    ("A-101", "A-101 _PLAN.pdf", "A-101 PLAN"),
    ("A-101", "A-101", "A-101"),
    ("A-101", "FIRST FLOOR PLAN", "FIRST FLOOR PLAN"),  # no sheet number: same rule for the text
    ("A-101", "A-1010 PLAN", "A-1010 PLAN"),  # another number: not cut
])
def test_list_name_bookmark_follows_naming_rule(sheet, name, want):
    assert cs.list_name_bookmark(sheet, name) == want


def test_apply_list_names_filled_else_file_name():
    plan = [
        {"sheet": "A-101", "bookmark": "A-101 PLAN", "list_name": "A-101 FIRST FLOOR PLAN"},
        {"sheet": "A-102", "bookmark": "A-102 SECTION"},
        {"sheet": "A-103", "bookmark": "A-103 ROOF", "list_name": "A-103 ROOF"},
        {"sheet": "A-104", "bookmark": "A-104 NOTES", "list_name": "a-104 - notes"},
    ]
    lines = cs.apply_list_names(plan)
    assert [p["bookmark"] for p in plan] == ["A-101 FIRST FLOOR PLAN", "A-102 SECTION", "A-103 ROOF", "A-104 NOTES"]
    # the report lists only the bookmarks that differ from the file name
    assert len(lines) == 1 and "A-101" in lines[0]
    assert plan[3]["raw"] == "a-104 - notes"  # the NAME FIXED line shows the change


def test_build_with_list_names_one_folder(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "A-101 PLAN.pdf")
    make_pdf(src / "A-102 SECTION.pdf")
    sheets = [{"sheet": "A-101", "title": "Plan", "list_name": "A-101 first floor plan"},
              {"sheet": "A-102", "title": "Section", "list_name": ""}]
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps(sheets), encoding="utf-8")
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out), "--bookmark-source", "list"]) == 0
    text = capsys.readouterr().out
    assert [o.title for o in pypdf.PdfReader(str(out)).outline] == ["A-101 FIRST FLOOR PLAN", "A-102 SECTION"]
    assert "BOOKMARK FROM LIST  A-101" in text
    assert "BOOKMARK FROM LIST  A-102" not in text
    assert "NAME FIXED" in text
    # the default source is the file name
    out2 = tmp_path / "Set2.pdf"
    assert cs.main([str(src), str(sj), str(out2)]) == 0
    assert [o.title for o in pypdf.PdfReader(str(out2)).outline] == ["A-101 PLAN", "A-102 SECTION"]


def test_build_with_list_names_from_plan(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "A-101 PLAN.pdf")
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps([{"sheet": "A-101", "title": "Plan", "list_name": "A-101 LEVEL 1 PLAN"}]),
                  encoding="utf-8")
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    out = tmp_path / "Set.pdf"
    assert cs.main(["--plan", str(pj), str(out), "--bookmark-source", "list"]) == 0
    assert [o.title for o in pypdf.PdfReader(str(out)).outline] == ["A-101 LEVEL 1 PLAN"]


def test_read_sheet_list_name_col(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    for r in [("NUMBER", "TITLE", "LIST NAME"), ("X-101", "Plan", "X-101 PLAN L1"), ("X-102", "Plan 2", None)]:
        ws.append(r)
    p = tmp_path / "list.xlsx"
    wb.save(p)
    out = tmp_path / "s.json"
    base = [str(p), "--tab", "SET", "--all-rows", "--header-rows", "1", "--json", str(out)]
    assert rsl.main(base + ["--number-col", "A", "--title-col", "B", "--name-col", "C"]) == 0
    got = json.loads(out.read_text(encoding="utf-8"))
    assert [(g["sheet"], g["list_name"]) for g in got] == [("X-101", "X-101 PLAN L1"), ("X-102", "")]
    assert rsl.main(base + ["--block", "A:B", "--name-col", "C"]) == 2


def test_locked_list_is_copied_and_read(tmp_path, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    wb.active.append(["A-101", "Plan"])
    p = tmp_path / "list.xlsx"
    wb.save(p)
    real = openpyxl.load_workbook

    class Fake:
        __version__ = openpyxl.__version__

        @staticmethod
        def load_workbook(path, **kw):
            if os.path.abspath(path) == str(p):
                raise PermissionError(13, "Permission denied")
            return real(path, **kw)

    work = tmp_path / "work"
    book, used, copied = rsl.open_workbook(Fake, str(p), str(work))
    assert copied and used == str(work / "list (copy).xlsx") and os.path.isfile(used)
    assert list(book.active.iter_rows(values_only=True)) == [("A-101", "Plan")]
    book.close()
    assert "LIST LOCKED" in capsys.readouterr().out


def test_locked_list_copy_fails_with_one_plain_line(tmp_path, monkeypatch):
    class Fake:
        @staticmethod
        def load_workbook(path, **kw):
            raise PermissionError(13, "Permission denied")

    def no_copy(a, b):
        raise PermissionError(13, "sharing violation")

    monkeypatch.setattr(rsl.shutil, "copyfile", no_copy)
    with pytest.raises(OSError) as e:
        rsl.open_workbook(Fake, str(tmp_path / "list.xlsx"), str(tmp_path / "work"))
    assert "LIST NOT READ" in str(e.value) and "Close the file in Excel" in str(e.value)


def test_main_reads_locked_list(tmp_path, monkeypatch, capsys):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "SET"
    ws.append(["NUMBER", "TITLE"])
    ws.append(["X-101", "Plan"])
    p = tmp_path / "list.xlsx"
    wb.save(p)
    real = openpyxl.load_workbook

    def locked(path, **kw):
        if os.path.abspath(path) == str(p):
            raise PermissionError(13, "Permission denied")
        return real(path, **kw)

    monkeypatch.setattr(openpyxl, "load_workbook", locked)
    out = tmp_path / "s.json"
    assert rsl.main([str(p), "--tab", "SET", "--number-col", "A", "--title-col", "B", "--all-rows",
                     "--header-rows", "1", "--work-dir", str(tmp_path / "w"), "--json", str(out)]) == 0
    assert "LIST LOCKED" in capsys.readouterr().out
    assert json.loads(out.read_text(encoding="utf-8"))[0]["sheet"] == "X-101"


def test_build_stops_when_output_folder_is_gone(tmp_path, capsys):
    src = tmp_path / "src"
    src.mkdir()
    make_pdf(src / "A-101 PLAN.pdf")
    sj = tmp_path / "s.json"
    sj.write_text(json.dumps([{"sheet": "A-101", "title": "Plan"}]), encoding="utf-8")
    pj = tmp_path / "plan.json"
    assert fs.main([str(sj), "--folder", str(src), "--workers", "1", "--plan", str(pj)]) == 0
    gone = tmp_path / "old output"  # the user moved this folder
    out = gone / "Set.pdf"
    for args in ([str(src), str(sj), str(out)], [str(src), str(sj), str(out), "--dry"],
                 ["--plan", str(pj), str(out)]):
        assert cs.main(args) == 9
        assert "OUTPUT FOLDER NOT FOUND" in capsys.readouterr().out
        assert not gone.exists()  # the old folder is not created again
    # --edit with --out in a missing folder
    good = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(good)]) == 0
    assert cs.main(["--edit", str(good), "--remove", "A-101", "--out", str(out)]) == 9
    assert not gone.exists()
    # the new path works
    new = tmp_path / "new place"
    new.mkdir()
    assert cs.main(["--plan", str(pj), str(new / "Set.pdf")]) == 0
