#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Make a weekly study plan as a Markdown table.

Python 3, standard library only. Runs on the user's computer, never in Revit.

Usage:
  study_plan.py --exam-date YYYY-MM-DD --hours-per-week N
                --topic "Name" [--topic "Name:weight" ...]
                [--start-date YYYY-MM-DD] [--exam-name TEXT] [--off-week N ...]

Rules:
  - The weeks run from the start date (default: today) to the exam date.
    A part week counts as a week.
  - The last week is for review. It has no new topics.
  - Study hours = hours per week x the weeks before the last week.
    Each topic gets a share of them by its weight (default 1).
  - --off-week N marks week N as a week with no time (0 hours). The plan flags it.
  - Time is counted in whole minutes, so the shares add up exactly.

Exit codes: 0 = plan written, 2 = bad input.
"""
import argparse
import sys
from datetime import date, datetime, timedelta


class InputError(Exception):
    """The input cannot make a plan (exit code 2)."""


def parse_date(text, label):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        raise InputError("%s must be a date as YYYY-MM-DD, got %r" % (label, text))


def parse_topic(text):
    """'Name' or 'Name:weight' -> (name, weight)."""
    name, weight = text, 1.0
    if ":" in text:
        name, _, w = text.rpartition(":")
        try:
            weight = float(w)
        except ValueError:
            raise InputError("topic weight must be a number: %r" % text)
    name = name.strip()
    if not name:
        raise InputError("topic name is empty: %r" % text)
    if not weight > 0 or weight == float("inf"):
        raise InputError("topic weight must be more than 0: %r" % text)
    return name, weight


def count_weeks(start, exam):
    days = (exam - start).days
    if days < 1:
        raise InputError("the exam date must be after the start date")
    return (days + 6) // 7


def share_minutes(total, weights):
    """Split an integer total by weights. The parts add up to the total."""
    wsum = sum(weights)
    raw = [total * w / wsum for w in weights]
    parts = [int(r) for r in raw]
    left = total - sum(parts)
    order = sorted(range(len(raw)), key=lambda i: (-(raw[i] - parts[i]), i))
    for i in order[:left]:
        parts[i] += 1
    return parts


def fmt_hours(minutes):
    h = minutes / 60.0
    text = ("%.2f" % h).rstrip("0").rstrip(".")
    return text + " h"


def build_plan(start, exam, hours_per_week, topics, off_weeks=()):
    """Return a dict: weeks (list of dicts), flags (list of text), unscheduled (list)."""
    if not hours_per_week > 0 or hours_per_week == float("inf"):
        raise InputError("hours per week must be more than 0")
    if not topics:
        raise InputError("give at least one topic")
    n = count_weeks(start, exam)
    for w in off_weeks:
        if w < 1 or w > n:
            raise InputError("off week %d is outside the plan (1 to %d)" % (w, n))
    off = set(off_weeks)
    week_min = int(round(hours_per_week * 60))
    capacity = {w: (0 if w in off else week_min) for w in range(1, n)}  # last week = review
    total_study = sum(capacity.values())
    if total_study:
        topic_min = share_minutes(total_study, [t[1] for t in topics])
    else:
        topic_min = [0] * len(topics)
    queue = [[topics[i][0], topic_min[i]] for i in range(len(topics))]

    weeks, flags = [], []
    qi = 0
    for w in range(1, n + 1):
        wstart = start + timedelta(days=7 * (w - 1))
        wend = min(wstart + timedelta(days=6), exam - timedelta(days=1))
        row = {"week": w, "start": wstart, "end": wend, "minutes": 0, "items": [], "kind": "study"}
        if w in off:
            row["kind"] = "off"
            flags.append("Week %d (%s to %s) has no time." % (w, wstart.isoformat(), wend.isoformat()))
        elif w == n:
            row["kind"] = "review"
            row["minutes"] = week_min
        else:
            room = capacity[w]
            row["minutes"] = room
            while room > 0 and qi < len(queue):
                name, left = queue[qi]
                if left == 0:
                    qi += 1
                    continue
                take = min(room, left)
                row["items"].append((name, take))
                queue[qi][1] -= take
                room -= take
        weeks.append(row)
    if n == 1:
        flags.append("The plan has one week only. It has no study week, only review.")
    scheduled = set(name for row in weeks for name, _ in row["items"])
    unscheduled = [t[0] for t in topics if t[0] not in scheduled]
    return {"weeks": weeks, "flags": flags, "unscheduled": unscheduled,
            "week_count": n, "study_minutes": total_study}


def render(plan, exam_name, exam, start, hours_per_week):
    title = exam_name or "Exam"
    out = ["# Study plan: %s" % title, ""]
    out.append("- Start: %s" % start.isoformat())
    out.append("- Exam: %s" % exam.isoformat())
    out.append("- Weeks: %d" % plan["week_count"])
    out.append("- Hours per week: %s" % fmt_hours(int(round(hours_per_week * 60))))
    out.append("- Study time before the review week: %s" % fmt_hours(plan["study_minutes"]))
    out.append("")
    out.append("| Week | Dates | Hours | Topic | Reading | Practice questions | Review |")
    out.append("|---|---|---|---|---|---|---|")
    for row in plan["weeks"]:
        dates = "%s to %s" % (row["start"].isoformat(), row["end"].isoformat())
        if row["kind"] == "off":
            topic, hours = "NO TIME", "0 h"
        elif row["kind"] == "review":
            topic, hours = "Review of all topics", fmt_hours(row["minutes"])
        else:
            topic = "; ".join("%s (%s)" % (n, fmt_hours(m)) for n, m in row["items"]) or "-"
            hours = fmt_hours(row["minutes"])
        out.append("| %d | %s | %s | %s |  |  |  |" % (row["week"], dates, hours, topic.replace("|", "/")))
    if plan["flags"] or plan["unscheduled"]:
        out.append("")
        out.append("## Flags")
        out.append("")
        for f in plan["flags"]:
            out.append("- " + f)
        for t in plan["unscheduled"]:
            out.append("- Topic without time: %s." % t)
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description="Make a weekly study plan.")
    ap.add_argument("--exam-date", required=True)
    ap.add_argument("--hours-per-week", required=True, type=float)
    ap.add_argument("--topic", action="append", default=[], help='"Name" or "Name:weight"')
    ap.add_argument("--start-date", default=None)
    ap.add_argument("--exam-name", default="")
    ap.add_argument("--off-week", action="append", type=int, default=[])
    try:
        args = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        exam = parse_date(args.exam_date, "exam date")
        start = parse_date(args.start_date, "start date") if args.start_date else date.today()
        topics = [parse_topic(t) for t in args.topic]
        plan = build_plan(start, exam, args.hours_per_week, topics, args.off_week)
    except InputError as e:
        sys.stderr.write("error: %s\n" % e)
        return 2
    sys.stdout.write(render(plan, args.exam_name, exam, start, args.hours_per_week))
    return 0


if __name__ == "__main__":
    sys.exit(main())
