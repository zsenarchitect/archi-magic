# -*- coding: utf-8 -*-
"""Tests for scripts/pdf_text.py and the "not opened" access value. No real PDF or network."""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import pdf_text as pt  # noqa: E402
import source_table as st  # noqa: E402


def test_parse_pages():
    assert pt.parse_pages(None) == (None, None)
    assert pt.parse_pages("3") == (3, 3)
    assert pt.parse_pages("2-7") == (2, 7)


@pytest.mark.parametrize("bad", ["0", "5-2", "a", "1-2-3"])
def test_parse_pages_bad(bad):
    with pytest.raises(ValueError):
        pt.parse_pages(bad)


def test_first_method_with_text_wins():
    calls = []

    def one(path, first, last):
        calls.append("one")
        return "hello"

    def two(path, first, last):
        calls.append("two")
        return "other"

    assert pt.extract("x.pdf", methods=(("one", one), ("two", two))) == ("one", "hello")
    assert calls == ["one"]


def test_falls_back_when_first_gives_nothing():
    methods = (("one", lambda p, f, l: None), ("two", lambda p, f, l: "  \n"),
               ("three", lambda p, f, l: "text"))
    assert pt.extract("x.pdf", methods=methods) == ("three", "text")


def test_no_method_gives_text():
    assert pt.extract("x.pdf", methods=(("one", lambda p, f, l: None),)) == (None, "")


def test_main_missing_file(tmp_path):
    assert pt.main([str(tmp_path / "none.pdf")]) == 2


def test_main_writes_output(tmp_path, monkeypatch, capsys):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(pt, "METHODS", (("fake", lambda p, f, l: "page text"),))
    monkeypatch.setattr(pt, "extract",
                        lambda path, first=None, last=None: ("fake", "page text"))
    out = tmp_path / "a.txt"
    assert pt.main([str(pdf), "-o", str(out)]) == 0
    assert out.read_text(encoding="utf-8") == "page text"
    assert "Method: fake" in capsys.readouterr().out


def test_main_no_text_exit_1(tmp_path, monkeypatch):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    monkeypatch.setattr(pt, "extract", lambda path, first=None, last=None: (None, ""))
    assert pt.main([str(pdf)]) == 1


def test_not_opened_access_is_valid(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text(
        "title,link,published,source_type,access,last_checked,summary\n"
        "Forum post,https://forum.example.com/t/1,unknown,community,not opened,2026-12-01,"
        "From a search snippet. Site refused the fetch.\n", encoding="utf-8")
    assert st.main(["validate", str(p)]) == 0
