# -*- coding: utf-8 -*-
"""Tests for scripts/run_log.py (local run log, provenance).

Run: python -m pytest plugins/revit/skills/am-safe-change/tests -q
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import run_log  # noqa: E402


def append(root, time, txn="Agent: Add notes", **extra):
    argv = ["append", "--root", str(root), "--time", time, "--model", "Model A",
            "--transaction", txn, "--recipe", "detail-views"]
    for key, value in extra.items():
        for item in (value if isinstance(value, list) else [value]):
            argv += ["--" + key.replace("_", "-"), item]
    return run_log.main(argv)


def test_round_trip(tmp_path, capsys):
    root = tmp_path / "runs"
    rc = append(root, "2026-12-04T10:00:00Z", created="101,102", changed="7",
                view="Legend A", sheet="Sheet 1")
    assert rc == 0
    assert "2026-12.jsonl" in capsys.readouterr().out
    records = run_log.find_records(str(root), query="legend a")
    assert len(records) == 1
    rec = records[0]
    assert rec["time"] == "2026-12-04T10:00:00Z"
    assert rec["model"] == "Model A"
    assert rec["transaction"] == "Agent: Add notes"
    assert rec["created"] == {"count": 2, "ids": [101, 102]}
    assert rec["changed"]["count"] == 1
    assert rec["deleted"]["count"] == 0
    assert rec["views"] == ["Legend A"] and rec["sheets"] == ["Sheet 1"]


def test_month_rollover(tmp_path):
    root = tmp_path / "runs"
    append(root, "2026-11-30T23:59:00Z", txn="Agent: Old")
    append(root, "2026-12-01T00:01:00Z", txn="Agent: New")
    assert sorted(os.listdir(str(root))) == ["2026-11.jsonl", "2026-12.jsonl"]
    found = run_log.find_records(str(root))
    assert [r["transaction"] for r in found] == ["Agent: New", "Agent: Old"]


def test_malformed_line_skipped(tmp_path):
    root = tmp_path / "runs"
    append(root, "2026-12-04T10:00:00Z")
    path = root / "2026-12.jsonl"
    with open(str(path), "a", encoding="utf-8") as handle:
        handle.write("{not json\n[1, 2]\n\n")
    append(root, "2026-12-05T10:00:00Z", txn="Agent: Second")
    assert len(run_log.find_records(str(root))) == 2


def test_long_line_skipped(tmp_path):
    root = tmp_path / "runs"
    append(root, "2026-12-04T10:00:00Z", txn="Agent: Before")
    path = root / "2026-12.jsonl"
    big = json.dumps({"time": "2026-12-04T11:00:00Z", "transaction": "Agent: Huge",
                      "pad": "x" * (run_log.MAX_LINE_BYTES * 3)})
    with open(str(path), "a", encoding="utf-8") as handle:
        handle.write(big + "\n")
    append(root, "2026-12-05T10:00:00Z", txn="Agent: After")
    names = [r["transaction"] for r in run_log.find_records(str(root))]
    assert names == ["Agent: After", "Agent: Before"]


def test_find_by_id_and_transaction(tmp_path, capsys):
    root = tmp_path / "runs"
    append(root, "2026-12-04T10:00:00Z", txn="Agent: Legend notes", created="5001,5002")
    append(root, "2026-12-05T10:00:00Z", txn="Agent: Renumber", changed="6001")
    by_id = run_log.find_records(str(root), element_id=5002)
    assert [r["transaction"] for r in by_id] == ["Agent: Legend notes"]
    by_txn = run_log.find_records(str(root), transaction="renum")
    assert [r["transaction"] for r in by_txn] == ["Agent: Renumber"]
    capsys.readouterr()
    assert run_log.main(["find", "--root", str(root), "6001"]) == 0
    out = capsys.readouterr().out
    assert "Agent: Renumber" in out and "Legend notes" not in out
    assert run_log.main(["find", "--root", str(root), "no such text"]) == 1


def test_agent_text_flag_shows(tmp_path, capsys):
    root = tmp_path / "runs"
    append(root, "2026-12-04T10:00:00Z", agent_text=["code_text", "standard_text"])
    out = capsys.readouterr().out
    assert "written by the agent" in out
    run_log.main(["find", "--root", str(root), "Add notes"])
    out = capsys.readouterr().out
    assert "AGENT-WRITTEN TEXT: code_text, standard_text" in out


def test_no_flag_no_warning(tmp_path, capsys):
    append(tmp_path / "runs", "2026-12-04T10:00:00Z")
    assert "written by the agent" not in capsys.readouterr().out


def test_limit_and_cap(tmp_path):
    root = tmp_path / "runs"
    for day in range(1, 6):
        append(root, "2026-12-0%dT10:00:00Z" % day, txn="Agent: Run %d" % day)
    found = run_log.find_records(str(root), limit=2)
    assert [r["transaction"] for r in found] == ["Agent: Run 5", "Agent: Run 4"]
    assert len(run_log.find_records(str(root), limit=10 ** 6)) == 5


def test_ids_capped_count_exact(tmp_path):
    root = tmp_path / "runs"
    ids = ",".join(str(i) for i in range(1000, 1000 + run_log.MAX_IDS + 50))
    append(root, "2026-12-04T10:00:00Z", created=ids)
    rec = run_log.find_records(str(root))[0]
    assert rec["created"]["count"] == run_log.MAX_IDS + 50
    assert len(rec["created"]["ids"]) == run_log.MAX_IDS
    assert rec["created"]["ids_truncated"] is True


def test_bad_input(tmp_path):
    root = tmp_path / "runs"
    assert append(root, "2026-12-04T10:00:00Z", created="abc") == 2
    assert append(root, "2026-12-04T10:00:00Z", agent_text="Bad Kind!") == 2


def test_find_missing_root(tmp_path):
    assert run_log.find_records(str(tmp_path / "none")) == []


def test_unique_ids_stored_from_plain_map(tmp_path):
    root = tmp_path / "runs"
    uid_file = tmp_path / "unique-ids.json"
    uid_file.write_text(json.dumps({"101": "abc-0001", "102": "abc-0002"}), encoding="utf-8")
    assert append(root, "2026-12-04T10:00:00Z", created="101,102", unique_ids=str(uid_file)) == 0
    rec = run_log.find_records(str(root), element_id=101)[0]
    assert rec["unique_ids"] == {"count": 2, "map": {"101": "abc-0001", "102": "abc-0002"}}


def test_unique_ids_from_read_values_result_in_envelope(tmp_path):
    root = tmp_path / "runs"
    uid_file = tmp_path / "reread.json"
    inner = {"columns": ["ElementId"], "rows": [[7]], "unique_ids": {"7": "abc-0007"}}
    uid_file.write_text(json.dumps({"status": "ok", "result": json.dumps(inner)}), encoding="utf-8")
    assert append(root, "2026-12-04T10:00:00Z", changed="7", unique_ids=str(uid_file)) == 0
    rec = run_log.find_records(str(root), element_id=7)[0]
    assert rec["unique_ids"]["map"] == {"7": "abc-0007"}


def test_unique_ids_capped_count_exact(tmp_path):
    root = tmp_path / "runs"
    uid_file = tmp_path / "unique-ids.json"
    big = dict((str(i), "uid-%d" % i) for i in range(1, run_log.MAX_IDS + 6))
    uid_file.write_text(json.dumps(big), encoding="utf-8")
    assert append(root, "2026-12-04T10:00:00Z", created="1", unique_ids=str(uid_file)) == 0
    rec = run_log.find_records(str(root), element_id=1)[0]
    assert rec["unique_ids"]["count"] == run_log.MAX_IDS + 5
    assert len(rec["unique_ids"]["map"]) == run_log.MAX_IDS
    assert rec["unique_ids"]["map_truncated"] is True


def test_unique_ids_bad_file(tmp_path, capsys):
    root = tmp_path / "runs"
    uid_file = tmp_path / "bad.json"
    uid_file.write_text(json.dumps({"x": "abc"}), encoding="utf-8")
    assert append(root, "2026-12-04T10:00:00Z", created="1", unique_ids=str(uid_file)) == 2
    assert "bad --unique-ids entry" in capsys.readouterr().err
    assert append(root, "2026-12-04T10:00:00Z", created="1",
                  unique_ids=str(tmp_path / "missing.json")) == 2


def test_no_unique_ids_key_without_flag(tmp_path):
    root = tmp_path / "runs"
    assert append(root, "2026-12-04T10:00:00Z", created="5") == 0
    assert "unique_ids" not in run_log.find_records(str(root), element_id=5)[0]
