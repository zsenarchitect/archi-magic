# -*- coding: utf-8 -*-
"""Tests for scripts/keep_alert.py with a fake run folder and a fake clock.

Run: python -m pytest plugins/revit/skills/am-safe-change/tests -q
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import keep_alert  # noqa: E402


class FakeTime(object):
    def __init__(self):
        self.now = 0.0
        self.sleeps = []
        self.hook = None

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds
        if self.hook:
            self.hook(len(self.sleeps))


def make_run(tmp_path, name="20261212-101500-abc123"):
    run = tmp_path / "runs" / name
    run.mkdir(parents=True)
    return run


def test_stops_when_response_appears(tmp_path):
    run = make_run(tmp_path)
    t = FakeTime()
    calls = []
    t.hook = lambda n: (run / "response.json").write_text("{}") if n == 3 else None
    rc = keep_alert.main(["--run", str(run), "--interval", "10"], notify=lambda: calls.append(1),
                         clock=t.clock, sleep=t.sleep)
    assert rc == 0
    assert len(calls) == 3
    assert t.sleeps == [10, 10, 10]


def test_no_alert_when_response_exists_already(tmp_path):
    run = make_run(tmp_path)
    (run / "response.json").write_text("{}")
    calls = []
    t = FakeTime()
    rc = keep_alert.main(["--run", str(run)], notify=lambda: calls.append(1), clock=t.clock, sleep=t.sleep)
    assert rc == 0 and calls == []


def test_time_cap(tmp_path):
    run = make_run(tmp_path)
    t = FakeTime()
    calls = []
    rc = keep_alert.main(["--run", str(run), "--interval", "60", "--max-seconds", "300"],
                         notify=lambda: calls.append(1), clock=t.clock, sleep=t.sleep)
    assert rc == 3
    assert len(calls) == 5
    assert t.now == 300


def test_run_id_finds_folder(tmp_path):
    run = make_run(tmp_path)
    (run / "response.json").write_text("{}")
    rc = keep_alert.main(["--run-dir", str(tmp_path / "runs"), "--run-id", "abc123"],
                         notify=lambda: None)
    assert rc == 0


def test_bad_input(tmp_path, capsys):
    assert keep_alert.main([]) == 2
    assert keep_alert.main(["--run", str(tmp_path / "missing")]) == 2
    assert keep_alert.main(["--run-dir", str(tmp_path), "--run-id", "nope"]) == 2
    run = make_run(tmp_path)
    assert keep_alert.main(["--run", str(run), "--interval", "0"]) == 2


def test_response_file_path_accepted(tmp_path):
    run = make_run(tmp_path)
    assert keep_alert.response_path(str(run)) == str(run / "response.json")
    (run / "response.json").write_text("{}")
    assert keep_alert.response_path(str(run / "response.json")) == str(run / "response.json")
