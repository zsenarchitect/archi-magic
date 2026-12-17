#!/usr/bin/env python3
"""Coordination rounds: bookkeeping and 0/0 acceptance for trade coordination.

One change order starts the work. Each discipline runs rounds. Each round
records WHY (what the change breaks for this discipline), FIX (what the
discipline does), and the counters after the round. A shared coordination
log records HOLDS / MOVES / PROPOSES / AGREES entries. Reserved zones keep
other disciplines out of space one discipline has cleared. A plan-review
gate collects rejects and comments. The acceptance report prints only when
both counters are zero and no plan-review item is open.

Two counters, never merged:
- CLASHES counts geometry collisions only. A machine check finds them
  (for example a clash report read by am-issue-board).
- CODE ISSUES counts code and clearance items. A person clears them
  one by one. Clearance space is not a geometry collision, so it never
  enters CLASHES.
- COST is the running extra-cost estimate in whole dollars.

This script does bookkeeping only. It designs nothing, moves no geometry,
and edits no model. Model changes go through am-safe-change.

Exit codes: 0 done, 2 bad input, 3 refused (gate not met or bad state).

    py -3 coord_round.py init --change-order co.json --out state.json
    py -3 coord_round.py round --state state.json --discipline structural \
        --why "..." --fix "..." --clashes 3 --code-issues 17 --cost 1987 \
        --log "HOLDS beam holes at 1-1/4 in"
    py -3 coord_round.py zone --state state.json --owner electrical \
        --description "cleared cable lanes above the island"
    py -3 coord_round.py review --state state.json --discipline plumbing \
        --comment "stack crosses the footing" --reject
    py -3 coord_round.py fix-review --state state.json --id PR-01 \
        --note "rerouted outside the footing zone"
    py -3 coord_round.py status --state state.json
    py -3 coord_round.py report --state state.json --out report.md

Python 3 standard library only.
"""
import argparse
import json
import sys
from pathlib import Path

VERBS = ("HOLDS", "MOVES", "PROPOSES", "AGREES")
ELEMENT_STATES = ("NEW", "DEMOLISHED", "UNCHANGED")
REVIEW_STATES = ("open", "rejected", "fixed")


class BadInput(Exception):
    """Exit 2: the caller gave bad input."""


class Refused(Exception):
    """Exit 3: the state or the gate refuses the step."""


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_cost(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and value >= 0)


def check_counters(counters, where):
    if not isinstance(counters, dict):
        raise BadInput("%s: counters must be an object" % where)
    for key in ("clashes", "code_issues"):
        if not _is_count(counters.get(key)):
            raise BadInput("%s: %s must be a whole number, zero or more"
                           % (where, key))
    if not _is_cost(counters.get("cost")):
        raise BadInput("%s: cost must be a number, zero or more" % where)
    return {"clashes": counters["clashes"],
            "code_issues": counters["code_issues"],
            "cost": counters["cost"]}


def check_change_order(co):
    if not isinstance(co, dict):
        raise BadInput("change order must be a JSON object")
    for key in ("id", "title"):
        if not isinstance(co.get(key), str) or not co[key].strip():
            raise BadInput("change order needs a non-empty '%s'" % key)
    changes = co.get("changes")
    if not isinstance(changes, list) or not changes:
        raise BadInput("change order needs at least one change")
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            raise BadInput("each change must be an object")
        cid = change.get("id")
        if not isinstance(cid, str) or not cid.strip():
            raise BadInput("each change needs a non-empty 'id'")
        if cid in seen:
            raise BadInput("duplicate change id '%s'" % cid)
        seen.add(cid)
        if not isinstance(change.get("text"), str) or not change["text"].strip():
            raise BadInput("change '%s' needs a non-empty 'text'" % cid)
    disciplines = co.get("disciplines")
    if not isinstance(disciplines, list) or not disciplines:
        raise BadInput("change order needs at least one discipline")
    for name in disciplines:
        if not isinstance(name, str) or not name.strip():
            raise BadInput("each discipline must be a non-empty name")
    if len(set(disciplines)) != len(disciplines):
        raise BadInput("discipline names must be unique")
    elements = co.get("elements", [])
    if not isinstance(elements, list):
        raise BadInput("elements must be a list")
    eseen = set()
    for element in elements:
        if not isinstance(element, dict):
            raise BadInput("each element must be an object")
        eid = element.get("id")
        if not isinstance(eid, str) or not eid.strip():
            raise BadInput("each element needs a non-empty 'id'")
        if eid in eseen:
            raise BadInput("duplicate element id '%s'" % eid)
        eseen.add(eid)
        if element.get("status") not in ELEMENT_STATES:
            raise BadInput("element '%s': status must be one of %s"
                           % (eid, ", ".join(ELEMENT_STATES)))
    return co


