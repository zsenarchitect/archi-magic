# -*- coding: utf-8 -*-
"""Tests for scripts/study_plan.py. All data is invented."""
import os
import sys
from datetime import date, timedelta

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import study_plan as sp  # noqa: E402

START = date(2026, 1, 5)  # a Monday


def run(args, capsys):
    rc = sp.main(args)
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def test_count_weeks_part_week_counts():
    assert sp.count_weeks(date(2026, 1, 5), date(2026, 1, 12)) == 1
    assert sp.count_weeks(date(2026, 1, 5), date(2026, 1, 13)) == 2
    assert sp.count_weeks(date(2026, 1, 5), date(2026, 2, 2)) == 4


def test_exam_not_after_start():
    with pytest.raises(sp.InputError):
        sp.count_weeks(date(2026, 1, 5), date(2026, 1, 5))


def test_share_minutes_exact():
    parts = sp.share_minutes(100, [1, 1, 1])
    assert sum(parts) == 100
    assert sorted(parts) == [33, 33, 34]
    assert sp.share_minutes(600, [1, 2]) == [200, 400]


def test_parse_topic():
    assert sp.parse_topic("Site planning") == ("Site planning", 1.0)
    assert sp.parse_topic("Structures:2.5") == ("Structures", 2.5)
    for bad in ("Name:abc", "Name:0", "Name:-1", ":2"):
        with pytest.raises(sp.InputError):
            sp.parse_topic(bad)


def test_plan_totals_and_review_week():
    topics = [("A", 1.0), ("B", 1.0)]
    plan = sp.build_plan(START, date(2026, 2, 2), 10, topics)  # 4 weeks
    assert plan["week_count"] == 4
    assert plan["weeks"][-1]["kind"] == "review"
    assert plan["weeks"][-1]["items"] == []
    assert plan["study_minutes"] == 3 * 10 * 60
    got = sum(m for w in plan["weeks"] for _, m in w["items"])
    assert got == plan["study_minutes"]
    assert plan["flags"] == []
    assert plan["unscheduled"] == []


def test_weights_split_time():
    plan = sp.build_plan(START, date(2026, 2, 2), 10, [("A", 1.0), ("B", 2.0)])
    per = {}
    for w in plan["weeks"]:
        for n, m in w["items"]:
            per[n] = per.get(n, 0) + m
    assert per == {"A": 600, "B": 1200}


def test_off_week_flagged_and_no_hours():
    plan = sp.build_plan(START, date(2026, 2, 2), 10, [("A", 1.0)], off_weeks=[2])
    assert plan["weeks"][1]["kind"] == "off"
    assert plan["weeks"][1]["minutes"] == 0
    assert any("Week 2" in f for f in plan["flags"])
    assert plan["study_minutes"] == 2 * 600


def test_off_week_outside_plan():
    with pytest.raises(sp.InputError):
        sp.build_plan(START, date(2026, 2, 2), 10, [("A", 1.0)], off_weeks=[9])


def test_one_week_plan_is_review_only():
    plan = sp.build_plan(START, date(2026, 1, 10), 10, [("A", 1.0)])
    assert plan["week_count"] == 1
    assert plan["unscheduled"] == ["A"]
    assert plan["flags"]


def test_last_week_ends_before_exam():
    plan = sp.build_plan(START, date(2026, 1, 13), 5, [("A", 1.0)])
    assert plan["weeks"][-1]["end"] == date(2026, 1, 12)


def test_cli_ok_markdown(capsys):
    rc, out, _ = run(["--exam-date", "2026-02-02", "--start-date", "2026-01-05",
                      "--hours-per-week", "6", "--topic", "A", "--topic", "B:2",
                      "--exam-name", "Example exam"], capsys)
    assert rc == 0
    assert out.startswith("# Study plan: Example exam")
    assert "| Week | Dates | Hours | Topic |" in out
    assert "Review of all topics" in out
    assert "| 1 | 2026-01-05 to 2026-01-11 |" in out


def test_cli_off_week_in_output(capsys):
    rc, out, _ = run(["--exam-date", "2026-02-02", "--start-date", "2026-01-05",
                      "--hours-per-week", "6", "--topic", "A", "--off-week", "1"], capsys)
    assert rc == 0
    assert "NO TIME" in out
    assert "## Flags" in out


@pytest.mark.parametrize("args", [
    ["--exam-date", "soon", "--hours-per-week", "5", "--topic", "A"],
    ["--exam-date", "2026-02-02", "--hours-per-week", "0", "--topic", "A"],
    ["--exam-date", "2026-02-02", "--hours-per-week", "-3", "--topic", "A"],
    ["--exam-date", "2026-02-02", "--hours-per-week", "5"],
    ["--exam-date", "2026-01-01", "--start-date", "2026-02-01", "--hours-per-week", "5", "--topic", "A"],
    ["--exam-date", "2026-02-02", "--hours-per-week", "5", "--topic", "A:x"],
    ["--hours-per-week", "5", "--topic", "A"],
])
def test_cli_bad_input_exit_2(args, capsys):
    rc, _, _ = run(args, capsys)
    assert rc == 2


def test_default_start_is_today(capsys):
    exam = (date.today() + timedelta(days=21)).isoformat()
    rc, out, _ = run(["--exam-date", exam, "--hours-per-week", "4", "--topic", "A"], capsys)
    assert rc == 0
    assert "- Start: %s" % date.today().isoformat() in out
