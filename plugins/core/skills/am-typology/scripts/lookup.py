#!/usr/bin/env python3
"""Look up one building typology profile, list types, or compare two types.

Examples:
    python lookup.py hospital
    python lookup.py MOB --scale large
    python lookup.py clinic --field circulation
    python lookup.py --list --separation extreme
    python lookup.py --compare hospital clinic
    python lookup.py hotel --format json

A name or alias must match exactly (case and spacing do not matter).
On a miss the script prints candidates and exits 2. It never guesses.
Numbers are typical ranges, not code values. Occupancy is an IBC
tendency; confirm it with the local code and the authority.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from typology_data import SCALE_BANDS, candidates, find_exact, load_data  # noqa: E402

FIELDS = ("must-have", "circulation", "separation", "scale", "structure",
          "code", "checks", "thresholds")


def range_text(values):
    if not values:
        return "varies; see notes"
    return "{} to {} m (typical range)".format(values[0], values[1])


def profile_markdown(profile, scale=None, field=None):
    lines = []
    occ = profile["occupancy_tendency"]
    if field is None:
        lines.append("# {} ({})".format(profile["name_en"], profile["name_zh"]))
        lines.append("")
        lines.append("- Id: `{}`".format(profile["id"]))
        lines.append("- Set: {}".format(profile.get("set", "core")))
        lines.append("- Aliases: {}".format(", ".join(profile["aliases"])))
        lines.append("- Occupancy tendency ({}): {}. {}".format(
            occ["system"], ", ".join(occ["groups"]), occ["notes"]))
        lines.append("- Separation intensity: {}".format(profile["separation_intensity"]))
        lines.append("- Scale sensitivity: {}".format(profile["scale_sensitivity"]))
        lines.append("- Profile file: `{}`".format(profile["profile_file"]))
        lines.append("")
        lines.append("Numbers are typical ranges for order-of-magnitude judgement.")
        lines.append("They are not code values and not design values.")
        lines.append("")

    def want(name):
        return field is None or field == name

    if want("thresholds"):
        lines.append("## Threshold questions (ask first)")
        lines.append("")
        if profile["threshold_questions"]:
            for question in profile["threshold_questions"]:
                lines.append("- " + question)
        else:
            lines.append("- None. This type has no known threshold flip.")
        lines.append("")
    if want("must-have"):
        lines.append("## Must-have spaces")
        lines.append("")
        for space in profile["must_have_spaces"]:
            lines.append("- " + space)
        lines.append("")
    if want("circulation"):
        circ = profile["circulation"]
        lines.append("## Circulation")
        lines.append("")
        lines.append("- Streams: " + "; ".join(circ["streams"]))
        lines.append("- Entrance hierarchy: " + "; ".join(circ["entrance_hierarchy"]))
        lines.append("")
        lines.append(circ["notes"])
        lines.append("")
    if want("separation"):
        lines.append("## Separation")
        lines.append("")
        for item in profile["separation"]:
            lines.append("- **{}**: {}".format(item["type"], item["rule"]))
        lines.append("")
    if want("scale"):
        lines.append("## Scale variants")
        lines.append("")
        if scale:
            lines.append("- **{}**: {}".format(scale, profile["scale_variants"][scale]))
        else:
            for band in SCALE_BANDS:
                lines.append("- **{}**: {}".format(band, profile["scale_variants"][band]))
            lines.append("")
            lines.append("Pick a scale band (small, medium, large) before you apply")
            lines.append("this profile. Scale changes the logic, not only the area.")
        lines.append("")
    if want("structure"):
        structure = profile["structure"]
        lines.append("## Structure, floor height, grid (typical ranges)")
        lines.append("")
        lines.append("- Floor to floor: " + range_text(structure.get("floor_to_floor_m")))
        lines.append("- Grid: " + range_text(structure.get("grid_m")))
        lines.append("- Notes: " + structure["notes"])
        if structure.get("range_strength"):
            lines.append("- Range strength: {}. {}".format(
                structure["range_strength"], structure.get("range_basis", "")))
        lines.append("")
    if want("code"):
        lines.append("## Code watch points")
        lines.append("")
        for item in profile["code_watch"]:
            lines.append("- " + item)
        lines.append("")
    if want("checks"):
        lines.append("## Checks (question, then failure signal)")
        lines.append("")
        for check in profile["checks"]:
            lines.append("- `{}` (pattern: {})".format(check["id"], check["pattern_ref"]))
            lines.append("  - Ask: " + check["ask"])
            lines.append("  - Fail signal: " + check["fail_signal"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def list_markdown(data, separation=None, scale_sensitivity=None):
    rows = []
    for profile in data["typologies"]:
        if separation and profile["separation_intensity"] != separation:
            continue
        if scale_sensitivity and profile["scale_sensitivity"] != scale_sensitivity:
            continue
        rows.append(profile)
    lines = ["| Id | Type | Set | Occupancy tendency | Separation | Scale sensitivity |",
             "|---|---|---|---|---|---|"]
    for profile in rows:
        lines.append("| `{}` | {} | {} | {} | {} | {} |".format(
            profile["id"], profile["name_en"], profile.get("set", "core"),
            ", ".join(profile["occupancy_tendency"]["groups"]),
            profile["separation_intensity"], profile["scale_sensitivity"]))
    lines.append("")
    lines.append("{} type(s).".format(len(rows)))
    return "\n".join(lines) + "\n", rows


def compare_markdown(first, second):
    def cell(profile, key):
        if key == "occupancy":
            occ = profile["occupancy_tendency"]
            return "{} ({})".format(", ".join(occ["groups"]), occ["notes"])
        if key == "streams":
            return "; ".join(profile["circulation"]["streams"])
        if key == "separation_rules":
            return "; ".join(item["type"] for item in profile["separation"])
        if key == "must_have":
            return "; ".join(profile["must_have_spaces"][:6])
        if key == "structure":
            structure = profile["structure"]
            return "floor to floor {}; grid {}".format(
                range_text(structure.get("floor_to_floor_m")),
                range_text(structure.get("grid_m")))
        return str(profile[key])

    rows = [
        ("Occupancy tendency", "occupancy"),
        ("Separation intensity", "separation_intensity"),
        ("Scale sensitivity", "scale_sensitivity"),
        ("Circulation streams", "streams"),
        ("Separation rules", "separation_rules"),
        ("Must-have spaces (first six)", "must_have"),
        ("Structure (typical ranges)", "structure"),
    ]
    lines = ["| Field | {} | {} |".format(first["name_en"], second["name_en"]),
             "|---|---|---|"]
    for label, key in rows:
        lines.append("| {} | {} | {} |".format(
            label, cell(first, key).replace("|", "/"),
            cell(second, key).replace("|", "/")))
    lines.append("")
    lines.append("For a combined project, also read references/patterns.md and")
    lines.append("check the separation between the two uses.")
    return "\n".join(lines) + "\n"


def resolve_or_report(data, query):
    profile = find_exact(data, query)
    if profile is not None:
        return profile
    near = candidates(data, query)
    print("No exact typology match for: {}".format(query), file=sys.stderr)
    if near:
        print("Candidates (pick one; the script does not guess):", file=sys.stderr)
        for item in near:
            print("  {}  {}  aliases: {}".format(
                item["id"], item["name_en"], ", ".join(item["aliases"])),
                file=sys.stderr)
    else:
        print("Run with --list to see all 37 types (core 30 + appendix 7).", file=sys.stderr)
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="Look up a building typology profile.")
    parser.add_argument("query", nargs="?", help="typology id, name, or alias")
    parser.add_argument("--scale", choices=SCALE_BANDS,
                        help="show only this scale variant")
    parser.add_argument("--field", choices=FIELDS, help="show only this field")
    parser.add_argument("--format", choices=("md", "json"), default="md")
    parser.add_argument("--list", action="store_true", help="list typologies")
    parser.add_argument("--separation",
                        choices=("low", "medium", "medium-high", "high", "extreme"),
                        help="with --list: keep only this separation intensity")
    parser.add_argument("--scale-sensitivity",
                        choices=("low", "medium", "medium-high", "high", "extreme"),
                        help="with --list: keep only this scale sensitivity")
    parser.add_argument("--compare", nargs=2, metavar=("TYPE_A", "TYPE_B"),
                        help="compare two typologies")
    args = parser.parse_args(argv)
    data = load_data()

    if args.list:
        text, rows = list_markdown(data, args.separation, args.scale_sensitivity)
        if args.format == "json":
            print(json.dumps([{
                "id": p["id"], "set": p.get("set", "core"),
                "name_en": p["name_en"],
                "occupancy_groups": p["occupancy_tendency"]["groups"],
                "separation_intensity": p["separation_intensity"],
                "scale_sensitivity": p["scale_sensitivity"],
            } for p in rows], ensure_ascii=False, indent=2))
        else:
            print(text, end="")
        return 0

    if args.compare:
        first = resolve_or_report(data, args.compare[0])
        second = resolve_or_report(data, args.compare[1])
        if first is None or second is None:
            return 2
        if args.format == "json":
            print(json.dumps({"compare": [first, second]},
                             ensure_ascii=False, indent=2))
        else:
            print(compare_markdown(first, second), end="")
        return 0

    if not args.query:
        parser.error("give a typology name or alias, or use --list / --compare")
    profile = resolve_or_report(data, args.query)
    if profile is None:
        return 2
    if args.format == "json":
        out = dict(profile)
        if args.scale:
            out["scale_variants"] = {args.scale: profile["scale_variants"][args.scale]}
            out["selected_scale"] = args.scale
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(profile_markdown(profile, scale=args.scale, field=args.field), end="")
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
