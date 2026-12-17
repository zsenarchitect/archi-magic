"""Tests for docx_table_rows.py on synthetic Word files in tmp_path."""

import json
from pathlib import Path
import sys

import pytest

docx = pytest.importorskip("docx")
from docx.shared import Pt, RGBColor  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import docx_table_rows as dt  # noqa: E402


def make_doc(path, empty_cell=False):
    doc = docx.Document()
    doc.add_paragraph("Before table")
    table = doc.add_table(rows=1, cols=3)
    for i, h in enumerate(["Name", "Role", "Phone"]):
        table.rows[0].cells[i].text = h
    for n in range(3):
        cells = table.add_row().cells
        for i, v in enumerate(["Person %d" % n, "Role %d" % n, "555-000%d" % n]):
            if empty_cell and n == 0 and i == 2:
                continue
            run = cells[i].paragraphs[0].add_run(v)
            run.font.size = Pt(8)
            run.font.color.rgb = RGBColor(255, 0, 0)
            run.font.underline = True
    doc.add_paragraph("After table")
    doc.save(str(path))
    return str(path)


def test_replaces_rows_and_copies_format(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    out = tmp_path / "out.docx"
    r = dt.replace_rows(src, str(out), 1, [["A", "B", "C"], ["D", "E", "F"]])
    assert r == {"rows_before": 4, "rows_after": 3}
    t = docx.Document(str(out)).tables[0]
    assert [c.text for c in t.rows[0].cells] == ["Name", "Role", "Phone"]
    assert [c.text for c in t.rows[2].cells] == ["D", "E", "F"]
    run = t.rows[1].cells[0].paragraphs[0].runs[0]
    assert run.font.size == Pt(8)
    assert run.font.color.rgb is None and run.font.underline is None


def test_input_file_unchanged_and_other_text_kept(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    before = Path(src).read_bytes()
    out = tmp_path / "out.docx"
    dt.replace_rows(src, str(out), 1, [["A", "B", "C"]])
    assert Path(src).read_bytes() == before
    texts = [p.text for p in docx.Document(str(out)).paragraphs]
    assert texts[0] == "Before table" and texts[-1] == "After table"


def test_empty_cell_takes_format_from_neighbor(tmp_path):
    src = make_doc(tmp_path / "in.docx", empty_cell=True)
    out = tmp_path / "out.docx"
    dt.replace_rows(src, str(out), 1, [["A", "B", "C"]])
    run = docx.Document(str(out)).tables[0].rows[1].cells[2].paragraphs[0].runs[0]
    assert run.text == "C" and run.font.size == Pt(8)


def test_multiline_text_becomes_line_breaks(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    out = tmp_path / "out.docx"
    dt.replace_rows(src, str(out), 1, [["A", "B", "C1\nC2"]])
    cell = docx.Document(str(out)).tables[0].rows[1].cells[2]
    assert cell.text == "C1\nC2"


def test_zero_rows_leaves_header_only(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    out = tmp_path / "out.docx"
    r = dt.replace_rows(src, str(out), 1, [])
    assert r["rows_after"] == 1


def test_refuses_wrong_cell_count_and_table(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    out = str(tmp_path / "out.docx")
    with pytest.raises(dt.RowError):
        dt.replace_rows(src, out, 1, [["A", "B"]])
    with pytest.raises(dt.RowError):
        dt.replace_rows(src, out, 2, [["A", "B", "C"]])
    assert not Path(out).exists()


def test_refuses_same_file(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    with pytest.raises(dt.RowError):
        dt.replace_rows(src, src, 1, [["A", "B", "C"]])


def test_refuses_merged_template_row(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    d = docx.Document(src)
    d.tables[0].rows[1].cells[0].merge(d.tables[0].rows[1].cells[1])
    d.save(src)
    with pytest.raises(dt.RowError):
        dt.replace_rows(src, str(tmp_path / "out.docx"), 1, [["A", "B", "C"]])


def test_refuses_text_box_in_template_cell(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    d = docx.Document(src)
    p = d.tables[0].rows[1].cells[0].paragraphs[0]._p
    box = OxmlElement("w:txbxContent")
    box.append(OxmlElement("w:p"))
    p.append(box)
    d.save(src)
    with pytest.raises(dt.RowError) as err:
        dt.replace_rows(src, str(tmp_path / "out.docx"), 1, [["A", "B", "C"]])
    assert "text box" in str(err.value)


def test_cli_json_and_csv(tmp_path):
    src = make_doc(tmp_path / "in.docx")
    rows = tmp_path / "rows.json"
    rows.write_text(json.dumps([["A", "B", "C"]]), encoding="utf-8")
    assert dt.main([src, str(tmp_path / "o1.docx"), "--rows", str(rows)]) == 0
    csv_file = tmp_path / "rows.csv"
    csv_file.write_text("A,B,C\nD,E,F\n", encoding="utf-8")
    assert dt.main([src, str(tmp_path / "o2.docx"), "--rows", str(csv_file)]) == 0
    assert len(docx.Document(str(tmp_path / "o2.docx")).tables[0].rows) == 3
    assert dt.main([src, str(tmp_path / "o3.docx"), "--rows", str(tmp_path / "missing.json")]) == 2
