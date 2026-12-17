"""Tests for rename_sheet_files.py. Files are made in tmp_path."""
import hashlib
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import rename_sheet_files as rn  # noqa: E402


def touch(folder, name, mtime=1_000_000, data=b"%PDF-1.4 test"):
    p = folder / name
    p.write_bytes(data)
    os.utime(str(p), (mtime, mtime))
    return p


def names(folder):
    return sorted(p.name for p in folder.iterdir() if p.is_file())


def snapshot(folder):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir() if p.is_file()}


@pytest.mark.parametrize("old", ["A-101 - Plan.pdf", "A-101-Plan.pdf", "A-101 _Plan.pdf", "A-101  Plan .pdf",
                                 "A-101 -- Plan -.pdf", "A-101_Plan.pdf", "A-101 Plan.pdf"])
def test_rule_3_examples_with_upper(old):
    assert rn.new_name(old, upper=True)[0] == "A-101 PLAN.pdf"


def test_case_and_inner_hyphens_kept_by_default():
    assert rn.new_name("A-101 - Floor Plan-Level 1.pdf")[0] == "A-101 Floor Plan-Level 1.pdf"
    assert rn.new_name("A-101 - Floor Plan-Level 1.pdf", space_hyphens=True)[0] == "A-101 Floor Plan Level 1.pdf"
    assert rn.new_name("A-101 Floor_Plan.pdf")[0] == "A-101 Floor_Plan.pdf"
    assert rn.new_name("A-101 Floor_Plan.pdf", space_underscores=True)[0] == "A-101 Floor Plan.pdf"


def test_extension_untouched_and_unmatched_names():
    assert rn.new_name("A-101 - Plan-.PDF")[0] == "A-101 Plan.PDF"
    assert rn.new_name("A-101 Plan.v-2.pdf")[0] == "A-101 Plan.v-2.pdf"
    for bad in ["Cover letter.pdf", "A-101.pdf", "notes.txt", "A-1 Plan.pdf", "A-101Plan.pdf", "A-101 - -.pdf"]:
        assert rn.new_name(bad) is None, bad


def test_dry_run_changes_nothing(tmp_path, capsys):
    touch(tmp_path, "A-101 - Plan.pdf")
    touch(tmp_path, "readme.pdf")
    before = snapshot(tmp_path)
    assert rn.main([str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert "RENAME    A-101 - Plan.pdf -> A-101 Plan.pdf  (separator after the sheet number)" in text
    assert "NOT MATCHED  readme.pdf" in text
    assert "DRY RUN" in text
    assert snapshot(tmp_path) == before and names(tmp_path) == ["A-101 - Plan.pdf", "readme.pdf"]
    assert rn.main([str(tmp_path), "--dry"]) == 0
    assert rn.main([str(tmp_path), "--dry", "--apply"]) == 2


def test_apply_renames_then_second_apply_changes_nothing(tmp_path, capsys):
    touch(tmp_path, "A-101 - Plan.pdf", data=b"one")
    touch(tmp_path, "A-102-Section.pdf", data=b"two")
    touch(tmp_path, "A-103 Fine.pdf", data=b"three")
    assert rn.main([str(tmp_path), "--apply"]) == 0
    out = capsys.readouterr().out
    assert "UNDO FILE " in out
    pdfs = [n for n in names(tmp_path) if n.endswith(".pdf")]
    assert pdfs == ["A-101 Plan.pdf", "A-102 Section.pdf", "A-103 Fine.pdf"]
    assert (tmp_path / "A-101 Plan.pdf").read_bytes() == b"one"
    after = snapshot(tmp_path)
    assert rn.main([str(tmp_path), "--apply"]) == 0
    assert "NOTHING TO DO" in capsys.readouterr().out
    assert snapshot(tmp_path) == after                         # no new undo file either


def test_collision_keeps_newest_and_moves_older_to_superseded(tmp_path, capsys):
    touch(tmp_path, "A-101 - Plan.pdf", mtime=2_000_000, data=b"new")
    touch(tmp_path, "A-101 Plan.pdf", mtime=1_000_000, data=b"old")       # already has the final name, but older
    touch(tmp_path, "A-101-PLAN.pdf", mtime=500_000, data=b"oldest")      # a third version
    assert rn.main([str(tmp_path)]) == 0
    text = capsys.readouterr().out
    assert text.count("SUPERSEDED  ") == 2 and "A-101 Plan.pdf (1970-01-12" in text
    assert len(names(tmp_path)) == 3                                      # dry: nothing moved
    assert rn.main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "A-101 Plan.pdf").read_bytes() == b"new"
    sup = sorted(p.name for p in (tmp_path / "_superseded").iterdir())
    assert sup == ["A-101 Plan.pdf", "A-101-PLAN.pdf"]
    assert (tmp_path / "_superseded" / "A-101 Plan.pdf").read_bytes() == b"old"   # kept, not deleted
    assert (tmp_path / "_superseded" / "A-101-PLAN.pdf").read_bytes() == b"oldest"


def test_existing_newer_file_with_final_name_wins(tmp_path):
    touch(tmp_path, "A-101 Plan.pdf", mtime=2_000_000, data=b"new")
    touch(tmp_path, "A-101 - Plan.pdf", mtime=1_000_000, data=b"old")
    assert rn.main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "A-101 Plan.pdf").read_bytes() == b"new"
    assert (tmp_path / "_superseded" / "A-101 - Plan.pdf").read_bytes() == b"old"


