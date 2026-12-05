"""Tests for compile_set.py --edit --replace and --check-folder. All PDFs are made in the test."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, HERE)

import compile_set as cs  # noqa: E402
from test_bookmarks_edit_and_list import digest, make_pages_pdf, tb, write_sheets  # noqa: E402

pypdf = pytest.importorskip("pypdf")

T_BUILD = 1_000_000          # modified time of the source files at build time (1970-01-12)


def marked(sheet, marker):
    """A page with a title block for `sheet` and a marker text we can find again."""
    return tb(sheet) + [(marker, 20, 200, 200)]


def build_set(tmp_path, nums=("X-101", "X-102", "X-103")):
    src = tmp_path / "src"
    src.mkdir()
    for n in nums:
        make_pages_pdf(src / ("%s PLAN.pdf" % n), [marked(n, "OLD" + n)], mtime=T_BUILD)
    sj = write_sheets(tmp_path, list(nums))
    out = tmp_path / "Set.pdf"
    assert cs.main([str(src), str(sj), str(out), "--no-title-block"]) == 0
    return src, out


def page_text(pdf, i):
    return pypdf.PdfReader(str(pdf)).pages[i].extract_text()


def test_replace_keeps_order_bookmarks_and_updates_manifest(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = tmp_path / "X-102 PLAN REV2.pdf"            # a suffix in the file name
    make_pages_pdf(new, [marked("X-102", "NEWX-102")], mtime=T_BUILD + 7200)
    res = tmp_path / "Set2.pdf"
    before = digest(out)
    assert cs.main(["--edit", str(out), "--replace", "x-102=%s" % new, "--out", str(res)]) == 0
    text = capsys.readouterr().out
    assert "REPLACED  X-102  p2  <- X-102 PLAN REV2.pdf" in text and "OK" in text
    r = pypdf.PdfReader(str(res))
    assert len(r.pages) == 3
    assert [o.title for o in r.outline] == ["X-101 PLAN", "X-102 PLAN", "X-103 PLAN"]   # bookmark text kept
    assert "NEWX-102" in page_text(res, 1) and "OLDX-102" not in page_text(res, 1)
    assert "OLDX-101" in page_text(res, 0) and "OLDX-103" in page_text(res, 2)
    m = cs.read_manifest(str(res))
    assert [x["sheet"] for x in m] == ["X-101", "X-102", "X-103"]
    assert m[1]["file"] == "X-102 PLAN REV2.pdf" and m[1]["mtime"] != cs.read_manifest(str(out))[1]["mtime"]
    assert m[0] == cs.read_manifest(str(out))[0]
    assert digest(out) == before                                                        # original unchanged
    # --check-list sees no difference
    sj = write_sheets(tmp_path, ["X-101", "X-102", "X-103"], name="l.json")
    capsys.readouterr()
    assert cs.main(["--check-list", str(sj), str(res)]) == 0
    assert capsys.readouterr().out.strip() == "COUNT     list 3, PDF 3, in both 3"


def test_replace_bookmark_from_file(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = tmp_path / "X-102 - Plan Rev 2.pdf"
    make_pages_pdf(new, [marked("X-102", "NEW")], mtime=T_BUILD)
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--bookmark-from-file", "--out", str(res)]) == 0
    assert [o.title for o in pypdf.PdfReader(str(res)).outline][1] == "X-102 PLAN REV 2"
    assert cs.read_manifest(str(res))[1]["bookmark"] == "X-102 PLAN REV 2"


def test_replace_two_sheets_overwrite_makes_backup(tmp_path, capsys):
    src, out = build_set(tmp_path)
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    make_pages_pdf(a, [marked("X-101", "NEWA")])
    make_pages_pdf(b, [marked("X-103", "NEWB")])
    before = digest(out)
    assert cs.main(["--edit", str(out), "--replace", "X-101=%s" % a, "--replace", "X-103=%s" % b, "--overwrite"]) == 0
    backups = [p for p in tmp_path.iterdir() if p.name.startswith("Set.backup-")]
    assert len(backups) == 1 and digest(backups[0]) == before
    assert "NEWA" in page_text(out, 0) and "NEWB" in page_text(out, 2) and "OLDX-102" in page_text(out, 1)


def test_replace_sheet_not_in_pdf_exit_8_writes_nothing(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = tmp_path / "new.pdf"
    make_pages_pdf(new, [marked("Q-999", "NEW")])
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "Q-999=%s" % new, "--out", str(res)]) == 8
    assert "NOT IN PDF  Q-999" in capsys.readouterr().out
    assert not res.exists()


def test_replace_two_page_source_exit_6(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = tmp_path / "two.pdf"
    make_pages_pdf(new, [marked("X-102", "P1"), marked("X-102", "P2")])
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res)]) == 6
    assert not res.exists()


def test_replace_title_block_mismatch_exit_8_writes_nothing(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src, out = build_set(tmp_path)
    new = tmp_path / "X-102 PLAN.pdf"                          # the file name says X-102 ...
    make_pages_pdf(new, [marked("X-103", "WRONG")])             # ... the title block says X-103
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res)]) == 8
    assert "TITLE BLOCK MISMATCH  X-102: the new file X-102 PLAN.pdf shows X-103" in capsys.readouterr().out
    assert not res.exists()
    # The same file goes through when the check is off.
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res), "--no-title-block"]) == 0


def test_replace_title_block_ok_with_unlisted_number_in_other_text(tmp_path, capsys):
    pytest.importorskip("pdfplumber")
    src, out = build_set(tmp_path)
    new = tmp_path / "new.pdf"
    make_pages_pdf(new, [marked("X-102", "NEW")])
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res)]) == 0
    assert "TITLE BLOCK MISMATCH" not in capsys.readouterr().out


def test_replace_output_exists_exit_4_and_dry_writes_nothing(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = tmp_path / "new.pdf"
    make_pages_pdf(new, [marked("X-102", "NEW")])
    res = tmp_path / "Set2.pdf"
    res.write_bytes(b"keep")
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res)]) == 4
    assert res.read_bytes() == b"keep"
    res.unlink()
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res), "--dry"]) == 0
    assert not res.exists()
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new]) == 2     # no --out, no --overwrite


def test_rebuild_after_replace_shows_updated_change_line(tmp_path, capsys):
    src, out = build_set(tmp_path)
    new = src / "X-102 PLAN.pdf"
    make_pages_pdf(new, [marked("X-102", "NEW")], mtime=T_BUILD + 3600)
    res = tmp_path / "Set2.pdf"
    assert cs.main(["--edit", str(out), "--replace", "X-102=%s" % new, "--out", str(res)]) == 0
    capsys.readouterr()
    sj = tmp_path / "sheets.json"
    assert cs.main([str(src), str(sj), str(res), "--dry", "--no-title-block"]) == 0
    assert "CHANGE    none" in capsys.readouterr().out          # the stored list matches the source now


# ---- --check-folder -----------------------------------------------------------------------

def test_check_folder_newer_older_same_and_missing(tmp_path, capsys):
    src, out = build_set(tmp_path)
    fold = tmp_path / "new issue"
    fold.mkdir()
    make_pages_pdf(fold / "X-101 PLAN.pdf", [marked("X-101", "A")], mtime=T_BUILD + 7200)   # newer
    make_pages_pdf(fold / "X-102 PLAN.pdf", [marked("X-102", "B")], mtime=T_BUILD - 7200)   # older
    make_pages_pdf(fold / "X-103 PLAN.pdf", [marked("X-103", "C")], mtime=T_BUILD)          # same
    make_pages_pdf(fold / "X-999 NEW.pdf", [marked("X-999", "D")], mtime=T_BUILD)           # not in the PDF
    (fold / "notes.pdf").write_bytes(b"x")                                                  # name not read
    before = digest(out)
    capsys.readouterr()
    assert cs.main(["--check-folder", str(fold), str(out), "--no-title-block"]) == 0
    text = capsys.readouterr().out
    assert "NEWER IN FOLDER  X-101  X-101 PLAN.pdf" in text
    assert "OLDER IN FOLDER  X-102  X-102 PLAN.pdf" in text
    assert "X-103" not in text.replace("COUNT", "")
    assert "NOT IN PDF  X-999 NEW.pdf" in text
    assert "NAME NOT READ (left out)  notes.pdf" in text
    assert "COUNT     newer 1, older 1, same 1, not in PDF 1, not in folder 0" in text
    assert digest(out) == before
    # a folder with one sheet only: the other two are NOT IN FOLDER
    fold2 = tmp_path / "f2"
    fold2.mkdir()
    make_pages_pdf(fold2 / "X-101 PLAN.pdf", [marked("X-101", "A")], mtime=T_BUILD)
    assert cs.main(["--check-folder", str(fold2), str(out), "--no-title-block"]) == 0
    text = capsys.readouterr().out
    assert "NOT IN FOLDER  X-102" in text and "NOT IN FOLDER  X-103" in text
    assert "not in folder 2" in text


def test_check_folder_without_page_list_exit_2(tmp_path, capsys):
    pdf = tmp_path / "Issued.pdf"
    make_pages_pdf(pdf, [tb("X-101")], [("X-101 PLAN", 0)])
    assert cs.main(["--check-folder", str(tmp_path), str(pdf)]) == 2
    assert "NO PAGE LIST" in capsys.readouterr().out