def init_state(change_order, initial_counters):
    """Return a fresh coordination state from a change order."""
    co = check_change_order(change_order)
    counters = check_counters(initial_counters, "initial counters")
    return {
        "rev": 1,
        "status": "open",
        "change_order": {
            "id": co["id"],
            "title": co["title"],
            "changes": [{"id": c["id"], "text": c["text"]}
                        for c in co["changes"]],
            "disciplines": list(co["disciplines"]),
        },
        "initial_counters": counters,
        "counters": dict(counters),
        "rounds": [],
        "log": [],
        "reserved_zones": [],
        "plan_review": [],
        "elements": [{"id": e["id"], "name": e.get("name", e["id"]),
                      "status": e["status"]}
                     for e in co.get("elements", [])],
    }


def _disciplines(state):
    return state["change_order"]["disciplines"]


def _check_discipline(state, discipline):
    if discipline not in _disciplines(state):
        raise BadInput("discipline '%s' is not in the change order (%s)"
                       % (discipline, ", ".join(_disciplines(state))))


def _check_open(state, action):
    if state.get("status") == "accepted":
        raise Refused("the report is accepted; %s is closed" % action)


def parse_log_entry(text):
    """Split 'VERB rest of line' into (verb, text). Bad verb is BadInput."""
    parts = (text or "").strip().split(None, 1)
    if len(parts) != 2 or parts[0] not in VERBS:
        raise BadInput("log entry must start with one verb (%s) and text: %r"
                       % (", ".join(VERBS), text))
    return parts[0], parts[1].strip()


def add_log(state, discipline, verb, text):
    _check_open(state, "the coordination log")
    _check_discipline(state, discipline)
    if verb not in VERBS:
        raise BadInput("verb must be one of %s" % ", ".join(VERBS))
    if not isinstance(text, str) or not text.strip():
        raise BadInput("log entry needs text")
    entry = {"id": "CO-%02d" % (len(state["log"]) + 1),
             "discipline": discipline, "verb": verb, "text": text.strip()}
    state["log"].append(entry)
    return entry


def add_round(state, discipline, why, fix, counters, log_entries=()):
    """Append one discipline round. Counters are the values after the round.

    Counters may rise in a round. One discipline's fix can break another
    discipline's work. Only the acceptance gate needs zero.
    """
    _check_open(state, "rounds")
    _check_discipline(state, discipline)
    for label, value in (("why", why), ("fix", fix)):
        if not isinstance(value, str) or not value.strip():
            raise BadInput("a round needs a non-empty '%s'" % label)
    after = check_counters(counters, "round counters")
    parsed = [parse_log_entry(entry) for entry in log_entries]
    before = dict(state["counters"])
    record = {
        "n": len(state["rounds"]) + 1,
        "discipline": discipline,
        "why": why.strip(),
        "fix": fix.strip(),
        "counters_before": before,
        "counters_after": after,
    }
    state["rounds"].append(record)
    state["counters"] = dict(after)
    for verb, text in parsed:
        add_log(state, discipline, verb, text)
    return record


def add_zone(state, owner, description):
    """Reserve cleared space for one discipline. Others stay out."""
    _check_open(state, "reserved zones")
    _check_discipline(state, owner)
    if not isinstance(description, str) or not description.strip():
        raise BadInput("a reserved zone needs a description")
    for zone in state["reserved_zones"]:
        if (zone["owner"] == owner
                and zone["description"] == description.strip()):
            raise BadInput("zone already reserved for %s: %s"
                           % (owner, description.strip()))
    zone = {"id": "RZ-%02d" % (len(state["reserved_zones"]) + 1),
            "owner": owner, "description": description.strip()}
    state["reserved_zones"].append(zone)
    return zone


def add_review(state, discipline, comment, reject=False):
    """Add one plan-review item. A reject must be fixed before acceptance."""
    _check_open(state, "plan review")
    _check_discipline(state, discipline)
    if not isinstance(comment, str) or not comment.strip():
        raise BadInput("a plan-review item needs a comment")
    item = {"id": "PR-%02d" % (len(state["plan_review"]) + 1),
            "discipline": discipline, "comment": comment.strip(),
            "status": "rejected" if reject else "open", "fix_note": ""}
    state["plan_review"].append(item)
    return item


