"""Tests for spec_files.py with a made-up list and empty PDF files."""
import sys
import zipfile
from pathlib import Path

import pytest

openpyxl = pytest.importorskip("openpyxl")
sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import spec_files as sf  # noqa: E402

ROWS = [("08 71 00", "Door Hardware"), ("09 91 23", "Interior Painting"), ("10 14 00", "Signage"),
        ("08 71 00.13", "Special: Hardware"), ("General", "Notes"), ("07 92 00", "Joint Sealants")]
FILES = ["087100_old.pdf", "09 91 23 - Interior Painting.pdf", "08 71 00.13.pdf", "079200 a.pdf",
         "07-92-00 b.pdf", "22 00 00 Plumbing.pdf", "notes.pdf"]


@pytest.fixture
def job(tmp_path):
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Specs & List"
    sheet.append(["Section", "Title", "Status", "Other"])
    for number, title in ROWS:
        sheet.append([number, title, None, "keep"])
    sheet["C3"].font = openpyxl.styles.Font(bold=True)  # an empty cell with a style
    path = tmp_path / "list.xlsx"
    book.save(path)
    folder = tmp_path / "pdf"
    folder.mkdir()
    for name in FILES:
        (folder / name).write_bytes(name.encode())
    return tmp_path


def plan(job):
    code = sf.main(["plan", str(job / "list.xlsx"), str(job / "pdf"), "--tab", "Specs & List",
                    "--number-col", "A", "--title-col", "B", "--out", str(job / "plan.csv")])
    return code, sf.read_csv(job / "plan.csv") if code == 0 else None


def test_plan_shows_old_name_new_name_and_status_and_changes_nothing(job):
    code, rows = plan(job)
    assert code == 0
    assert [r["status"] for r in rows] == ["rename", "match", "missing", "rename", "no number", "two files",
                                           "extra file", "extra file"]
    assert rows[0]["old_name"] == "087100_old.pdf" and rows[0]["new_name"] == "08 71 00 - Door Hardware.pdf"
    assert rows[3]["new_name"] == "08 71 00.13 - Special Hardware.pdf"
    assert sorted(p.name for p in (job / "pdf").iterdir()) == sorted(FILES)


def test_rename_and_undo(job):
    plan(job)
    assert sf.main(["rename", str(job / "plan.csv"), "--undo-csv", str(job / "undo.csv")]) == 0
    assert (job / "pdf" / "08 71 00 - Door Hardware.pdf").read_bytes() == b"087100_old.pdf"
    assert sf.main(["rename", "--undo", str(job / "undo.csv")]) == 0
    assert sorted(p.name for p in (job / "pdf").iterdir()) == sorted(FILES)


def test_rename_refuses_a_taken_name_before_any_change(job):
    plan(job)
    (job / "pdf" / "08 71 00.13 - Special Hardware.pdf").write_bytes(b"other")
    assert sf.main(["rename", str(job / "plan.csv"), "--undo-csv", str(job / "undo.csv")]) == 3
    assert (job / "pdf" / "087100_old.pdf").exists()


def test_an_open_file_is_reported_and_the_others_are_renamed(job, monkeypatch, capsys):
    plan(job)
    real = sf.os.rename

    def busy(old, new):
        if "087100" in old:
            raise PermissionError("in use")
        real(old, new)

    monkeypatch.setattr(sf.os, "rename", busy)
    assert sf.main(["rename", str(job / "plan.csv"), "--undo-csv", str(job / "undo.csv")]) == 3
    assert "OPEN IN ANOTHER PROGRAM" in capsys.readouterr().out
    assert (job / "pdf" / "08 71 00.13 - Special Hardware.pdf").exists()
    assert len(sf.read_csv(job / "undo.csv")) == 1


def mark(job, col="C", out="new.xlsx"):
    return sf.main(["mark", str(job / "list.xlsx"), str(job / "plan.csv"), "--tab", "Specs & List",
                    "--col", col, "--out", str(job / out), "--yes", "yes", "--no", "no"])


@pytest.mark.parametrize("col", ["C", "F"])
def test_mark_writes_one_column_and_keeps_all_other_parts(job, col):
    plan(job)
    assert mark(job, col) == 0
    sheet = openpyxl.load_workbook(job / "new.xlsx")["Specs & List"]
    assert [sheet["%s%d" % (col, r)].value for r in range(2, 8)] == ["yes", "yes", "no", "yes", "no", "no"]
    assert [sheet["D%d" % r].value for r in range(2, 8)] == ["keep"] * 6
    assert sheet["C3"].font.bold
    with zipfile.ZipFile(job / "list.xlsx") as old, zipfile.ZipFile(job / "new.xlsx") as new:
        assert old.namelist() == new.namelist()
        changed = [n for n in old.namelist() if old.read(n) != new.read(n)]
    assert changed == ["xl/worksheets/sheet1.xml"]


def test_mark_refuses_a_filled_column_an_open_workbook_and_an_old_output(job):
    plan(job)
    before = (job / "list.xlsx").read_bytes()
    assert mark(job, "D") == 3
    lock = job / "~$list.xlsx"
    lock.write_bytes(b"")
    assert mark(job) == 3
    lock.unlink()
    (job / "new.xlsx").write_bytes(b"old")
    assert mark(job) == 3
    assert (job / "new.xlsx").read_bytes() == b"old" and (job / "list.xlsx").read_bytes() == before
