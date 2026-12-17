"""Tests for change_sweep.py with synthetic Office files built in tmp_path."""

import json
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import change_sweep as cs  # noqa: E402

WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
SNS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def make_docx(path, body):
    xml = '<?xml version="1.0"?><w:document %s><w:body>%s</w:body></w:document>' % (WNS, body)
    with ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


def p(text):
    return "<w:p><w:r><w:t>%s</w:t></w:r></w:p>" % text


def make_xlsx(path):
    with ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml",
                   '<workbook %s %s><sheets><sheet name="Open items" sheetId="1" r:id="rId1"/>'
                   '<sheet name="Log" sheetId="2" r:id="rId2"/></sheets></workbook>' % (SNS, RNS))
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                   '<Relationship Id="rId2" Target="worksheets/sheet2.xml"/></Relationships>')
        z.writestr("xl/sharedStrings.xml",
                   '<sst %s><si><t>Person A</t></si><si><r><t>Contact: </t></r><r><t>Person A</t></r></si></sst>' % SNS)
        z.writestr("xl/worksheets/sheet1.xml",
                   '<worksheet %s><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c>'
                   '<c r="B3" t="s"><v>1</v></c></row></sheetData></worksheet>' % SNS)
        z.writestr("xl/worksheets/sheet2.xml",
                   '<worksheet %s><sheetData><row r="2"><c r="C2" t="inlineStr"><is><t>Model Z</t></is></c>'
                   '<c r="D2"><v>42</v></c></row></sheetData></worksheet>' % SNS)
    return path


def test_docx_paragraph_and_table_hits(tmp_path):
    body = (p("Intro") + p("Send to Person A today.")
            + "<w:tbl><w:tr><w:tc>" + p("person a") + "</w:tc></w:tr></w:tbl>")
    f = make_docx(tmp_path / "a.docx", body)
    r = cs.sweep([str(f)], ["Person A"], control="Intro")
    item = r["files"][str(f)]
    assert item["terms"]["Person A"]["count"] == 2
    assert item["terms"]["Person A"]["locations"] == ["document paragraph 2", "document paragraph 3"]
    assert item["control_ok"] is True


def test_docx_split_runs_and_textbox_not_double_counted(tmp_path):
    split = "<w:p><w:r><w:t>Person </w:t></w:r><w:r><w:t>A</w:t></w:r></w:p>"
    box = ("<w:p><w:r><w:t>Anchor</w:t></w:r><w:r><w:txbxContent>" + p("Boxed Person A")
           + "</w:txbxContent></w:r></w:p>")
    f = make_docx(tmp_path / "b.docx", split + box)
    r = cs.sweep([str(f)], ["Person A"])
    assert r["files"][str(f)]["terms"]["Person A"]["count"] == 2


def test_xlsx_cells_shared_inline_and_numbers(tmp_path):
    f = make_xlsx(tmp_path / "w.xlsx")
    r = cs.sweep([str(f)], ["Person A", "Model Z", "42", "absent"])
    t = r["files"][str(f)]["terms"]
    assert t["Person A"]["locations"] == ["Open items!A1", "Open items!B3"]
    assert t["Model Z"]["locations"] == ["Log!C2"]
    assert t["42"]["locations"] == ["Log!D2"]
    assert t["absent"]["count"] == 0


def test_text_files_and_missing_control(tmp_path):
    h = tmp_path / "q.html"
    h.write_text("<p>one</p>\n<p>Person A</p>\n", encoding="utf-8")
    c = tmp_path / "x.csv"
    c.write_text("a,b\nPerson A,Person A\n", encoding="utf-8")
    r = cs.sweep([str(h), str(c)], ["Person A"], control="never there")
    assert r["files"][str(h)]["terms"]["Person A"]["locations"] == ["line 2"]
    assert r["files"][str(c)]["terms"]["Person A"]["count"] == 2
    assert r["files"][str(h)]["control_ok"] is False


def test_bad_inputs_report_errors(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_text("not a zip", encoding="utf-8")
    other = tmp_path / "x.pdf"
    other.write_text("x", encoding="utf-8")
    r = cs.sweep([str(bad), str(other), str(tmp_path / "gone.txt")], ["a"])
    assert all("error" in v for v in r["files"].values())


def test_compare_before_after(tmp_path):
    f = make_docx(tmp_path / "a.docx", p("Person A") + p("Keep"))
    before = cs.sweep([str(f)], ["Person A"], control="Keep")
    make_docx(f, p("Person B") + p("Keep"))
    after = cs.sweep([str(f)], ["Person A"], control="Keep")
    rows = {t: (b, c, a) for _, t, b, c, a in cs.compare(before, after)}
    assert rows["Person A"] == (1, 1, 0)
    assert rows["Keep"] == (1, 0, 1)
    assert "found before" in cs.format_compare(cs.compare(before, after))


def test_cli_exit_codes_and_save(tmp_path):
    f = make_docx(tmp_path / "a.docx", p("Person A"))
    out = tmp_path / "before.json"
    base = [sys.executable, str(SCRIPTS / "change_sweep.py"), str(f)]
    ok = subprocess.run(base + ["--term", "Person A", "--control", "Person A", "--save", str(out)],
                        capture_output=True, text=True)
    assert ok.returncode == 0
    assert json.loads(out.read_text(encoding="utf-8"))["files"]
    bad = subprocess.run(base + ["--term", "x", "--control", "nope"], capture_output=True, text=True)
    assert bad.returncode == 1
    assert "CONTROL TERM NOT FOUND" in bad.stderr