def fix_review(state, item_id, note):
    _check_open(state, "plan review")
    if not isinstance(note, str) or not note.strip():
        raise BadInput("a fix needs a note that says what changed")
    for item in state["plan_review"]:
        if item["id"] == item_id:
            if item["status"] == "fixed":
                raise Refused("%s is already fixed" % item_id)
            item["status"] = "fixed"
            item["fix_note"] = note.strip()
            return item
    raise BadInput("no plan-review item '%s'" % item_id)


def gate_problems(state):
    """Return the list of reasons the acceptance gate stays shut."""
    problems = []
    counters = state["counters"]
    if counters["clashes"] != 0:
        problems.append("CLASHES is %d, not 0 (geometry collisions remain)"
                        % counters["clashes"])
    if counters["code_issues"] != 0:
        problems.append("CODE ISSUES is %d, not 0 (code and clearance "
                        "items remain)" % counters["code_issues"])
    open_items = [i for i in state["plan_review"] if i["status"] != "fixed"]
    if open_items:
        problems.append("plan review has %d item(s) not fixed: %s"
                        % (len(open_items),
                           ", ".join(i["id"] for i in open_items)))
    done = {r["discipline"] for r in state["rounds"]}
    missing = [d for d in _disciplines(state) if d not in done]
    if missing:
        problems.append("no round yet from: %s" % ", ".join(missing))
    return problems


def _money(value):
    if float(value) == int(value):
        return "$%s" % format(int(value), ",")
    return "$%s" % format(value, ",.2f")


def _counter_line(counters):
    return ("CLASHES %d / CODE ISSUES %d / COST %s"
            % (counters["clashes"], counters["code_issues"],
               _money(counters["cost"])))


def build_report(state):
    """Return the 0/0 acceptance report. Refused while the gate is shut."""
    problems = gate_problems(state)
    if problems:
        raise Refused("acceptance gate is shut:\n- " + "\n- ".join(problems))
    co = state["change_order"]
    lines = []
    lines.append("# Coordination acceptance report - REV %d" % state["rev"])
    lines.append("")
    lines.append("Change order %s: %s" % (co["id"], co["title"]))
    lines.append("")
    lines.append("## Client changes (%d)" % len(co["changes"]))
    for change in co["changes"]:
        lines.append("- %s: %s" % (change["id"], change["text"]))
    lines.append("")
    lines.append("## Counters")
    lines.append("- Start: %s" % _counter_line(state["initial_counters"]))
    lines.append("- Final: %s" % _counter_line(state["counters"]))
    lines.append("- CLASHES counts geometry collisions only (machine check).")
    lines.append("- CODE ISSUES counts code and clearance items, cleared "
                 "one by one.")
    lines.append("")
    lines.append("## Rounds (%d)" % len(state["rounds"]))
    for record in state["rounds"]:
        lines.append("### Round %d - %s" % (record["n"], record["discipline"]))
        lines.append("- WHY: %s" % record["why"])
        lines.append("- FIX: %s" % record["fix"])
        lines.append("- Counters: %s -> %s"
                     % (_counter_line(record["counters_before"]),
                        _counter_line(record["counters_after"])))
    lines.append("")
    lines.append("## Coordination log (%d)" % len(state["log"]))
    for entry in state["log"]:
        lines.append("- %s %s %s: %s" % (entry["id"], entry["discipline"],
                                          entry["verb"], entry["text"]))
    lines.append("")
    lines.append("## Reserved zones (%d)" % len(state["reserved_zones"]))
    for zone in state["reserved_zones"]:
        lines.append("- %s %s: %s. Other disciplines stay out."
                     % (zone["id"], zone["owner"], zone["description"]))
    lines.append("")
    rejects = [i for i in state["plan_review"] if i["fix_note"]]
    lines.append("## Plan review (%d items, all fixed)"
                 % len(state["plan_review"]))
    for item in state["plan_review"]:
        lines.append("- %s %s: %s" % (item["id"], item["discipline"],
                                       item["comment"]))
        lines.append("  Fixed: %s" % item["fix_note"])
    lines.append("")
    lines.append("## Elements")
    for status in ELEMENT_STATES:
        names = [e["name"] for e in state["elements"]
                 if e["status"] == status]
        lines.append("- %s (%d): %s"
                     % (status, len(names), ", ".join(names) or "none"))
    lines.append("")
    lines.append("## Result")
    lines.append("CLASHES 0 / CODE ISSUES 0. Extra cost estimate %s. "
                 "REV %d coordinated."
                 % (_money(state["counters"]["cost"]), state["rev"]))
    lines.append("This report is coordination bookkeeping. It is not a "
                 "design, not a code ruling, and not a permit approval.")
    return "\n".join(lines) + "\n"


