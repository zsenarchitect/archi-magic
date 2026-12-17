#!/usr/bin/env python3
"""Check a design self-description against one typology profile.

The input is a structured self-description, not a drawing. The script
checks whether the description is complete and consistent: must-have
spaces present, check questions answered, failure signals avoided.
It does not parse drawings and it is not a code review.

Answers file (JSON):
    {
      "typology": "hospital",
      "scale": "large",
      "spaces": ["emergency department (ED)", "operating rooms (OR) with PACU recovery"],
      "answers": {
        "hospital-clean-dirty-crossing": "pass",
        "hospital-ed-to-critical-care": {"status": "fail", "note": "via lobby"}
      },
      "pattern_answers": {"clean-dirty": "warn"}
    }

Each answer status is pass, warn, fail, or unknown. A missing answer is
unknown, never a pass. Pattern-level results print first, then the
typology checks. Exit code: 0 with no fail, 1 with any fail, 2 on a
usage or input error.

Make a blank answers template:
    python check.py --typology hospital --template
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typology_data import (  # noqa: E402
    SCALE_BANDS, candidates, find_exact, load_data, normalize)

STATUSES = ("pass", "warn", "fail", "unknown")
RANK = {"pass": 0, "unknown": 1, "warn": 2, "fail": 3}


def status_of(value):
    """Read one answer value. Return (status, note) or (None, error)."""
    note = ""
    if isinstance(value, dict):
        note = str(value.get("note", ""))
        value = value.get("status")
    if isinstance(value, bool):
        return ("pass" if value else "fail"), note
    if isinstance(value, str) and value.strip().lower() in STATUSES:
        return value.strip().lower(), note
    return None, "answer must be pass, warn, fail, or unknown"


def worst(statuses):
    if not statuses:
        return "unknown"
    return max(statuses, key=lambda status: RANK[status])


def space_present(must_have, spaces):
    """A must-have counts as present on a normalized substring match."""
    wanted = normalize(must_have)
    for space in spaces:
        given = normalize(space)
        if given and (given in wanted or wanted in given):
            return True
    return False


def evaluate(data, profile, payload):
    """Return (report dict, errors list)."""
    errors = []
    answers = payload.get("answers") or {}
    pattern_answers = payload.get("pattern_answers") or {}
    if not isinstance(answers, dict):
        return None, ["answers must be a JSON object keyed by check id"]
    if not isinstance(pattern_answers, dict):
        return None, ["pattern_answers must be a JSON object keyed by pattern id"]

    known_checks = {check["id"] for check in profile["checks"]}
    for check_id in answers:
        if check_id not in known_checks:
            errors.append("unknown check id for {}: {}".format(profile["id"], check_id))
    known_patterns = {pattern["id"] for pattern in data["patterns"]}
    for pattern_id in pattern_answers:
        if pattern_id not in known_patterns:
            errors.append("unknown pattern id: {}".format(pattern_id))
    if errors:
        return None, errors

    results = []
    for check in profile["checks"]:
        if check["id"] in answers:
            status, note = status_of(answers[check["id"]])
            if status is None:
                return None, ["{}: {}".format(check["id"], note)]
        else:
            status, note = "unknown", "no answer given"
        results.append({
            "id": check["id"], "ask": check["ask"],
            "fail_signal": check["fail_signal"],
            "pattern_ref": check["pattern_ref"],
            "status": status, "note": note,
        })

    pattern_results = []
    for pattern in data["patterns"]:
        tagged = [r for r in results if r["pattern_ref"] == pattern["id"]]
        explicit = None
        if pattern["id"] in pattern_answers:
            explicit, note = status_of(pattern_answers[pattern["id"]])
            if explicit is None:
                return None, ["pattern {}: {}".format(pattern["id"], note)]
        if not tagged and explicit is None:
            continue
        status = worst([r["status"] for r in tagged] +
                       ([explicit] if explicit else []))
        pattern_results.append({
            "id": pattern["id"], "name": pattern["name"],
            "status": status,
            "check_ids": [r["id"] for r in tagged],
            "explicit_status": explicit,
        })

    spaces = payload.get("spaces")
    missing_spaces = None
    if spaces is not None:
        if not isinstance(spaces, list):
            return None, ["spaces must be a JSON list of space names"]
        missing_spaces = [space for space in profile["must_have_spaces"]
                          if not space_present(space, spaces)]

    counts = {status: 0 for status in STATUSES}
    for result in results:
        counts[result["status"]] += 1
    report = {
        "typology": profile["id"],
        "set": profile.get("set", "core"),
        "scale": payload.get("scale"),
        "counts": counts,
        "pattern_results": pattern_results,
        "check_results": results,
        "missing_must_have_spaces": missing_spaces,
        "overall": "fail" if counts["fail"] else worst(
            [r["status"] for r in pattern_results] or ["unknown"]),
    }
    return report, []


def report_markdown(profile, report):
    lines = []
    lines.append("# Typology check: {} ({})".format(
        profile["name_en"], profile["id"]))
    lines.append("")
    lines.append("- Set: {}".format(report.get("set", "core")))
    if report["scale"]:
        lines.append("- Scale band: {}".format(report["scale"]))
    counts = report["counts"]
    lines.append("- Checks: {} pass, {} warn, {} fail, {} unknown".format(
        counts["pass"], counts["warn"], counts["fail"], counts["unknown"]))
    lines.append("- Overall: {}".format(report["overall"]))
    lines.append("")
    lines.append("This checks a design self-description. It is not a code review.")
    lines.append("")
    lines.append("## Pattern-level results")
    lines.append("")
    for item in report["pattern_results"]:
        lines.append("- {} `{}`: {}".format(
            item["status"].upper(), item["id"], item["name"]))
    lines.append("")
    lines.append("## Typology checks")
    lines.append("")
    for item in report["check_results"]:
        lines.append("- {} `{}` (pattern: {})".format(
            item["status"].upper(), item["id"], item["pattern_ref"]))
        lines.append("  - Ask: " + item["ask"])
        lines.append("  - Fail signal: " + item["fail_signal"])
        if item["note"]:
            lines.append("  - Note: " + item["note"])
    if report["missing_must_have_spaces"] is not None:
        lines.append("")
        lines.append("## Must-have spaces not in the description")
        lines.append("")
        if report["missing_must_have_spaces"]:
            for space in report["missing_must_have_spaces"]:
                lines.append("- WARN missing or unnamed: " + space)
            lines.append("")
            lines.append("A missing name can mean a missing space, an outsourced")
            lines.append("function, or a different name. Confirm which one it is.")
        else:
            lines.append("- None. Every must-have space is named.")
    lines.append("")
    return "\n".join(lines)


def template(profile, scale=None):
    return {
        "typology": profile["id"],
        "scale": scale or "medium",
        "spaces": list(profile["must_have_spaces"]),
        "answers": {check["id"]: "unknown" for check in profile["checks"]},
        "pattern_answers": {},
        "_help": ("Set each answer to pass, warn, fail, or unknown. "
                  "Delete spaces the project does not have. "
                  "A missing answer counts as unknown, never as pass."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Check a design self-description against a typology profile.")
    parser.add_argument("--typology", help="typology id, name, or alias")
    parser.add_argument("--scale", choices=SCALE_BANDS,
                        help="scale band; overrides the answers file")
    parser.add_argument("--answers", help="path to the answers JSON file")
    parser.add_argument("--template", action="store_true",
                        help="print a blank answers template and exit")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    args = parser.parse_args(argv)
    data = load_data()

    payload = {}
    if args.answers:
        try:
            with open(args.answers, encoding="utf-8") as handle:
                payload = json.load(handle)
        except (OSError, ValueError) as error:
            print("Cannot read answers file: {}".format(error), file=sys.stderr)
            return 2
        if not isinstance(payload, dict):
            print("Answers file must hold one JSON object.", file=sys.stderr)
            return 2

    query = args.typology or payload.get("typology")
    if not query:
        parser.error("give --typology, or set typology in the answers file")
    profile = find_exact(data, query)
    if profile is None:
        print("No exact typology match for: {}".format(query), file=sys.stderr)
        for item in candidates(data, query):
            print("  candidate: {} ({})".format(item["id"], item["name_en"]),
                  file=sys.stderr)
        return 2

    if args.template:
        print(json.dumps(template(profile, args.scale),
                         ensure_ascii=False, indent=2))
        return 0
    if not args.answers:
        parser.error("give --answers <file>, or use --template to make one")

    if args.scale:
        payload["scale"] = args.scale
    if payload.get("scale") and payload["scale"] not in SCALE_BANDS:
        print("scale must be small, medium, or large.", file=sys.stderr)
        return 2

    report, errors = evaluate(data, profile, payload)
    if errors:
        for error in errors:
            print("Input error: " + error, file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(report_markdown(profile, report), end="")
    return 1 if report["counts"]["fail"] else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
