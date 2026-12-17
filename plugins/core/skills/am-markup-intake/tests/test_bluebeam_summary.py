# -*- coding: utf-8 -*-
"""Tests for bluebeam_summary.py. All data here is made up (no real markups)."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)

import bluebeam_summary as B  # noqa: E402
import consolidate as C  # noqa: E402

CSV_TEXT = (
    'Subject,Page Label,Author,Date,Status,Layer,Comments,Id,Parent,Space,Spec Section\r\n'
    'Cloud,A101,Reviewer One,10/15/2026 9:30:00 AM,None,Markups,"Check the sample door tag.\r\nSecond line.",id-1,,Sheet,08 11 00\r\n'
    'Callout,A101,Reviewer Two,2026-10-16 14:05:00,Accepted,Markups,"Widen sample corridor, 6 ft.",id-2,,Sheet,\r\n'
    'Reply,A101,Reviewer Two,10/16/2026 2:10:00 PM,Completed,Markups,Agreed with the sample note.,id-3,id-1,Sheet,\r\n'
    'Text Box,A102,Reviewer One,,None,,Café sample – “quoted”,id-4,,Sheet,\r\n'
)

XML_TEXT = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<MarkupSummary>\n'
    '  <Markups>\n'
    '    <Markup Id="x1" PageLabel="A101" Page="1">\n'
    '      <Subject>Cloud</Subject><Author>Reviewer One</Author>\n'
    '      <Comments>Check the sample door tag.</Comments>\n'
    '      <Date>10/15/2026 9:30:00 AM</Date><Status>None</Status>\n'
    '      <Layer>Markups</Layer><Spec>08 11 00</Spec>\n'
    '      <Markup Id="x2" PageLabel="A101" Page="1">\n'
    '        <Subject>Reply</Subject><Author>Reviewer Two</Author>\n'
    '        <Comments>Agreed with the sample note.</Comments>\n'
    '      </Markup>\n'
    '    </Markup>\n'
    '    <Markup Id="x3" PageLabel="A102" Page="2">\n'
    '      <Subject>Callout</Subject><Author>Reviewer Two</Author>\n'
    '      <Comments>Add sample dimension.</Comments>\n'
    '    </Markup>\n'
    '  </Markups>\n'
    '</MarkupSummary>\n'
)


def write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def by_id(doc):
    return dict((a["id"], a) for a in doc["annotations"])


def check_csv_doc(doc):
    ann = by_id(doc)
    assert doc["kind"] == "pdf-annotations"
    assert doc["source"] == "bluebeam-summary"
    assert [a["id"] for a in doc["annotations"]] == ["id-1", "id-2", "id-3", "id-4"]
    a = ann["id-1"]
    assert a["subject"] == "Cloud"
    assert a["markupType"] == "cloud"
    assert a["author"] == "Reviewer One"
    assert a["text"] == "Check the sample door tag.\r\nSecond line."  # verbatim, line break kept
    assert a["date"] == "2026-10-15T09:30:00"
    assert a["status"] == "None"
    assert a["layer"] == "Markups"
    assert a["pageLabel"] == "A101"
    assert a["rect"] is None
    assert a["extras"] == {"Space": "Sheet", "Spec Section": "08 11 00"}
    assert ann["id-2"]["date"] == "2026-10-16T14:05:00"
    assert ann["id-2"]["text"] == "Widen sample corridor, 6 ft."
    assert ann["id-2"]["status"] == "Accepted"
    assert ann["id-3"]["inReplyTo"] == "id-1"
    assert ann["id-1"]["inReplyTo"] == ""
    assert ann["id-4"]["text"] == u"Café sample – “quoted”"
    assert ann["id-4"]["date"] == ""
    assert "Spec Section" not in ann["id-4"]["extras"]  # empty extras are dropped


def test_csv_utf8_with_bom(tmp_path):
    p = write(tmp_path, "s.csv", b"\xef\xbb\xbf" + CSV_TEXT.encode("utf-8"))
    doc = B.read_summary(p)
    assert doc["format"] == "csv"
    check_csv_doc(doc)


def test_csv_utf8_without_bom(tmp_path):
    p = write(tmp_path, "s.csv", CSV_TEXT.encode("utf-8"))
    check_csv_doc(B.read_summary(p))


def test_csv_utf16_with_bom(tmp_path):
    p = write(tmp_path, "s.csv", CSV_TEXT.encode("utf-16"))  # adds a BOM
    check_csv_doc(B.read_summary(p))


def test_csv_utf16_le_without_bom(tmp_path):
    p = write(tmp_path, "s.csv", CSV_TEXT.encode("utf-16-le"))
    check_csv_doc(B.read_summary(p))


def test_csv_semicolon_and_tab_delimiters(tmp_path):
    for d in (";", "\t"):
        text = (
            "Subject{d}Author{d}Comments{d}Id{d}Parent\r\n"
            "Cloud{d}Reviewer One{d}Sample note{d}a1{d}\r\n"
            "Reply{d}Reviewer Two{d}Sample answer{d}a2{d}a1\r\n"
        ).format(d=d)
        doc = B.read_summary(write(tmp_path, "d.csv", text.encode("utf-8")))
        ann = by_id(doc)
        assert ann["a2"]["inReplyTo"] == "a1"
        assert ann["a1"]["text"] == "Sample note"


def test_csv_title_line_before_header_is_skipped(tmp_path):
    text = "Markup Summary export\r\nSubject,Author,Comments\r\nCloud,A,Sample note\r\n"
    doc = B.read_summary(write(tmp_path, "t.csv", text.encode("utf-8")))
    assert len(doc["annotations"]) == 1
    assert doc["annotations"][0]["id"] == "bb-1"  # no id column: made-up id


def test_unknown_extra_columns_are_kept_and_header_case_is_ignored(tmp_path):
    text = "SUBJECT,author,Comments,Custom Column 7,Cost\r\nCloud,A,Sample note,Value 7,12\r\n"
    a = B.read_summary(write(tmp_path, "e.csv", text.encode("utf-8")))["annotations"][0]
    assert a["subject"] == "Cloud" and a["author"] == "A"
    assert a["extras"] == {"Custom Column 7": "Value 7", "Cost": "12"}


def test_page_columns(tmp_path):
    text = "Subject,Comments,Page Index,Page Label\r\nCloud,Sample note,0,A101\r\nCloud,Other,2,A103\r\n"
    doc = B.read_summary(write(tmp_path, "p.csv", text.encode("utf-8")))
    assert [a["page"] for a in doc["annotations"]] == [1, 3]  # Page Index is 0-based
    assert doc["pageCount"] == 3
    assert [p["sheetCandidates"] for p in doc["pages"]] == [["A101"], ["A103"]]
    text = "Subject,Comments,Page\r\nCloud,Sample note,4\r\n"
    assert B.read_summary(write(tmp_path, "q.csv", text.encode("utf-8")))["annotations"][0]["page"] == 4


def test_label_only_page(tmp_path):
    text = "Subject,Comments,Page Label\r\nCloud,Sample note,Level 1 Plan\r\n"
    a = B.read_summary(write(tmp_path, "l.csv", text.encode("utf-8")))["annotations"][0]
    assert a["page"] == "Level 1 Plan" and a["pageLabel"] == "Level 1 Plan"


def test_xml(tmp_path):
    for enc in ("utf-8", "utf-16"):
        doc = B.read_summary(write(tmp_path, "s.xml", XML_TEXT.encode(enc)))
        assert doc["format"] == "xml"
        ann = by_id(doc)
        assert sorted(ann) == ["x1", "x2", "x3"]
        assert ann["x2"]["inReplyTo"] == "x1"  # nested markup = reply
        assert ann["x1"]["inReplyTo"] == ""
        assert ann["x3"]["inReplyTo"] == ""
        assert ann["x1"]["text"] == "Check the sample door tag."
        assert ann["x1"]["date"] == "2026-10-15T09:30:00"
        assert ann["x1"]["page"] == 1 and ann["x3"]["page"] == 2
        assert ann["x1"]["extras"] == {"Spec": "08 11 00"}


def test_xml_with_attributes_and_namespace(tmp_path):
    text = ('<Summary xmlns="urn:example:sample"><Item Subject="Cloud" Author="A" Comments="Sample note" '
            'Id="n1"/><Item Subject="Reply" Author="B" Comments="Sample answer" Id="n2" Parent="n1"/></Summary>')
    ann = by_id(B.read_summary(write(tmp_path, "n.xml", text.encode("utf-8"))))
    assert ann["n2"]["inReplyTo"] == "n1" and ann["n1"]["text"] == "Sample note"


def test_dump_lines_and_dictionary_of_markups(tmp_path):
    lines = (
        'Ready\r\n'
        '{"id":"m1","subject":"Cloud","comment":"Sample note","author":"A","page":"0","datecreated":"2026-10-15T09:30:00",'
        '"layer":"L1","parent":"","custom":"x"}\r\n'
        "{'id':'m2','subject':'Reply','comment':'Sample answer','author':'B','page':'0','parent':'m1'}\r\n"
        'Ready\r\n'
    )
    doc = B.read_summary(write(tmp_path, "d.txt", lines.encode("utf-8")))
    assert doc["format"] == "dump"
    ann = by_id(doc)
    assert ann["m2"]["inReplyTo"] == "m1"
    assert ann["m1"]["page"] == 1  # dump "page" is an index
    assert ann["m1"]["date"] == "2026-10-15T09:30:00"
    assert ann["m1"]["layer"] == "L1"
    assert ann["m1"]["extras"] == {"custom": "x"}
    keyed = '{"k1":{"subject":"Cloud","comment":"Sample note"},"k2":{"subject":"Callout","comment":"Other"}}'
    ids = [a["id"] for a in B.read_summary(write(tmp_path, "k.txt", keyed.encode("utf-8")))["annotations"]]
    assert ids == ["k1", "k2"]


@pytest.mark.parametrize("data", [b"", b"\xef\xbb\xbf", b"Hello, world\r\nnothing here\r\n", b"<a><b/></a>"])
def test_bad_input_raises(tmp_path, data):
    with pytest.raises(ValueError):
        B.read_summary(write(tmp_path, "bad.csv", data))


def test_cli(tmp_path):
    p = write(tmp_path, "s.csv", b"\xef\xbb\xbf" + CSV_TEXT.encode("utf-8"))
    out = str(tmp_path / "o.json")
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "bluebeam_summary.py"), p, "--json", out],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert r.returncode == 0, r.stderr
    with open(out, "rb") as f:
        raw = f.read()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert len(json.loads(raw.decode("utf-8"))["annotations"]) == 4
    r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "bluebeam_summary.py"), str(tmp_path / "none.csv")],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert r.returncode == 1


def test_consolidate_reads_the_output_and_attaches_the_reply(tmp_path):
    p = write(tmp_path, "s.csv", CSV_TEXT.encode("utf-8"))
    doc = B.read_summary(p)
    out = tmp_path / "annots-1.json"
    out.write_text(json.dumps(doc), encoding="utf-8")
    recs = C.load_records([str(out)])
    assert len(recs) == 4
    assert [r["inReplyTo"] for r in recs] == ["", "", "id-1", ""]
    assert recs[0]["sheet"] == "A101"
