"""Tests for scripts/lib/handoff.py, its schema and its copies. Offline, synthetic data only.

Run: py -3 -m pytest scripts/tests/test_handoff.py -q
"""
import datetime
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "scripts" / "lib" / "handoff.py"
SCHEMA = ROOT / "providers" / "shared" / "handoff.schema.json"
FIXTURE = ROOT / "plugins" / "core" / "skills" / "am-markup-intake" / "tests" / "fixtures" / "visual-records.json"
CONSOLIDATE = ROOT / "plugins" / "core" / "skills" / "am-markup-intake" / "scripts" / "consolidate.py"


def _load(path, name="handoff_under_test"):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


H = _load(SRC, "handoff_under_test")
BSI = _load(ROOT / "scripts" / "build-skill-index.py", "build_skill_index_for_handoff")


def _handoff_skills():
    out = []
    for s in BSI.find_skills(ROOT):
        meta = s["meta"] or {}
        if BSI.words(meta.get("produces")) or BSI.words(meta.get("consumes")):
            out.append(s)
    return out


HANDOFF_SKILLS = _handoff_skills()
COPIES = [(ROOT / s["path"]).parent / "scripts" / "handoff.py" for s in HANDOFF_SKILLS]


def run_cli(script, args, runs):
    env = dict(os.environ, AM_RUNS_DIR=str(runs))
    p = subprocess.run([sys.executable, str(script)] + [str(a) for a in args],
                       capture_output=True, text=True, env=env)
    return p.returncode, p.stdout, p.stderr


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setenv("AM_RUNS_DIR", str(tmp_path / "runs"))
    return tmp_path / "runs"


def at(sec):
    return datetime.datetime(2026, 12, 13, 9, 30, sec, tzinfo=datetime.timezone.utc)


def good(**kw):
    env = H.build_envelope("am-model-health", "findings", [{"check": "warnings", "severity": "BAD",
                           "count": 3, "element_ids": [1, 2, 3]}], now=at(0))
    env.update(kw)
    return env


# --- round trip ---------------------------------------------------------------

def test_write_read_round_trip(runs, tmp_path):
    items = [{"check": "warnings", "severity": "BAD", "count": 3, "element_ids": [1, 2, 3]}]
    f = tmp_path / "report.json"
    f.write_text("{}")
    path = H.write("am-model-health", "findings", items, files=[str(f)], app="revit",
                   document_id="Project A", next_skills="am-safe-change am-issue-board", now=at(5))
    assert Path(path).name == "handoff.json"
    assert Path(path).parent.name == "20261213-093005-am-model-health"
    assert Path(path).parent.parent == runs
    data, problems = H.read(path)
    assert problems == []
    assert data["schema"] == "archi-magic/handoff@1"
    assert data["skill"] == "am-model-health"
    assert data["created"] == "2026-12-13T09:30:05Z"
    assert data["kind"] == "findings"
    assert data["items"] == items
    assert data["files"] == [str(f.resolve())] or data["files"] == [os.path.abspath(str(f))]
    assert data["next"] == ["am-safe-change", "am-issue-board"]
    assert data["source"]["app"] == "revit"


def test_cli_write_read_show_latest(runs, tmp_path):
    items = tmp_path / "items.json"
    items.write_text(json.dumps([{"id": 1, "sheet": "A101", "ref": "r", "text_hash": "sha256:x", "status": "open"}]))
    rc, out, err = run_cli(SRC, ["write", "--skill", "am-markup-intake", "--kind", "tracker",
                                 "--items", items, "--file", tmp_path / "t.json", "--app", "revit",
                                 "--document-id", "Project A", "--next", "am-safe-change am-issue-board"], runs)
    assert rc == 0, err
    path = out.strip()
    assert Path(path).is_file()
    rc, out, _ = run_cli(SRC, ["read", path], runs)
    assert rc == 0 and json.loads(out)["kind"] == "tracker"
    rc, out, _ = run_cli(SRC, ["show", path], runs)
    assert rc == 0 and "tracker" in out
    rc, out, _ = run_cli(SRC, ["latest", "--kind", "tracker"], runs)
    assert rc == 0 and out.strip() == path


def test_runs_dir_override_and_default(monkeypatch, tmp_path):
    monkeypatch.setenv("AM_RUNS_DIR", str(tmp_path / "x"))
    assert H.runs_dir() == str(tmp_path / "x")
    monkeypatch.delenv("AM_RUNS_DIR")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    assert H.runs_dir() == os.path.join(str(tmp_path / "local"), "archi-magic", "runs")


def test_same_second_does_not_overwrite(runs):
    a = H.write("am-model-health", "findings", [], now=at(1))
    b = H.write("am-model-health", "findings", [], now=at(1))
    assert a != b and Path(a).is_file() and Path(b).is_file()