def test_superseded_name_clash_never_overwrites(tmp_path):
    (tmp_path / "_superseded").mkdir()
    (tmp_path / "_superseded" / "A-101 - Plan.pdf").write_bytes(b"earlier")
    touch(tmp_path, "A-101 Plan.pdf", mtime=2_000_000, data=b"new")
    touch(tmp_path, "A-101 - Plan.pdf", mtime=1_000_000, data=b"old")
    assert rn.main([str(tmp_path), "--apply"]) == 0
    sup = {p.name: p.read_bytes() for p in (tmp_path / "_superseded").iterdir()}
    assert sup == {"A-101 - Plan.pdf": b"earlier", "A-101 - Plan (2).pdf": b"old"}


def test_undo_csv_puts_names_back(tmp_path, capsys):
    touch(tmp_path, "A-101 - Plan.pdf", mtime=2_000_000, data=b"new")
    touch(tmp_path, "A-101 Plan.pdf", mtime=1_000_000, data=b"old")
    touch(tmp_path, "A-102-Section.pdf", data=b"two")
    before = snapshot(tmp_path)
    undo_file = tmp_path.parent / (tmp_path.name + "_undo.csv")
    assert rn.main([str(tmp_path), "--apply", "--undo-csv", str(undo_file)]) == 0
    assert undo_file.exists() and snapshot(tmp_path) != before
    assert rn.main(["--undo", str(undo_file)]) == 0
    assert "RESTORED  3" in capsys.readouterr().out
    assert snapshot(tmp_path) == before
    assert not (tmp_path / "_superseded" / "A-101 Plan.pdf").exists()


def test_case_only_rename(tmp_path):
    touch(tmp_path, "A-101 plan.pdf", data=b"x")
    assert rn.main([str(tmp_path), "--apply", "--upper"]) == 0
    assert [n for n in names(tmp_path) if n.endswith(".pdf")] == ["A-101 PLAN.pdf"]


def test_non_ascii_names(tmp_path, capsys):
    touch(tmp_path, "A-101 - Größe Étage.pdf", data=b"x")
    touch(tmp_path, "A-102 - 平面图.pdf", data=b"y")
    assert rn.main([str(tmp_path)]) == 0
    assert rn.main([str(tmp_path), "--apply", "--upper"]) == 0
    pdfs = [n for n in names(tmp_path) if n.endswith(".pdf")]
    assert any(n.startswith("A-101 GRÖ") and n.endswith("ÉTAGE.pdf") for n in pdfs)
    assert "A-102 平面图.pdf" in pdfs
    assert len(pdfs) == 2 and all(n.startswith(("A-101 ", "A-102 ")) and " -" not in n for n in pdfs)


def test_hidden_folder_and_non_pdf_ignored(tmp_path):
    touch(tmp_path, "A-101 - Plan.txt")
    (tmp_path / "sub").mkdir()
    touch(tmp_path / "sub", "A-102 - Plan.pdf")
    assert rn.main([str(tmp_path), "--apply"]) == 0
    assert (tmp_path / "A-101 - Plan.txt").exists() and (tmp_path / "sub" / "A-102 - Plan.pdf").exists()
