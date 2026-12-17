import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import sheet_revision_input as sri  # noqa: E402


def sheet(number, name="Floor Plan Level 1", placeholder=False, ident=None):
    return {"id": str(ident or abs(hash(number)) % 10**6 + 1), "number": number, "name": name,
            "placeholder": placeholder}


MODEL = [sheet("A101", "Floor Plan Level 1", ident=1), sheet("A102", "Roof Plan", ident=2),
         sheet("a-103", "Sections", ident=3), sheet("A104", "Placeholder", True, ident=4)]


def test_parse_plain_column_with_spaces_header_and_blank_lines():
    entries = sri.parse_sheet_list("Sheet Number\r\n A101 \r\n\r\nA102\t\r\nA103 \n")
    assert [e["number"] for e in entries] == ["A101", "A102", "A103"]
    assert entries[0]["raw"] == " A101 " and entries[1]["raw"] == "A102"


def test_parse_two_column_paste_keeps_titles_and_commas_in_titles():
    entries = sri.parse_sheet_list("A101\tFloor plan, level 1\nA102\tRoof Plan")
    assert entries[0]["title"] == "Floor plan, level 1" and entries[1]["number"] == "A102"


def test_parse_comma_separated_numbers_on_one_line():
    assert [e["number"] for e in sri.parse_sheet_list("A101, A102;A103")] == ["A101", "A102", "A103"]
    assert [e["number"] for e in sri.parse_sheet_list("Roof Plan, A102")] == ["Roof Plan, A102"]


def test_match_is_trimmed_and_case_insensitive_and_uses_the_model_number():
    report = sri.match_sheets(sri.parse_sheet_list(" a101 \nA-103\nA999\n"), MODEL)
    assert [row["number"] for row in report["matched"]] == ["A101", "a-103"]
    assert report["missing"] == ["A999"] and report["numbers_with_spaces"] == 1
    assert report["needs_decision"] is True


def test_duplicates_are_reported_once_and_matched_once():
    report = sri.match_sheets(sri.parse_sheet_list("A101\n a101\nA102"), MODEL)
    assert report["duplicates"] == [{"number": "A101", "count": 2}]
    assert [row["number"] for row in report["matched"]] == ["A101", "A102"]
    assert report["needs_decision"] is True


def test_placeholder_is_left_out_and_reported():
    report = sri.match_sheets(sri.parse_sheet_list("A104"), MODEL)
    assert report["matched"] == [] and report["placeholders"] == ["A104"]


def test_small_title_differences_pass_and_large_ones_need_a_decision():
    text = "A101\tFLOOR PLAN - LEVEL 1\nA102\tRoof Plan Overall\nA-103\tDoor hardware schedule"
    report = sri.match_sheets(sri.parse_sheet_list(text), MODEL)
    assert [row["number"] for row in report["large_title_differences"]] == ["a-103"]
    assert report["minor_title_differences"] == 1  # Roof Plan Overall
    assert report["needs_decision"] is True


def test_clean_list_needs_no_decision():
    report = sri.match_sheets(sri.parse_sheet_list("A101\nA102"), MODEL)
    assert report["needs_decision"] is False and report["numbers"] == ["A101", "A102"]
    assert "No problem found" in sri.format_match_report(report)


def test_model_numbers_that_differ_only_by_case_are_flagged():
    report = sri.match_sheets(sri.parse_sheet_list("A101"), MODEL + [sheet("a101", ident=9)])
    assert report["ambiguous_model_numbers"] == ["a101"] and report["needs_decision"] is True


def test_inventory_loader_unescapes_ironpython_text():
    BS = chr(92)
    record = {"response": {"result": {"escaped": True, "count": 1, "sheets": [
        {"id": 5, "number": "A1", "name": "Caf" + BS + "u00e9 " + BS + BS + " plan", "placeholder": False}]}}}
    assert sri.load_inventory(record)[0]["name"] == "Caf" + chr(0xe9) + " " + BS + " plan"


def make_preview(count):
    before, after, steps = [], [], []
    for n in range(count):
        key = str(1000 + n)
        label = [key, "A%03d" % n, "Sheet %d" % n]
        has = n % 5 == 0
        before.append(label + [has, has])
        after.append(label + [True, True])
        if not has:
            steps.append({"sheet_id": key})
    return {"before": before, "after": after, "steps": steps, "warnings": [],
            "intent": {"operation": "add"}, "revision": {"description": "Issue", "sequence": 3}}


def test_pages_cover_every_sheet_once():
    preview = make_preview(140)
    rows, summary = sri.preview_rows(preview)
    assert summary == {"sheets": 140, "change": 112, "same": 28, "warnings": 0}
    seen = []
    pages = sri.page_rows(rows, 1, 25)[1]["pages"]
    assert pages == 6
    for page in range(1, pages + 1):
        chunk, info = sri.page_rows(rows, page, 25)
        seen.extend(row["id"] for row in chunk)
        assert info["total"] == 140
    assert sorted(seen) == sorted(row["id"] for row in rows) and len(seen) == 140


def test_page_text_has_counts_and_tells_about_more_pages():
    text = sri.format_preview_page(make_preview(60), 2, 25)
    assert "60 sheets: 48 change, 12 already match" in text
    assert "Page 2 of 3, sheets 26 to 50 of 60." in text and "next page" in text
    assert "next page" not in sri.format_preview_page(make_preview(60), 3, 25)


def test_bad_page_numbers_are_refused():
    with pytest.raises(ValueError):
        sri.format_preview_page(make_preview(10), 2, 25)
    with pytest.raises(ValueError):
        sri.page_rows([], 0, 25)


def test_command_line_match_and_pages(tmp_path):
    (tmp_path / "list.txt").write_text(" A101 \nA999\n", encoding="utf-8")
    (tmp_path / "inventory.json").write_text(json.dumps({"sheets": MODEL}), encoding="utf-8")
    (tmp_path / "preview.json").write_text(json.dumps(make_preview(30)), encoding="utf-8")
    script = str(SCRIPTS / "sheet_revision_input.py")
    match = subprocess.run([sys.executable, script, "match", str(tmp_path / "list.txt"),
                            str(tmp_path / "inventory.json")], capture_output=True, text=True)
    assert match.returncode == 0 and "NOT IN THE MODEL (1): A999" in match.stdout
    pages = subprocess.run([sys.executable, script, "pages", str(tmp_path / "preview.json"), "--page", "2"],
                           capture_output=True, text=True)
    assert pages.returncode == 0 and "Page 2 of 2" in pages.stdout
    bad = subprocess.run([sys.executable, script, "pages", str(tmp_path / "preview.json"), "--page", "9"],
                         capture_output=True, text=True)
    assert bad.returncode == 2