# --- privacy ------------------------------------------------------------------

def test_document_hash_has_no_title_or_path(runs):
    title = "Example Building B"
    path = "D:/models/Example Building B.rvt"
    p = H.write("am-model-health", "findings", [], document_id=title + "|" + path, now=at(2))
    raw = Path(p).read_text(encoding="utf-8")
    assert "Example" not in raw and "models" not in raw and ".rvt" not in raw
    data = json.loads(raw)
    expect = "sha256:" + hashlib.sha256((title + "|" + path).encode("utf-8")).hexdigest()
    assert data["source"]["document"] == expect


def test_no_document_id_gives_null(runs):
    p = H.write("am-model-health", "findings", [], now=at(3))
    assert json.loads(Path(p).read_text())["source"]["document"] is None


# --- validation ---------------------------------------------------------------

def _write_raw(tmp_path, obj):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(obj) if not isinstance(obj, str) else obj)
    return p


def test_wrong_schema(tmp_path):
    _, problems = H.read(_write_raw(tmp_path, good(schema="other@1")))
    assert any("wrong schema" in x for x in problems)


def test_unknown_kind(tmp_path):
    _, problems = H.read(_write_raw(tmp_path, good(kind="made-up")))
    assert any("unknown kind" in x for x in problems)


def test_items_not_a_list(tmp_path):
    _, problems = H.read(_write_raw(tmp_path, good(items={"a": 1})))
    assert problems == ["items is not a list"]


def test_too_many_items(tmp_path):
    _, problems = H.read(_write_raw(tmp_path, good(items=[0] * (H.MAX_ITEMS + 1))))
    assert any("too many items" in x for x in problems)
    _, problems = H.read(_write_raw(tmp_path, good(items=[0] * H.MAX_ITEMS)))
    assert problems == []


def test_file_over_5_mb(tmp_path):
    p = tmp_path / "big.json"
    p.write_text(json.dumps(good(items=["x" * 1000] * 6000)))
    assert p.stat().st_size > 5 * 1024 * 1024
    data, problems = H.read(p)
    assert data is None and problems == ["file over 5 MB"]


def test_missing_and_unknown_envelope_keys(tmp_path):
    env = good()
    del env["next"]
    env["extra"] = 1
    _, problems = H.read(_write_raw(tmp_path, env))
    assert "missing envelope key: next" in problems
    assert "unknown envelope key: extra" in problems


def test_one_line_per_problem_and_exit_2(runs, tmp_path):
    env = good(schema="x", kind="y", items="z")
    p = _write_raw(tmp_path, env)
    rc, out, err = run_cli(SRC, ["read", p], runs)
    assert rc == 2 and out == ""
    lines = err.strip().splitlines()
    assert len(lines) == 3
    rc, _, err = run_cli(SRC, ["show", _write_raw(tmp_path, "not json")], runs)
    assert rc == 2 and len(err.strip().splitlines()) == 1


def test_source_and_list_types(tmp_path):
    _, problems = H.read(_write_raw(tmp_path, good(source={"app": "revit", "document": "C:/p.rvt", "title": "t"})))
    assert any("source.document" in x for x in problems)
    assert any("unknown source key: title" in x for x in problems)
    _, problems = H.read(_write_raw(tmp_path, good(files=[1], next="am-x")))
    assert "files must be a list of strings" in problems and "next must be a list of strings" in problems


def test_write_refuses_bad_input(runs):
    with pytest.raises(ValueError):
        H.write("am-x", "nope", [])
    with pytest.raises(ValueError):
        H.write("am-x", "findings", [0] * (H.MAX_ITEMS + 1))
    with pytest.raises(ValueError):
        H.write("am-x", "findings", ["x" * 1000] * 6000)
    assert not runs.exists()


def test_cli_write_bad_kind_exit_2(runs, tmp_path):
    items = tmp_path / "i.json"
    items.write_text("[]")
    rc, _, err = run_cli(SRC, ["write", "--skill", "am-x", "--kind", "nope", "--items", items], runs)
    assert rc == 2 and "unknown kind" in err


# --- latest -------------------------------------------------------------------

def test_latest_order_and_filters(runs):
    a = H.write("am-model-health", "findings", [], now=at(1))
    b = H.write("am-markup-intake", "tracker", [], now=at(2))
    c = H.write("am-model-health", "findings", [], now=at(3))
    assert H.latest() == c
    assert H.latest(kind="tracker") == b
    assert H.latest(skill="am-model-health") == c
    assert H.latest(kind="findings", skill="am-markup-intake") is None
    assert a != c


