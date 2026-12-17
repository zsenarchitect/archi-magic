#!/usr/bin/env python3
"""Keep the record of one written review comment (RFI style).

The record is one JSON file with claims, requested changes and the ids of
what was added to the model. The script reads and writes only this file. It
never touches Revit. See recipes/review-comment-response.md.

Commands:
  new         Write an empty record.
  check       Check the record and print what is ready, blocked or text-only.
  record-ids  Store the ids that a model change added (and the run id).
  takeback    Print the recorded ids, ready for the delete preview.

Exit codes: 0 ok, 1 the record has a problem or nothing to take back,
2 the command could not run (file missing or not valid JSON).
"""
import argparse
import json
import os
import sys

KINDS = ("model", "synced-source", "pdf-image", "decision-for-others")
VERDICTS = ("agrees", "disagrees", "unchecked")


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (IOError, OSError, ValueError) as exc:
        sys.stderr.write("Cannot read %s: %s\n" % (path, exc))
        sys.exit(2)
    if not isinstance(data, dict):
        sys.stderr.write("Cannot read %s: the top level must be an object\n" % path)
        sys.exit(2)
    return data


def save(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=True)
        handle.write("\n")


def analyse(data):
    """Return (problems, status). status maps a change id to its state."""
    problems = []
    status = {}
    claims = data.get("claims") or []
    changes = data.get("changes") or []
    if not claims:
        problems.append("no claims in the record")
    if not changes:
        problems.append("no requested changes in the record")
    claim_ids = set()
    for claim in claims:
        cid = claim.get("id")
        if not cid:
            problems.append("a claim has no id")
            continue
        if cid in claim_ids:
            problems.append("claim %s: id used twice" % cid)
        claim_ids.add(cid)
        if not claim.get("text"):
            problems.append("claim %s: no text" % cid)
        verdict = claim.get("verdict", "unchecked")
        if verdict not in VERDICTS:
            problems.append("claim %s: verdict must be one of %s" % (cid, ", ".join(VERDICTS)))
        if verdict == "disagrees" and not claim.get("evidence"):
            problems.append("claim %s: a claim that disagrees needs evidence" % cid)
    seen = set()
    for change in changes:
        gid = change.get("id")
        if not gid:
            problems.append("a change has no id")
            continue
        if gid in seen:
            problems.append("change %s: id used twice" % gid)
        seen.add(gid)
        kind = change.get("kind")
        if kind not in KINDS:
            problems.append("change %s: kind must be one of %s" % (gid, ", ".join(KINDS)))
            status[gid] = "invalid"
            continue
        for ref in change.get("claims") or []:
            if ref not in claim_ids:
                problems.append("change %s: unknown claim %s" % (gid, ref))
        if kind == "model":
            if not change.get("owner"):
                status[gid] = "blocked: ask who owns the answer"
            elif not change.get("owner_confirmed"):
                status[gid] = "blocked: owner not confirmed"
            else:
                status[gid] = "ready for am-safe-change"
        else:
            if not change.get("text_for_owner"):
                problems.append("change %s: kind %s needs text_for_owner" % (gid, kind))
                status[gid] = "invalid"
            else:
                status[gid] = "text only: give it to the owner, do not edit"
            if change.get("added_ids"):
                problems.append("change %s: kind %s must not have added ids" % (gid, kind))
    return problems, status


def cmd_new(args):
    if os.path.exists(args.record) and not args.force:
        sys.stderr.write("%s exists. Use --force to overwrite.\n" % args.record)
        return 1
    save(args.record, {"kind": "review-comment-record", "comment": args.comment or "",
                       "claims": [], "changes": []})
    print("Wrote %s" % args.record)
    return 0


def cmd_check(args):
    data = load(args.record)
    problems, status = analyse(data)
    for gid in sorted(status):
        print("%s: %s" % (gid, status[gid]))
    for problem in problems:
        print("PROBLEM: %s" % problem)
    return 1 if problems else 0


def cmd_record_ids(args):
    data = load(args.record)
    target = None
    for change in data.get("changes") or []:
        if change.get("id") == args.change:
            target = change
    if target is None:
        sys.stderr.write("No change %s in the record\n" % args.change)
        return 1
    if target.get("kind") != "model":
        sys.stderr.write("Change %s is not a model change\n" % args.change)
        return 1
    added = [str(i) for i in target.get("added_ids") or []]
    for value in args.ids:
        if str(value) not in added:
            added.append(str(value))
    target["added_ids"] = added
    if args.run_id:
        runs = target.get("run_ids") or []
        if args.run_id not in runs:
            runs.append(args.run_id)
        target["run_ids"] = runs
    save(args.record, data)
    print("%s: %d id(s) recorded" % (args.change, len(added)))
    return 0


def cmd_takeback(args):
    data = load(args.record)
    out = []
    for change in data.get("changes") or []:
        if args.change and change.get("id") != args.change:
            continue
        if change.get("added_ids"):
            out.append({"change": change.get("id"), "text": change.get("text", ""),
                        "ids": change["added_ids"], "run_ids": change.get("run_ids", [])})
    if not out:
        sys.stderr.write("No recorded ids to take back\n")
        return 1
    print(json.dumps({"takeback": out}, indent=2))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="Review comment record")
    sub = parser.add_subparsers(dest="command")
    p = sub.add_parser("new")
    p.add_argument("record")
    p.add_argument("--comment", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_new)
    p = sub.add_parser("check")
    p.add_argument("record")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("record-ids")
    p.add_argument("record")
    p.add_argument("--change", required=True)
    p.add_argument("--ids", nargs="+", required=True)
    p.add_argument("--run-id", default="")
    p.set_defaults(func=cmd_record_ids)
    p = sub.add_parser("takeback")
    p.add_argument("record")
    p.add_argument("--change", default="")
    p.set_defaults(func=cmd_takeback)
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_usage(sys.stderr)
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
