"""render-tracker-artifact.ps1: the page that am-markup-intake publishes as a claude.ai artifact.

The fixture tracker.schedules.json comes from the synthetic review set in this folder (no real project data).
Run: python -m pytest plugins/core/skills/am-markup-intake/tests/test_tracker_artifact.py -q
"""
import copy
import json
import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPT = SKILL / "scripts" / "render-tracker-artifact.ps1"
TEMPLATE = SKILL / "assets" / "tracker-artifact-template.html"
FIXTURE = HERE / "fixtures" / "tracker.schedules.json"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")

sys.path.insert(0, str(SKILL / "scripts"))
import consolidate as C  # noqa: E402

pytestmark = pytest.mark.skipif(POWERSHELL is None, reason="needs PowerShell")

ALLOWED_HOSTS = {"fonts.googleapis.com", "fonts.gstatic.com", "www.w3.org"}   # w3.org: the SVG namespace string
CAPABILITIES = {"db": {}, "user": {}, "comments": {"composer_only": True}, "downloads": True}


def run(*args):
    cmd = [POWERSHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT)] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=180)


def load_fixture():
    return json.loads(FIXTURE.read_text(encoding="utf-8-sig"))


def write_schedules(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


def build(tmp_path, data=None, name="page.html", extra=()):
    src = write_schedules(tmp_path / "tracker.schedules.json", data if data is not None else load_fixture())
    out = tmp_path / name
    r = run("-Json", src, "-Out", out, "-Title", "Markup tracker test", *extra)
    return r, out


def embedded_data(html):
    m = re.search(r'<script type="application/json" id="tracker-data">(.*?)</script>', html, re.S)
    assert m, "the data script is missing"
    return json.loads(m.group(1))


class Plain(HTMLParser):
    """Collect what a browser with no scripts shows from <div id="static">."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.in_script = False
        self.rows, self.row, self.text = [], None, []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script":
            self.in_script = True
        if self.depth:
            if tag == "div":
                self.depth += 1
            if tag == "tr":
                self.row = []
            if tag in ("td", "th") and self.row is not None:
                self.row.append("")
        elif tag == "div" and a.get("id") == "static":
            self.depth = 1

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False
        if not self.depth:
            return
        if tag == "div":
            self.depth -= 1
        if tag == "tr" and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.depth and not self.in_script:
            self.text.append(data)
            if self.row:
                self.row[-1] += data


def test_fixture_matches_the_consolidate_columns():
    # If consolidate.py changes its tracker columns, rebuild the fixture and check the page script.
    assert load_fixture()["schedules"][0]["columns"] == C.COLUMNS


def test_build_writes_a_complete_page(tmp_path):
    r, out = build(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    html = out.read_text(encoding="utf-8")
    assert not html.startswith("\ufeff")
    for marker in ("__PAGE_TITLE__", "__STATIC_HTML__", "__DATA_JSON__"):
        assert marker not in html
    assert "<title>Markup tracker test</title>" in html
    assert "am-tokens:start" in html and "am-theme:start" in html
    assert "CAPABILITIES: " + json.dumps(CAPABILITIES, separators=(",", ":")) in r.stdout
    data = embedded_data(html)
    assert len(data["rows"]) == 10
    assert data["title"] == "Markup tracker test"
    assert [r["n"] for r in data["rows"]] == [str(i) for i in range(1, 11)]
    first = data["rows"][0]
    assert first["sheet"] == "A101" and first["text"] == "Widen corridor to 6'-0\" clear."
    assert "CONFLICT" in first["flags"] and first["priority"] == "high"


def test_row_keys_are_unique_and_do_not_depend_on_the_row_number(tmp_path):
    r1, out1 = build(tmp_path, name="a.html")
    assert r1.returncode == 0
    keys1 = [r["key"] for r in embedded_data(out1.read_text(encoding="utf-8"))["rows"]]
    assert len(set(keys1)) == 10 and all(re.fullmatch(r"r[0-9a-f]{10}(-\d+)?", k) for k in keys1)

    shifted = load_fixture()
    for i, row in enumerate(shifted["schedules"][0]["rows"]):
        row[0] = str(i + 101)           # a new numbering
    r2, out2 = build(tmp_path, shifted, name="b.html")
    keys2 = [r["key"] for r in embedded_data(out2.read_text(encoding="utf-8"))["rows"]]
    assert keys2 == keys1

    edited = load_fixture()
    edited["schedules"][0]["rows"][3][3] = "Revise door 105A swing to open in."
    r3, out3 = build(tmp_path, edited, name="c.html")
    keys3 = [r["key"] for r in embedded_data(out3.read_text(encoding="utf-8"))["rows"]]
    assert keys3[3] != keys1[3] and keys3[:3] + keys3[4:] == keys1[:3] + keys1[4:]


def test_identical_rows_get_distinct_keys(tmp_path):
    data = load_fixture()
    data["schedules"][0]["rows"].append(copy.deepcopy(data["schedules"][0]["rows"][0]))
    r, out = build(tmp_path, data)
    assert r.returncode == 0
    keys = [x["key"] for x in embedded_data(out.read_text(encoding="utf-8"))["rows"]]
    assert len(keys) == 11 and len(set(keys)) == 11 and keys[10] == keys[0] + "-2"


HOSTILE = [
    "</script><script>window.pwned=1</script>",
    "<!-- <script>",
    "__DATA_JSON__ __STATIC_HTML__ __PAGE_TITLE__",
    '"quote" and \\back\\slash and <img src=x onerror=alert(1)> & ampersand',
    "line one\nline two\ttab\rcarriage",
    "separator \u2028 and \u2029 and caf\u00e9 \u4e2d\u6587",
    "=HYPERLINK(\"http://example.com\",\"x\")",
]


def test_hostile_row_text_stays_data(tmp_path):
    data = load_fixture()
    rows = data["schedules"][0]["rows"]
    for i, text in enumerate(HOSTILE):
        rows[i][3] = text
        rows[i][2] = "Room " + text
    r, out = build(tmp_path, data)
    assert r.returncode == 0, r.stdout + r.stderr
    html = out.read_text(encoding="utf-8")
    # The data script closes only once, and no row text can open a tag.
    assert html.count("</script>") == TEMPLATE.read_text(encoding="utf-8").count("</script>")
    got = embedded_data(html)["rows"]
    for i, text in enumerate(HOSTILE):
        assert got[i]["text"] == text and got[i]["location"] == "Room " + text
    body = html[html.index('<div class="static"'):html.index('<div id="app"')]
    assert "<script" not in body and "<img" not in body   # the text is there, escaped: &lt;script&gt;
    assert "&lt;/script&gt;" in body
    # Row text is never read as a template marker: the plain view writes "_" as an entity.
    assert "__" not in body
    assert html.count("<title>") == 1


def test_plain_view_lists_every_row_without_scripts(tmp_path):
    r, out = build(tmp_path)
    assert r.returncode == 0
    html = out.read_text(encoding="utf-8")
    p = Plain()
    p.feed(html)
    assert p.rows[0] == ["#", "Sheet", "Location", "Markup text (verbatim)", "Request (interpreted)", "Type", "Priority", "Next step", "Checks and flags"]
    assert len(p.rows) == 11
    assert p.rows[1][:2] == ["1", "A101"] and p.rows[1][3] == "Widen corridor to 6'-0\" clear."
    assert "Plain view" in "".join(p.text)
    # The scripts hide the plain view; no scripts means the app stays hidden.
    assert ".am-js .static { display: none; }" in html
    assert "html:not(.am-js) #app { display: none; }" in html


def test_page_loads_nothing_from_other_hosts(tmp_path):
    r, out = build(tmp_path)
    assert r.returncode == 0
    html = out.read_text(encoding="utf-8")
    hosts = set(re.findall(r"https?://([^/\"'\s)<>]+)", html))
    assert hosts <= ALLOWED_HOSTS, hosts - ALLOWED_HOSTS
    assert not re.search(r"<img[^>]+src=[\"']https?:", html)
    assert "fetch(" not in html and "XMLHttpRequest" not in html and "WebSocket" not in html
    # Images and fonts stay inline or on Google Fonts; every capability call goes through claude.use.
    for name in ("db", "user", "comments", "downloads"):
        assert "use('%s')" % name in html
    assert "window.claude.db" not in html


def test_page_declares_only_the_capabilities_it_uses(tmp_path):
    r, out = build(tmp_path)
    html = out.read_text(encoding="utf-8")
    used = set(re.findall(r"use\('(\w+)'\)", html))
    assert used == set(CAPABILITIES)
    assert "use('artifact')" not in html   # row state lives in db, so the page never republishes itself


def test_keys_file_maps_each_key_to_its_row(tmp_path):
    keys_path = tmp_path / "keys.json"
    r, out = build(tmp_path, extra=("-KeysOut", keys_path))
    assert r.returncode == 0, r.stdout + r.stderr
    keys = json.loads(keys_path.read_text(encoding="utf-8"))
    assert keys["kind"] == "am-artifact-row-keys"
    rows = embedded_data(out.read_text(encoding="utf-8"))["rows"]
    assert list(keys["rows"]) == [r["key"] for r in rows]
    assert keys["rows"][rows[2]["key"]] == {"n": "3", "sheet": "A101", "location": "Room 106, see 7/A503"}


def test_state_file_round_trip(tmp_path):
    state = tmp_path / "tracker.artifact.json"
    slug = "123E4567-E89B-12D3-A456-426614174000"
    r = run("-State", state, "-SaveState", "-Slug", slug, "-Version", "1700000000-abcd",
            "-Url", "https://claude.ai/artifact/abc", "-Title", "Markup tracker test")
    assert r.returncode == 0, r.stdout + r.stderr
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["slug"] == slug.lower() and saved["version"] == "1700000000-abcd"
    assert saved["url"] == "https://claude.ai/artifact/abc" and saved["capabilities"] == CAPABILITIES
    assert saved["kind"] == "am-artifact-state" and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", saved["publishedAt"])

    r2, _ = build(tmp_path, extra=("-State", state))
    assert r2.returncode == 0
    assert "STATE: republish slug=" + slug.lower() + " lastVersion=1700000000-abcd" in r2.stdout
    assert "get_artifact" in r2.stdout

    r3, _ = build(tmp_path, extra=("-State", tmp_path / "missing.json"))
    assert r3.returncode == 0 and "STATE: new artifact" in r3.stdout


def test_state_file_refuses_bad_input(tmp_path):
    state = tmp_path / "s.json"
    assert run("-State", state, "-SaveState", "-Slug", "not-a-uuid", "-Version", "v1").returncode == 1
    good = "123e4567-e89b-12d3-a456-426614174000"
    assert run("-State", state, "-SaveState", "-Slug", good, "-Version", "").returncode == 1
    assert run("-State", state, "-SaveState", "-Slug", good, "-Version", "v1", "-Url", "http://claude.ai/x").returncode == 1
    assert not state.exists()


def test_broken_state_file_means_new_artifact(tmp_path):
    state = tmp_path / "tracker.artifact.json"
    state.write_text("{not json", encoding="utf-8")
    r, _ = build(tmp_path, extra=("-State", state))
    assert r.returncode == 0 and "STATE: new artifact" in r.stdout


@pytest.mark.parametrize("make,expect", [
    (lambda d: d.update(kind="schedule-list"), "not a schedules file"),
    (lambda d: d["schedules"][0].update(name="Other"), "no table named 'Action tracker'"),
    (lambda d: d["schedules"][0].update(columns=["#", "Sheet", "Where"]), "no column for 'text'"),
])
def test_bad_input_exits_1(tmp_path, make, expect):
    data = load_fixture()
    make(data)
    r, out = build(tmp_path, data)
    assert r.returncode == 1 and expect in r.stdout
    assert not out.exists()


def test_missing_and_damaged_input_exit_1(tmp_path):
    assert run("-Json", tmp_path / "none.json", "-Out", tmp_path / "x.html").returncode == 1
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert run("-Json", bad, "-Out", tmp_path / "x.html").returncode == 1
    assert run("-Out", tmp_path / "x.html").returncode == 1
    assert not (tmp_path / "x.html").exists()


def test_columns_are_found_by_name_so_a_hand_made_table_works(tmp_path):
    data = {"kind": "schedules", "schedules": [{"name": "Action tracker",
            "columns": ["Next step", "#", "Sheet", "Markup text (verbatim)"],
            "rows": [["Model change -> am-safe-change", "1", "A200", "Move wall"], ["Drawing edit", "2", "A200", "Add note"]]}]}
    r, out = build(tmp_path, data)
    assert r.returncode == 0, r.stdout + r.stderr
    rows = embedded_data(out.read_text(encoding="utf-8"))["rows"]
    assert [(x["n"], x["sheet"], x["text"], x["next"]) for x in rows] == [
        ("1", "A200", "Move wall", "Model change -> am-safe-change"), ("2", "A200", "Add note", "Drawing edit")]
    assert "2 model changes" not in r.stdout and "1 model changes" in r.stdout


def test_an_empty_tracker_still_builds(tmp_path):
    data = load_fixture()
    data["schedules"][0]["rows"] = []
    r, out = build(tmp_path, data)
    assert r.returncode == 0 and "WARN" in r.stdout
    assert embedded_data(out.read_text(encoding="utf-8"))["rows"] == []


def test_script_is_ascii_only():
    # Windows PowerShell 5.1 reads a script with no byte order mark as ANSI.
    assert SCRIPT.read_bytes().isascii()