def test_latest_none(runs, tmp_path):
    assert H.latest() is None
    rc, out, _ = run_cli(SRC, ["latest"], runs)
    assert rc == 1 and out.strip() == "none"
    # a broken file is skipped, not returned
    bad = runs / "20991231-000000-am-x"
    bad.mkdir(parents=True)
    (bad / "handoff.json").write_text("{}")
    assert H.latest() is None


# --- show ---------------------------------------------------------------------

def test_show_output(runs):
    items = [{"id": i, "sheet": "A101"} for i in range(15)]
    p = H.write("am-markup-intake", "tracker", items, files=["/tmp/tracker.json"],
                next_skills="am-safe-change", now=at(9))
    data, _ = H.read(p)
    text = H.show_text(data)
    assert "kind:     tracker" in text and "skill:    am-markup-intake" in text
    assert "items:    15" in text
    assert "id=9, sheet=A101" in text and "id=10," not in text
    assert "and 5 more" in text
    assert "tracker.json" in text and "next:     am-safe-change" in text
    assert len([ln for ln in text.splitlines() if ln.startswith("  ")]) == 11


# --- schema file ----------------------------------------------------------------

def test_schema_kind_enum_equals_python_set():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    assert set(schema["properties"]["kind"]["enum"]) == set(H.KINDS)
    assert set(schema["required"]) == set(H.ENVELOPE_KEYS)
    assert schema["properties"]["schema"]["const"] == H.SCHEMA
    assert schema["properties"]["items"]["maxItems"] == H.MAX_ITEMS


# --- copies and skill wiring ------------------------------------------------------

def test_handoff_skills_list_is_non_empty():
    assert len(HANDOFF_SKILLS) >= 27


@pytest.mark.parametrize("skill", HANDOFF_SKILLS, ids=lambda s: s["name"])
def test_every_producing_or_consuming_skill_has_handoff_script_and_doc(skill):
    skill_dir = (ROOT / skill["path"]).parent
    copy = skill_dir / "scripts" / "handoff.py"
    doc = skill_dir / "references" / "handoff.md"
    assert copy.is_file(), "%s is missing scripts/handoff.py" % skill["name"]
    assert copy.read_bytes() == SRC.read_bytes(), "%s scripts/handoff.py differs from source" % skill["name"]
    assert doc.is_file(), "%s is missing references/handoff.md" % skill["name"]
    assert doc.read_text(encoding="utf-8").strip(), "%s references/handoff.md is empty" % skill["name"]
    assert "references/handoff.md" in skill["text"], "%s SKILL.md does not point to references/handoff.md" % skill["name"]


# --- offline chain: tracker -> hand-off -> am-safe-change copy ------------------

def test_chain_tracker_to_safe_change(runs, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    tracker = work / "tracker.json"
    p = subprocess.run([sys.executable, str(CONSOLIDATE), str(FIXTURE), "--out", str(tracker)],
                       capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    tracker_data = json.loads(tracker.read_text(encoding="utf-8"))
    n_items = len(tracker_data["items"])
    assert n_items > 0
    writer = ROOT / "plugins" / "core" / "skills" / "am-markup-intake" / "scripts" / "handoff.py"
    reader = ROOT / "plugins" / "revit" / "skills" / "am-safe-change" / "scripts" / "handoff.py"
    items = work / "items.json"
    rc, _, err = run_cli(writer, ["tracker-items", tracker, "--out", items], runs)
    assert rc == 0, err
    rc, out, err = run_cli(writer, ["write", "--skill", "am-markup-intake", "--kind", "tracker",
                                    "--items", items, "--file", tracker, "--file", work / "tracker.csv",
                                    "--app", "revit", "--document-id", "Project A",
                                    "--next", "am-safe-change am-issue-board"], runs)
    assert rc == 0, err
    path = out.strip()
    rc, out, _ = run_cli(reader, ["latest", "--kind", "tracker"], runs)
    assert rc == 0 and out.strip() == path
    rc, out, err = run_cli(reader, ["read", path], runs)
    assert rc == 0, err
    data = json.loads(out)
    assert data["kind"] == "tracker" and len(data["items"]) == n_items
    assert set(data["items"][0]) == {"id", "sheet", "ref", "text_hash", "status"}
    assert all(i["text_hash"].startswith("sha256:") for i in data["items"])
    # the verbatim review text is not in the hand-off
    first_text = tracker_data["items"][0]["text"]
    assert first_text not in Path(path).read_text(encoding="utf-8")
    rc, out, _ = run_cli(reader, ["show", path], runs)
    assert rc == 0
    assert "kind:     tracker" in out and "am-safe-change am-issue-board" in out
    assert "items:    %d" % n_items in out
