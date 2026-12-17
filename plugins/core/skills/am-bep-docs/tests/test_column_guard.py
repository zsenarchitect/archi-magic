"""Tests for column_guard.py with synthetic workbooks built in tmp_path."""

from pathlib import Path
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import column_guard as cg  # noqa: E402

SNS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def make_xlsx(path, rows):
    """rows: {row number: {column letter: text}}. Texts are inline strings."""
    sheet_rows = ""
    for number in sorted(rows):
        cells = "".join('<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (col, number, text)
                        for col, text in sorted(rows[number].items()))
        sheet_rows += '<row r="%d">%s</row>' % (number, cells)
    with ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook %s %s><sheets><sheet name="Open items" sheetId="1" '
                   'r:id="rId1"/></sheets></workbook>' % (SNS, RNS))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml",
                   '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (SNS, sheet_rows))
    return str(path)


BASE = {
    1: {"A": "Question", "B": "Owner", "C": "Answer"},
    2: {"A": "Q1", "B": "Person A", "C": "Yes"},
    3: {"A": "Q2", "B": "Person B", "C": "No"},
    4: {"A": "Q3", "B": "Person B"},
}


def test_unchanged_column_passes_when_other_columns_change(tmp_path):
    before = make_xlsx(tmp_path / "a.xlsx", BASE)
    edited = {k: dict(v) for k, v in BASE.items()}
    edited[2]["B"] = "Person C"
    edited[5] = {"A": "Q4", "B": "Person D"}
    after = make_xlsx(tmp_path / "b.xlsx", edited)
    r = cg.compare(before, after, "Open items", column="C")
    assert r["ok"] is True and r["cells_checked"] == 3


def test_changed_added_removed_answers_fail(tmp_path):
    before = make_xlsx(tmp_path / "a.xlsx", BASE)
    edited = {k: dict(v) for k, v in BASE.items()}
    edited[2]["C"] = "Maybe"
    del edited[3]["C"]
    edited[4]["C"] = "Later"
    r = cg.compare(before, make_xlsx(tmp_path / "b.xlsx", edited), "Open items", column="c")
    problems = {c["cell"]: c["problem"] for c in r["changes"]}
    assert r["ok"] is False
    assert problems == {"Open items!C2": "changed", "Open items!C3": "removed", "Open items!C4": "added"}


def test_column_found_by_header(tmp_path):
    before = make_xlsx(tmp_path / "a.xlsx", BASE)
    r = cg.compare(before, before, "Open items", header="answer")
    assert r["ok"] is True and r["column"] == "C"


def test_header_text_change_ignored_unless_asked(tmp_path):
    before = make_xlsx(tmp_path / "a.xlsx", BASE)
    edited = {k: dict(v) for k, v in BASE.items()}
    edited[1]["C"] = "Answer"
    same = make_xlsx(tmp_path / "b.xlsx", edited)
    assert cg.compare(before, same, "Open items", column="C", include_header=True)["ok"] is True
    edited[1]["C"] = "Reply"
    moved = make_xlsx(tmp_path / "c.xlsx", edited)
    assert cg.compare(before, moved, "Open items", column="C", include_header=True)["ok"] is False


def test_cli_exit_codes(tmp_path):
    before = make_xlsx(tmp_path / "a.xlsx", BASE)
    edited = {k: dict(v) for k, v in BASE.items()}
    edited[2]["C"] = "Maybe"
    after = make_xlsx(tmp_path / "b.xlsx", edited)
    assert cg.main([before, before, "--sheet", "Open items", "--column", "C"]) == 0
    assert cg.main([before, after, "--sheet", "Open items", "--column", "C"]) == 1
    assert cg.main([before, after, "--sheet", "Nope", "--column", "C"]) == 2
    assert cg.main([before, str(tmp_path / "missing.xlsx"), "--sheet", "Open items", "--column", "C"]) == 2
    assert cg.main([before, after, "--sheet", "Open items"]) == 2
