# -*- coding: utf-8 -*-
"""Tests for scripts/source_table.py. All data is invented (example.com)."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import source_table as st  # noqa: E402

HEADER = "title,link,published,source type,access,last checked,summary\n"


def write(tmp_path, name, body, header=HEADER):
    p = tmp_path / name
    p.write_text(header + body, encoding="utf-8")
    return str(p)


GOOD = (
    "Exam guide,https://example.com/guide/,2025-01-31,official,free,2026-12-01,Scope of the exam.\n"
    "Study blog,https://blog.example.org/post,unknown,community,free,2026-12-01,Personal notes.\n"
)


def test_validate_clean(tmp_path, capsys):
    assert st.main(["validate", write(tmp_path, "a.csv", GOOD)]) == 0
    assert "OK" in capsys.readouterr().out


def test_validate_reports_each_problem_with_row(tmp_path, capsys):
    body = (
        "Ok,https://example.com/a,2025-01-31,official,free,2026-12-01,fine\n"
        "Bad date,https://example.com/b,31/01/2025,official,free,2026-12-01,x\n"
        "Bad type,https://example.com/c,2025-02-30,vendor,gratis,2026-12-01,x\n"
        "Bad link,ftp://example.com/d,unknown,community,paid,never,x\n"
    )
    rc = st.main(["validate", write(tmp_path, "b.csv", body)])
    out = capsys.readouterr().out
    assert rc == 1
    assert "row 1:" not in out
    assert "row 2: published" in out
    assert "row 3: published" in out  # 2025-02-30 is not a real date
    assert "row 3: source_type" in out
    assert "row 3: access" in out
    assert "row 4: link" in out
    assert "row 4: last_checked" in out


def test_validate_duplicate_link(tmp_path, capsys):
    body = GOOD + "Again,HTTPS://EXAMPLE.com/guide?utm_source=x,unknown,official,free,2026-12-02,Same page.\n"
    assert st.main(["validate", write(tmp_path, "c.csv", body)]) == 1
    assert "row 3: duplicate of row 1" in capsys.readouterr().out


def test_bad_input_exit_2(tmp_path, capsys):
    assert st.main(["validate", str(tmp_path / "missing.csv")]) == 2
    p = tmp_path / "x.csv"
    p.write_text("title,link\nA,https://example.com\n", encoding="utf-8")
    assert st.main(["validate", str(p)]) == 2
    assert "missing columns" in capsys.readouterr().err
    j = tmp_path / "x.json"
    j.write_text("{not json", encoding="utf-8")
    assert st.main(["validate", str(j)]) == 2


def test_json_input(tmp_path):
    rows = [{"title": "A", "link": "https://example.com/a", "published": "unknown",
             "source_type": "official", "access": "paid", "last_checked": "2026-12-01",
             "summary": "s"}]
    p = tmp_path / "t.json"
    p.write_text(json.dumps({"sources": rows}), encoding="utf-8")
    assert st.main(["validate", str(p)]) == 0


@pytest.mark.parametrize("a,b", [
    ("https://Example.COM/Path/", "https://example.com/Path"),
    ("https://example.com/a?utm_source=x&id=2", "https://example.com/a?id=2"),
    ("http://example.com/a#top", "https://example.com/a"),
    ("https://example.com/a?UTM_medium=m", "https://example.com/a"),
])
def test_normalize_url_same(a, b):
    assert st.normalize_url(a) == st.normalize_url(b)


def test_normalize_url_different():
    assert st.normalize_url("https://example.com/a?id=1") != st.normalize_url("https://example.com/a?id=2")
    assert st.normalize_url("https://example.com/a") != st.normalize_url("https://example.org/a")


def test_dedupe_keeps_first(tmp_path):
    body = GOOD + "Again,https://example.com/guide?utm_campaign=z,unknown,official,free,2026-12-02,Same.\n"
    src = write(tmp_path, "d.csv", body)
    out = str(tmp_path / "out.csv")
    assert st.main(["dedupe", src, "-o", out]) == 0
    rows = st.load_table(out)
    assert [r["title"] for r in rows] == ["Exam guide", "Study blog"]


def test_render_sections_and_sort(tmp_path):
    body = (
        "Zeta paper,https://example.com/z,2024-05-01,community,free,2026-12-01,z\n"
        "alpha notes,https://example.org/a,unknown,community,free,2026-12-01,a\n"
        "Official B,https://example.com/b,2024-01-01,official,paid,2026-12-01,b | pipe\n"
        "Official A,https://example.com/oa,2024-01-01,official,free,2026-12-01,a\n"
    )
    out = tmp_path / "lib.md"
    assert st.main(["render", write(tmp_path, "e.csv", body), "-o", str(out), "--title", "Library"]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Library")
    assert text.index("## Official sources") < text.index("## Community sources")
    official, community = text.split("## Community sources")
    assert official.index("Official A") < official.index("Official B")
    assert community.index("alpha notes") < community.index("Zeta paper")
    assert "Zeta paper" not in official
    assert "b \\| pipe" in text


def test_render_empty_section(tmp_path):
    body = "Only official,https://example.com/o,unknown,official,free,2026-12-01,o\n"
    out = tmp_path / "o.md"
    st.main(["render", write(tmp_path, "f.csv", body), "-o", str(out)])
    assert "None yet." in out.read_text(encoding="utf-8")


def test_render_refuses_bad_table(tmp_path):
    body = "Bad,https://example.com/o,unknown,other,free,2026-12-01,o\n"
    out = tmp_path / "o.md"
    assert st.main(["render", write(tmp_path, "g.csv", body), "-o", str(out)]) == 1
    assert not out.exists()


def test_diff_added_removed_rechecked_once(tmp_path, capsys):
    old = write(tmp_path, "old.csv",
                "Keep,https://example.com/keep,unknown,official,free,2026-12-01,k\n"
                "Gone,https://example.com/gone,unknown,community,free,2026-12-01,g\n"
                "Again,https://example.com/again,unknown,community,free,2026-12-01,r\n")
    new = write(tmp_path, "new.csv",
                "Keep,https://example.com/keep/,unknown,official,free,2026-12-01,k\n"
                "Again,https://example.com/again?utm_source=a,unknown,community,free,2026-12-05,r\n"
                "Fresh,https://example.com/fresh,2026-11-30,official,paid,2026-12-05,f\n"
                "Fresh copy,https://example.com/fresh?utm_medium=m,2026-11-30,official,paid,2026-12-05,f\n")
    assert st.main(["diff", old, new, "--date", "2026-12-05"]) == 0
    out = capsys.readouterr().out
    assert "# Daily note 2026-12-05" in out
    added = out.split("## Added")[1].split("## Removed")[0]
    removed = out.split("## Removed")[1].split("## Re-checked")[0]
    rechecked = out.split("## Re-checked")[1]
    assert added.startswith(" (1)")
    assert added.count("Fresh") == 1
    assert "Fresh copy" not in out
    assert "Gone" in removed and "Keep" not in removed
    assert "Again" in rechecked and "2026-12-05" in rechecked
    assert "Keep" not in rechecked and "Keep" not in added


def test_diff_bad_date(tmp_path):
    p = write(tmp_path, "h.csv", GOOD)
    assert st.main(["diff", p, p, "--date", "tomorrow"]) == 2
