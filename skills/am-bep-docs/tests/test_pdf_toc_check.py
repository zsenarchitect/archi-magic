"""Tests for pdf_toc_check.py. The PDF and the .docx are built in tmp_path."""

from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

pytest.importorskip("pypdf")

SCRIPTS = Path(__file__).parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import pdf_toc_check as tc  # noqa: E402

WNS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def make_pdf(path, pages):
    """Write a plain PDF. pages is a list of line lists. Each line is its own text row."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for lines in pages:
        content = "BT /F1 12 Tf 14 TL 50 740 Td " + " ".join(
            "(%s) Tj T*" % line.replace("(", "[").replace(")", "]") for line in lines) + " ET"
        page_no = len(objects) + 1
        kids.append("%d 0 R" % page_no)
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       "/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % (page_no + 1))
        objects.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    objects[1] = "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(kids), len(pages))
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += ("%d 0 obj\n%s\nendobj\n" % (number, body)).encode("latin-1")
    xref = len(out)
    out += ("xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)).encode("ascii")
    for offset in offsets:
        out += ("%010d 00000 n \n" % offset).encode("ascii")
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)).encode("ascii")
    Path(path).write_bytes(out)
    return str(path)


def make_docx(path, headings):
    styles = ('<w:styles %s><w:style w:styleId="Heading1"><w:name w:val="heading 1"/></w:style>'
              '<w:style w:styleId="Heading2"><w:name w:val="heading 2"/></w:style>'
              '<w:style w:styleId="BodyText"><w:name w:val="Body Text"/></w:style></w:styles>' % WNS)
    body = ""
    for style, text in headings:
        body += '<w:p><w:pPr><w:pStyle w:val="%s"/></w:pPr><w:r><w:t>%s</w:t></w:r></w:p>' % (style, text)
    document = '<w:document %s><w:body>%s</w:body></w:document>' % (WNS, body)
    with ZipFile(path, "w") as z:
        z.writestr("word/document.xml", document)
        z.writestr("word/styles.xml", styles)
    return str(path)


HEADINGS = [("Heading1", "Introduction"), ("Heading1", "Appendix 2"), ("Heading2", "Member list"),
            ("BodyText", "Not a heading")]


def good_pages():
    return [
        ["Contents", "Introduction ........ 2", "Appendix 2 ........ 3", "Member list ........ 3"],
        ["Introduction", "Some text."],
        ["Appendix 2", "Member list", "More text."],
    ]


def test_headings_from_styles(tmp_path):
    f = make_docx(tmp_path / "a.docx", HEADINGS)
    assert tc.docx_headings(f) == [(1, "Introduction"), (1, "Appendix 2"), (2, "Member list")]
    assert tc.docx_headings(f, max_level=1) == [(1, "Introduction"), (1, "Appendix 2")]


def test_all_match(tmp_path):
    d = make_docx(tmp_path / "a.docx", HEADINGS)
    p = make_pdf(tmp_path / "a.pdf", good_pages())
    r = tc.check(d, p, page_offset=0)
    assert r["pages"] == 3
    assert [x["status"] for x in r["rows"]] == ["ok"] * 3, r
    assert r["ok"] is True


def test_wrong_page_is_reported(tmp_path):
    pages = good_pages()
    pages[0][2] = "Appendix 2 ........ 2"
    r = tc.check(make_docx(tmp_path / "a.docx", HEADINGS), make_pdf(tmp_path / "a.pdf", pages))
    row = [x for x in r["rows"] if x["heading"] == "Appendix 2"][0]
    assert row["status"] == "wrong page" and row["toc_page"] == 2 and row["actual_page"] == 3
    assert r["ok"] is False and "Appendix 2: wrong page" in r["problems"]


def test_heading_missing_in_body_and_in_toc(tmp_path):
    pages = good_pages()
    pages[2] = ["Member list", "More text."]
    pages[0] = ["Contents", "Introduction ........ 2", "Member list ........ 3"]
    r = tc.check(make_docx(tmp_path / "a.docx", HEADINGS), make_pdf(tmp_path / "a.pdf", pages))
    status = {x["heading"]: x["status"] for x in r["rows"]}
    assert status["Appendix 2"] == "no table of contents entry"
    assert status["Introduction"] == "ok"


def test_page_offset_for_cover_pages(tmp_path):
    pages = [["Cover"]] + good_pages()
    pages[1] = ["Contents", "Introduction ........ 2", "Appendix 2 ........ 3", "Member list ........ 3"]
    r = tc.check(make_docx(tmp_path / "a.docx", HEADINGS), make_pdf(tmp_path / "a.pdf", pages), page_offset=1)
    assert r["ok"] is True, r


def test_expected_page_count(tmp_path):
    d = make_docx(tmp_path / "a.docx", HEADINGS)
    p = make_pdf(tmp_path / "a.pdf", good_pages())
    assert tc.check(d, p, expect_pages=3)["ok"] is True
    assert tc.check(d, p, expect_pages=4)["ok"] is False


def test_cli_exit_codes(tmp_path):
    d = make_docx(tmp_path / "a.docx", HEADINGS)
    p = make_pdf(tmp_path / "a.pdf", good_pages())
    assert tc.main([d, p]) == 0
    bad = make_pdf(tmp_path / "b.pdf", [["Contents", "Introduction ........ 5"], ["Introduction"]])
    assert tc.main([d, bad]) == 1
    assert tc.main([d, str(tmp_path / "missing.pdf")]) == 2
