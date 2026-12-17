# -*- coding: utf-8 -*-
"""Tests for distill_sessions.py (issue #431). Fixtures live in tmp_path only."""

import io
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)

import decisions as d  # noqa: E402
import distill_sessions as ds  # noqa: E402

T1 = "2026-11-18T09:00:00.000Z"
T2 = "2026-11-18T09:30:00.000Z"


def ev(kind, content, ts=T1, **extra):
    r = {"type": kind, "timestamp": ts, "message": {"role": kind, "content": content}}
    r.update(extra)
    return r


def write(path, events, meta=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with io.open(str(path), "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    if meta is not None:
        with io.open(str(path)[:-len(".jsonl")] + ".meta.json", "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
    return str(path)


@pytest.fixture
def projects(tmp_path):
    root = tmp_path / "projects"
    a = root / "folder-a"
    write(a / "11111111-aaaa.jsonl", [
        {"type": "summary", "summary": "Door marks", "timestamp": T1},
        ev("user", "Always use the room number as the mark.", T1),
        ev("assistant", "ok", T1),
        ev("user", "meta text", T1, isMeta=True),
        ev("user", "side text", T1, isSidechain=True),
        ev("user", "<command-name>/x</command-name>", T1),
        ev("user", "Caveat: local command", T1),
        ev("user", [{"type": "text", "text": "output <local-command-stdout>x"}], T1),
        ev("user", [{"type": "tool_result", "tool_use_id": "q",
                     "content": "User has answered your questions: use 5 mm."}], T2),
        ev("user", [{"type": "tool_result", "tool_use_id": "q2", "content": "plain output"}], T2),
        ev("user", "This session is being continued from a previous one. " + "x" * 4000, T2),
    ])
    write(a / "22222222-bbbb.jsonl", [ev("user", "Scout prompt", T1)],
          meta={"agentType": "archi-magic:" + "am-feedback-scout"})
    write(a / "33333333-cccc" / "subagents" / "agent-x.jsonl",
          [ev("user", "subfolder text", T1)])
    b = root / "folder-b"
    write(b / "44444444-dddd.jsonl", [ev("user", "word %d " % i * 20, T1) for i in range(300)] + [ev("user", "last words", T2)])
    write(b / "55555555-eeee.jsonl", [ev("user", "old session", "2026-01-02T09:00:00Z")])
    write(b / "66666666-ffff.jsonl", [ev("assistant", "no user text", T1)])
    return str(root)


def plan(projects, out, *extra):
    return ds.main(["plan", "--out", str(out), "--projects", projects] + list(extra))


def test_plan_extracts_and_filters(projects, tmp_path, capsys):
    out = tmp_path / "work"
    assert plan(projects, out) == 0
    text = capsys.readouterr().out
    assert "Sessions: 3" in text
    assert "scout transcript" in text and "no user messages" in text
    files = sorted(os.listdir(str(out / "extracts")))
    assert files == ["folder-a_11111111.txt", "folder-b_44444444.txt", "folder-b_55555555.txt"]
    a = io.open(str(out / "extracts" / files[0]), encoding="utf-8").read()
    assert "TITLE: Door marks" in a and "PROJECT: folder-a" in a
    assert "[2026-11-18T09:00] Always use the room number" in a
    assert "[ANSWER] User has answered" in a
    assert "[COMPACTION SUMMARY] This session" in a
    for gone in ("meta text", "side text", "<command-", "Caveat", "local-command", "plain output", "subfolder text"):
        assert gone not in a
    assert "USER_MESSAGES: 3" in a


def test_compaction_summary_is_cut_at_3000(projects, tmp_path):
    out = tmp_path / "work"
    plan(projects, out)
    a = io.open(str(out / "extracts" / "folder-a_11111111.txt"), encoding="utf-8").read()
    line = [l for l in a.splitlines() if "COMPACTION" in l][0]
    assert line.count("x") <= 3000


def test_huge_body_is_cut_in_the_middle(projects, tmp_path):
    out = tmp_path / "work"
    plan(projects, out, "--max-chars", "5000")
    b = io.open(str(out / "extracts" / "folder-b_44444444.txt"), encoding="utf-8").read()
    assert ds.CUT_MARK in b
    assert "last words" in b
    assert len(b) < 5500


def test_since_and_skip(projects, tmp_path, capsys):
    out = tmp_path / "work"
    plan(projects, out, "--since", "2026-06-01", "--skip", "11111111-aaaa")
    text = capsys.readouterr().out
    assert "Sessions: 1" in text
    assert "older than --since" in text and "listed in --skip" in text


def test_batches_by_size_and_plan_json(projects, tmp_path):
    out = tmp_path / "work"
    plan(projects, out, "--max-chars", "5000", "--batch-chars", "6000")
    p = json.load(io.open(str(out / "plan.json"), encoding="utf-8"))
    assert len(p["batches"]) >= 2
    assert sorted(i["batch"] for i in p["sessions"])[0] == "01"
    listed = []
    for b in p["batches"]:
        listed += io.open(b["list"], encoding="utf-8").read().split()
    assert len(listed) == 3
    assert all(os.path.isfile(x) for x in listed)


def test_rerun_keeps_outputs(projects, tmp_path):
    out = tmp_path / "work"
    plan(projects, out)
    keep = out / "out-01.json"
    keep.write_text("[]", encoding="utf-8")
    plan(projects, out)
    assert keep.exists()


def test_status_done_invalid_pending(projects, tmp_path, capsys):
    out = tmp_path / "work"
    plan(projects, out, "--max-chars", "5000", "--batch-chars", "1000")
    capsys.readouterr()
    assert ds.main(["status", "--out", str(out)]) == 3
    (out / "out-01.json").write_text("[]", encoding="utf-8")
    (out / "out-02.json").write_text("{not json", encoding="utf-8")
    (out / "out-03.json").write_text('{"a": 1}', encoding="utf-8")
    assert ds.main(["status", "--out", str(out)]) == 3
    text = capsys.readouterr().out
    assert "batch 01: DONE" in text
    assert "batch 02: INVALID - not valid JSON" in text
    assert "batch 03: INVALID - JSON is dict, not an array" in text
    for n in ("01", "02", "03"):
        (out / ("out-%s.json" % n)).write_text("[]", encoding="utf-8")
    assert ds.main(["status", "--out", str(out)]) == 0


def test_status_without_plan_is_an_error(tmp_path, capsys):
    assert ds.main(["status", "--out", str(tmp_path / "none")]) == 2
    assert "plan" in capsys.readouterr().out


def cand(**over):
    c = {"scope": "general", "rule": "Check the mark before the tag.", "trigger": "tagging",
         "evidence": "user said so", "keys": {"task": "tagging"}, "confidence": "medium",
         "source": "folder-a_11111111", "note": ""}
    c.update(over)
    return c


def test_merge_drops_duplicates_existing_and_invalid(projects, tmp_path, capsys, monkeypatch):
    out = tmp_path / "work"
    plan(projects, out, "--max-chars", "5000", "--batch-chars", "1000")
    store = tmp_path / "store"
    monkeypatch.setenv(d.ENV_DIR, str(store))
    known = d.make_record("general", "Known  rule here.", "t", "e", "high", keys={"task": "x"})
    d.append(d.office_file(str(store)), known)
    retired = d.make_record("general", "Retired rule here.", "t", "e", "high", keys={"task": "x"})
    retired["status"] = "retired"
    d.append(d.office_file(str(store)), retired)
    before = io.open(d.office_file(str(store)), encoding="utf-8").read()
    json.dump([cand(), cand(rule="  CHECK the mark   before the tag. "), cand(rule="Known rule   HERE."),
               cand(rule="Retired rule here."),
               cand(scope="code", rule="Keep 5 mm clearance.", clause="Sec 1"),
               "text"],
              io.open(str(out / "out-01.json"), "w", encoding="utf-8"))
    json.dump([cand(scope="project", project="Model A", rule="Same rule text.")],
              io.open(str(out / "out-02.json"), "w", encoding="utf-8"))
    (out / "out-03.json").write_text("broken", encoding="utf-8")
    capsys.readouterr()
    assert ds.main(["merge", "--out", str(out)]) == 0
    res = json.load(io.open(str(out / "candidates.json"), encoding="utf-8"))
    rules = sorted(c["rule"] for c in res["candidates"])
    assert rules == ["Check the mark before the tag.", "Retired rule here.", "Same rule text."]
    assert res["dropped_duplicates"] == 1
    assert res["dropped_existing"] == 1
    assert len(res["invalid"]) == 2
    assert any("unit" in i["error"] for i in res["invalid"])
    assert io.open(d.office_file(str(store)), encoding="utf-8").read() == before
    text = capsys.readouterr().out
    assert "general: 2" in text and "project: 1" in text


def test_extract_redacts_credentials(tmp_path):
    p = write(tmp_path / "p" / "f" / "s1.jsonl",
              [ev("user", "token is password=hunter2hunter2 ok")])
    info = ds.extract_session(p)
    assert "hunter2hunter2" not in "\n".join(info["lines"])