def accept(state):
    """Build the report and mark the state accepted."""
    report = build_report(state)
    state["status"] = "accepted"
    return report


def status_text(state):
    lines = ["REV %d, status %s" % (state["rev"], state["status"]),
             "Counters: %s" % _counter_line(state["counters"]),
             "Rounds: %d, log entries: %d, reserved zones: %d, "
             "plan-review items: %d"
             % (len(state["rounds"]), len(state["log"]),
                len(state["reserved_zones"]), len(state["plan_review"]))]
    problems = gate_problems(state)
    if problems:
        lines.append("Gate shut:")
        lines.extend("- " + p for p in problems)
    else:
        lines.append("Gate open: the 0/0 report can print.")
    return "\n".join(lines)


def load_state(path):
    try:
        with open(path, encoding="utf-8") as handle:
            state = json.load(handle)
    except (OSError, ValueError) as error:
        raise BadInput("cannot read state file %s: %s" % (path, error))
    if not isinstance(state, dict) or "change_order" not in state:
        raise BadInput("%s is not a coordination state file" % path)
    return state


def save_state(state, path):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--change-order", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--clashes", type=int, default=0)
    p.add_argument("--code-issues", type=int, default=0)
    p.add_argument("--cost", type=float, default=0)

    p = sub.add_parser("round")
    p.add_argument("--state", required=True)
    p.add_argument("--discipline", required=True)
    p.add_argument("--why", required=True)
    p.add_argument("--fix", required=True)
    p.add_argument("--clashes", type=int, required=True)
    p.add_argument("--code-issues", type=int, required=True)
    p.add_argument("--cost", type=float, required=True)
    p.add_argument("--log", action="append", default=[])

    p = sub.add_parser("zone")
    p.add_argument("--state", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--description", required=True)

    p = sub.add_parser("review")
    p.add_argument("--state", required=True)
    p.add_argument("--discipline", required=True)
    p.add_argument("--comment", required=True)
    p.add_argument("--reject", action="store_true")

    p = sub.add_parser("fix-review")
    p.add_argument("--state", required=True)
    p.add_argument("--id", required=True)
    p.add_argument("--note", required=True)

    p = sub.add_parser("status")
    p.add_argument("--state", required=True)

    p = sub.add_parser("report")
    p.add_argument("--state", required=True)
    p.add_argument("--out")

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            if Path(args.out).exists():
                raise Refused("%s exists; the script refuses to overwrite it"
                              % args.out)
            try:
                with open(args.change_order, encoding="utf-8") as handle:
                    change_order = json.load(handle)
            except (OSError, ValueError) as error:
                raise BadInput("cannot read change order: %s" % error)
            state = init_state(change_order,
                               {"clashes": args.clashes,
                                "code_issues": args.code_issues,
                                "cost": args.cost})
            save_state(state, args.out)
            print("State written: %s" % args.out)
            print(status_text(state))
            return 0

        state = load_state(args.state)
        if args.command == "round":
            record = add_round(
                state, args.discipline, args.why, args.fix,
                {"clashes": args.clashes, "code_issues": args.code_issues,
                 "cost": args.cost}, args.log)
            save_state(state, args.state)
            print("Round %d (%s) recorded. Counters: %s"
                  % (record["n"], record["discipline"],
                     _counter_line(state["counters"])))
        elif args.command == "zone":
            zone = add_zone(state, args.owner, args.description)
            save_state(state, args.state)
            print("Reserved %s for %s: %s"
                  % (zone["id"], zone["owner"], zone["description"]))
        elif args.command == "review":
            item = add_review(state, args.discipline, args.comment,
                              reject=args.reject)
            save_state(state, args.state)
            print("Plan review %s (%s, %s): %s"
                  % (item["id"], item["discipline"], item["status"],
                     item["comment"]))
        elif args.command == "fix-review":
            item = fix_review(state, args.id, args.note)
            save_state(state, args.state)
            print("Plan review %s fixed: %s" % (item["id"], item["fix_note"]))
        elif args.command == "status":
            print(status_text(state))
        elif args.command == "report":
            if args.out and Path(args.out).exists():
                raise Refused("%s exists; the script refuses to overwrite it"
                              % args.out)
            report = accept(state)
            save_state(state, args.state)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as handle:
                    handle.write(report)
                print("Report written: %s" % args.out)
            print(report, end="")
        return 0
    except BadInput as error:
        print("bad input: %s" % error, file=sys.stderr)
        return 2
    except Refused as error:
        print("refused: %s" % error, file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
