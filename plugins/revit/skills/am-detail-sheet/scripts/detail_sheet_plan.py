# -*- coding: utf-8 -*-
"""Pure planner for am-detail-sheet. No Revit imports. CPython 3.

Turns one spec JSON into one plan JSON for a new detail sheet:

- template top 3, counted from what existing Detail views use;
- each mark resolved: look direction, cut snapped to a model edge
  (for example a floor sketch profile edge) when one is near, an
  estimate flag when the position comes from a screenshot, and a
  flag when no transition edge is near. A mark is never dropped:
  make it and flag it;
- the CreateDetail box frame per mark (BasisZ = look direction)
  and the post-creation look-direction check;
- the new sheet from its neighbour: title block, series, group,
  order, and the next free sheet number;
- viewport layout inside the title-block bounds, rows against the
  right edge, with a bounds check per viewport;
- detail numbers. Default scheme "row": the tens digit is the row
  (1x = bottom row, 2x = next up), the units digit counts from the
  right edge (10 is the rightmost in the bottom row, 11 is to its
  left), gaps fall on the left. This is one office pattern read
  from neighbouring sheets in a field report; it is configurable
  (scheme, row_base, units_start, count_from) and is not a rule
  for every model. Schemes "plain" (1, 2, 3) and "decade" (the
  am-safe-change detail-views proposal) are the other options.
  Each number also gets a temporary unique value, because Revit
  refuses duplicate detail numbers on one sheet while renumbering;
- the plan-marker filter proposal with its blast radius: how many
  plans use the template that would change.

Usage:
  python detail_sheet_plan.py plan --spec spec.json --out plan.json

Exit code 1 means the plan is BLOCKED (a warning with severity
"error"). The plan file is still written, with every mark listed.
"""
import argparse
import json
import math
import re
import sys

UP = [0.0, 0.0, 1.0]
DEFAULT_NUMBERING = {"scheme": "row", "row_base": 1, "units_start": 0,
                     "count_from": "right", "temp_prefix": "TMP-"}


def _unit2(v):
    n = math.hypot(v[0], v[1])
    if n < 1e-9:
        raise ValueError("A cut line needs two different points.")
    return [v[0] / n, v[1] / n]


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0]]


def look_from_bar_side(start, end, bar_side):
    """Unit look direction (x, y, 0), perpendicular to the cut line,
    towards the side of bar_side (a point on the thick bar or arrow).
    The bar side decides, not the order of the two ends: reviewers
    often draw the head and the tail mirrored."""
    d = _unit2([end[0] - start[0], end[1] - start[1]])
    normal = [-d[1], d[0]]
    mid = [(start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0]
    side = (bar_side[0] - mid[0]) * normal[0] + (bar_side[1] - mid[1]) * normal[1]
    if abs(side) < 1e-9:
        raise ValueError("The bar side point is on the cut line. Pick a point on the bar.")
    if side < 0:
        normal = [-normal[0], -normal[1]]
    return [normal[0], normal[1], 0.0]


def detail_box(start, end, look, bottom_z, top_z, depth, padding=0.0):
    """Frame and extents for ViewSection.CreateDetail for one cut.

    CreateDetail reads BasisZ as the look-into direction. The frame
    is right-handed: BasisZ = look, BasisY = up, BasisX = up x look.
    The origin is on the cut line, so the cut plane is local z = 0
    and the far clip is z = depth. bottom_z and top_z are absolute
    elevations (ft). padding (ft) widens the crop on each side.
    """
    if top_z <= bottom_z:
        raise ValueError("top_z must be above bottom_z.")
    if depth <= 0:
        raise ValueError("depth must be more than 0.")
    lk = _unit2(look[:2])
    d = _unit2([end[0] - start[0], end[1] - start[1]])
    if abs(d[0] * lk[0] + d[1] * lk[1]) > 1e-6:
        raise ValueError("The look direction must be perpendicular to the cut line.")
    look3 = [lk[0], lk[1], 0.0]
    half = math.hypot(end[0] - start[0], end[1] - start[1]) / 2.0 + padding
    origin = [(start[0] + end[0]) / 2.0, (start[1] + end[1]) / 2.0, 0.0]
    return {"origin": origin, "basis_x": _cross(UP, look3),
            "basis_y": list(UP), "basis_z": look3,
            "min": [-half, float(bottom_z), 0.0],
            "max": [half, float(top_z), float(depth)]}


def view_direction_ok(view_direction, look, tolerance=1e-6):
    """True when a new view's ViewDirection (towards the viewer) is
    -look. Run this right after CreateDetail: Revit can silently
    flip a detail to look the other way."""
    n = math.sqrt(sum(c * c for c in view_direction))
    if n < 1e-12:
        return False
    dot = -sum(a * b for a, b in zip(view_direction, look)) / n
    return dot >= 1.0 - tolerance


def compass(look):
    """Compass word for a plan look direction, for the preview table."""
    names = ["east", "north-east", "north", "north-west",
             "west", "south-west", "south", "south-east"]
    angle = math.degrees(math.atan2(look[1], look[0])) % 360.0
    return names[int((angle + 22.5) // 45) % 8]


def template_top3(usage):
    """Top 3 view templates by use count among existing Detail views.

    usage: [{"template": name, "count": n}, ...] or {name: n}.
    Ties break by name, so the result is stable. Each row carries
    its share of all counted Detail views."""
    if isinstance(usage, dict):
        rows = [{"template": k, "count": int(v)} for k, v in usage.items()]
    else:
        rows = [{"template": r["template"], "count": int(r["count"])}
                for r in usage or []]
    total = sum(r["count"] for r in rows)
    rows.sort(key=lambda r: (-r["count"], r["template"]))
    top = []
    for r in rows[:3]:
        top.append({"template": r["template"], "count": r["count"],
                    "share": (r["count"] / float(total)) if total else 0.0})
    return {"top3": top, "templates_seen": len(rows), "detail_views_counted": total}


def next_free_sheet_number(neighbour_number, existing_numbers):
    """Next free sheet number after the neighbour, same prefix shape.

    "A-470" with A-470 and A-471 taken gives "A-472". A number with
    no trailing digits is returned with "-1" added until free."""
    taken = set(str(n).strip().upper() for n in existing_numbers or [])
    text = str(neighbour_number).strip()
    m = re.match(r"^(.*?)(\d+)$", text)
    if not m:
        cand = text + "-1"
        n = 1
        while cand.upper() in taken:
            n += 1
            cand = "%s-%d" % (text, n)
        return cand
    prefix, digits = m.group(1), m.group(2)
    value = int(digits) + 1
    while True:
        cand = prefix + str(value).zfill(len(digits))
        if cand.upper() not in taken:
            return cand
        value += 1


def _angle_between_lines(a1, a2, b1, b2):
    da = _unit2([a2[0] - a1[0], a2[1] - a1[1]])
    db = _unit2([b2[0] - b1[0], b2[1] - b1[1]])
    c = min(1.0, abs(da[0] * db[0] + da[1] * db[1]))
    return math.degrees(math.acos(c))


def snap_cut(mark, edges, tolerance_ft=1.0, max_angle_deg=10.0):
    """Snap one cut to the nearest near-parallel model edge.

    edges are model lines near the mark, for example floor sketch
    profile edges: [{"start": [x, y], "end": [x, y], "label": str}].
    The cut shifts sideways onto the edge line; its ends and length
    stay. Returns (start, end, edge_or_None, shift_ft). No edge in
    tolerance returns the mark unchanged and edge None: the caller
    flags it, never drops it."""
    start, end = mark["start"], mark["end"]
    d = _unit2([end[0] - start[0], end[1] - start[1]])
    normal = [-d[1], d[0]]
    cut_len = math.hypot(end[0] - start[0], end[1] - start[1])
    best = None
    for edge in edges or []:
        if _angle_between_lines(start, end, edge["start"], edge["end"]) > max_angle_deg:
            continue
        # The edge must overlap the cut along its length; a far-away
        # edge on the same infinite line is not this mark's transition.
        t = sorted((p[0] - start[0]) * d[0] + (p[1] - start[1]) * d[1]
                   for p in (edge["start"], edge["end"]))
        if t[1] < -tolerance_ft or t[0] > cut_len + tolerance_ft:
            continue
        # Signed distance from the cut line to the edge midpoint.
        mid = [(edge["start"][0] + edge["end"][0]) / 2.0,
               (edge["start"][1] + edge["end"][1]) / 2.0]
        dist = (mid[0] - start[0]) * normal[0] + (mid[1] - start[1]) * normal[1]
        if abs(dist) <= tolerance_ft and (best is None or abs(dist) < abs(best[1])):
            best = (edge, dist)
    if best is None:
        return list(start), list(end), None, 0.0
    edge, dist = best
    shift = [normal[0] * dist, normal[1] * dist]
    return ([start[0] + shift[0], start[1] + shift[1]],
            [end[0] + shift[0], end[1] + shift[1]], edge, abs(dist))


def layout_rows(count, bounds, viewport):
    """Right-aligned rows of equal viewports inside title-block bounds.

    bounds: {"min_x", "min_y", "max_x", "max_y"} in sheet feet.
    viewport: {"width", "height", "gap_x", "gap_y", "margin"}.
    Rows fill bottom row first; each row sits against the right
    edge, so gaps fall on the left. Returns one dict per item in
    input order: {"row", "col_from_right", "center": [x, y],
    "inside": bool}. Items that do not fit keep a row above the
    bounds and inside=False; they are flagged, never dropped."""
    width = float(viewport["width"])
    height = float(viewport["height"])
    gap_x = float(viewport.get("gap_x", 0.25))
    gap_y = float(viewport.get("gap_y", 0.25))
    margin = float(viewport.get("margin", 0.25))
    inner_w = (bounds["max_x"] - bounds["min_x"]) - 2 * margin
    per_row = int((inner_w + gap_x) // (width + gap_x))
    if per_row < 1:
        per_row = 1
    placed = []
    for i in range(count):
        row = i // per_row
        in_row = i % per_row
        # How many items this row holds (last row can be short).
        row_count = min(per_row, count - row * per_row)
        col_from_right = row_count - 1 - in_row
        right = bounds["max_x"] - margin
        cx = right - width / 2.0 - col_from_right * (width + gap_x)
        cy = bounds["min_y"] + margin + height / 2.0 + row * (height + gap_y)
        inside = (cx - width / 2.0 >= bounds["min_x"] + margin - 1e-9 and
                  cx + width / 2.0 <= bounds["max_x"] - margin + 1e-9 and
                  cy - height / 2.0 >= bounds["min_y"] + margin - 1e-9 and
                  cy + height / 2.0 <= bounds["max_y"] - margin + 1e-9)
        placed.append({"row": row, "col_from_right": col_from_right,
                       "center": [cx, cy], "inside": inside})
    return placed


def detail_numbers(placed, numbering=None, existing=None):
    """Detail number and temporary unique value per placed viewport.

    numbering keys: scheme ("row" default, "plain", "decade"),
    row_base (tens digit of the bottom row, default 1), units_start
    (units digit at the counting edge, default 0), count_from
    ("right" default, or "left"), temp_prefix (default "TMP-").
    Returns (rows, problems): rows align with placed; problems are
    strings for numbers that collide or overflow the units digit."""
    cfg = dict(DEFAULT_NUMBERING)
    cfg.update(numbering or {})
    scheme = cfg["scheme"]
    problems = []
    numbers = []
    if scheme == "row":
        for p in placed:
            if cfg["count_from"] == "right":
                units = cfg["units_start"] + p["col_from_right"]
            else:
                # col_from_left is not stored; derive from the row width.
                units = cfg["units_start"] + p["col_from_left"]
            if units > 9:
                problems.append(
                    "Row %d needs units digit %d; the row scheme holds "
                    "10 viewports per row. Use another scheme or split "
                    "the sheet." % (p["row"] + cfg["row_base"], units))
            numbers.append(str((cfg["row_base"] + p["row"]) * 10 + units))
    elif scheme == "plain":
        start = 1
        taken = set(str(n) for n in existing or [])
        for _ in placed:
            while str(start) in taken:
                start += 1
            numbers.append(str(start))
            taken.add(str(start))
            start += 1
    elif scheme == "decade":
        ints = []
        for n in existing or []:
            try:
                ints.append(int(str(n).strip()))
            except ValueError:
                pass
        value = (max(ints) + 1) if ints else 10
        for i in range(len(placed)):
            if i > 0:
                value = (value // 10 + 1) * 10
            numbers.append(str(value))
    else:
        problems.append("Unknown numbering scheme %r; use row, plain or decade."
                        % (scheme,))
        numbers = [str(i + 1) for i in range(len(placed))]
    taken = set(str(n) for n in existing or [])
    seen = set()
    rows = []
    for i, number in enumerate(numbers):
        if number in taken:
            problems.append("Detail number %s is already used on the sheet." % number)
        if number in seen:
            problems.append("Detail number %s is proposed twice." % number)
        seen.add(number)
        rows.append({"detail_number": number,
                     "temp_number": "%s%d" % (cfg["temp_prefix"], i + 1)})
    return rows, problems


def plan_marker_proposal(plan_marker, sheet_number):
    """Sections-category filter proposal for plan markers, or None.

    When the plan template hides the Sections category, new detail
    markers do not draw. The field-proven fix is a view filter on
    the Sections category (not on the markers' own Views category,
    which offers only Workset) with the rule Sheet Number does not
    equal the new sheet, set to hidden: only markers for details on
    the new sheet show. A template change reaches every plan that
    uses the template, so the proposal names that blast radius and
    offers a per-plan template copy. Ask before applying."""
    if not plan_marker or not plan_marker.get("sections_hidden"):
        return None
    plans = int(plan_marker.get("plans_using_template", 1))
    return {
        "filter_category": "Sections",
        "rule": "Sheet Number does not equal %s" % sheet_number,
        "visibility": "hidden",
        "template": plan_marker.get("template"),
        "plans_affected": plans,
        "existing_markers_hidden": plan_marker.get("existing_marker_count"),
        "warning": ("This changes the shared template, so it reaches "
                    "%d plan(s). Ask first; offer a per-plan template "
                    "copy. A dry run cannot show markers: capture the "
                    "plan after approval as the visual check." % plans),
        "ask_first": True,
    }


def build_plan(spec):
    """One plan dict from one spec dict. See the module docstring."""
    warnings = []

    def warn(code, message, severity="warning"):
        warnings.append({"code": code, "severity": severity, "message": message})

    marks = spec.get("marks") or []
    if not marks:
        warn("no_marks", "The spec has no marks. Nothing to plan.", "error")
    neighbour = spec.get("neighbour_sheet") or {}
    if not neighbour.get("number"):
        warn("no_neighbour",
             "No neighbour sheet in the spec. The new sheet copies its "
             "title block, series, group and order from a neighbour; "
             "read one first.", "error")
    detail_types = [t for t in spec.get("detail_types") or []
                    if str(t.get("family", "Detail")).lower() == "detail"]
    if spec.get("detail_types") and not detail_types:
        warn("no_detail_type",
             "No Detail-family view type in the read. Section-family "
             "types make section views, not detail views.", "error")

    templates = template_top3(spec.get("template_usage"))
    if not templates["top3"]:
        warn("no_templates",
             "No template usage counted. Read the templates of the "
             "existing Detail views before you pick one.")

    sheet_number = None
    if neighbour.get("number"):
        sheet_number = next_free_sheet_number(
            neighbour["number"], spec.get("existing_sheet_numbers"))

    edges = spec.get("edges") or []
    tolerance = float(spec.get("snap_tolerance_ft", 1.0))
    resolved = []
    for mark in marks:
        flags = []
        if mark.get("look"):
            look = _unit2(mark["look"][:2]) + [0.0]
        elif mark.get("bar_side"):
            look = look_from_bar_side(mark["start"], mark["end"], mark["bar_side"])
        else:
            warn("no_look", "Mark %s has no look direction and no bar "
                 "side point." % mark.get("name"), "error")
            look = [0.0, 1.0, 0.0]
        start, end, edge, shift = snap_cut(mark, edges, tolerance)
        if edge is not None:
            flags.append("snapped to %s (shift %.2f ft)"
                         % (edge.get("label", "a model edge"), shift))
        elif edges:
            flags.append("no transition edge near this mark; make it "
                         "and flag it, do not drop it")
        if mark.get("source") == "screenshot" and edge is None:
            flags.append("position is a screenshot estimate; capture "
                         "it for confirmation before any write")
        if mark.get("flag"):
            flags.append(str(mark["flag"]))
        box = detail_box(start, end, look,
                         float(mark.get("bottom_z", 0.0)),
                         float(mark.get("top_z", 10.0)),
                         float(mark.get("depth", 5.0)),
                         float(mark.get("padding", 0.0)))
        resolved.append({"name": mark.get("name"), "start": start,
                         "end": end, "look": look,
                         "look_compass": compass(look), "box": box,
                         "snapped_edge": (edge or {}).get("label"),
                         "flags": flags})

    bounds = spec.get("title_block_bounds")
    viewport = spec.get("viewport") or {"width": 1.5, "height": 1.0}
    placed = []
    if bounds and resolved:
        placed = layout_rows(len(resolved), bounds, viewport)
        # col_from_left, for count_from="left".
        rows = {}
        for p in placed:
            rows.setdefault(p["row"], []).append(p)
        for row_items in rows.values():
            width = len(row_items)
            for p in row_items:
                p["col_from_left"] = width - 1 - p["col_from_right"]
        outside = [resolved[i]["name"] for i, p in enumerate(placed)
                   if not p["inside"]]
        if outside:
            warn("outside_title_block",
                 "These viewports fall outside the title-block bounds: "
                 "%s. Use a smaller viewport, another sheet, or split "
                 "the set. Placing by pitch with no bounds check is "
                 "not safe." % ", ".join(str(n) for n in outside), "error")
    elif resolved:
        warn("no_bounds",
             "No title-block bounds in the spec. Read the title block "
             "and the neighbour viewport boxes before layout.", "error")
        placed = [{"row": 0, "col_from_right": len(resolved) - 1 - i,
                   "col_from_left": i, "center": None, "inside": False}
                  for i in range(len(resolved))]

    numbers, problems = detail_numbers(
        placed, spec.get("numbering"), spec.get("existing_detail_numbers"))
    for problem in problems:
        warn("numbering", problem, "error")

    viewports = []
    for i, p in enumerate(placed):
        viewports.append({
            "view_name": resolved[i]["name"],
            "row": p["row"], "center": p["center"], "inside": p["inside"],
            "detail_number": numbers[i]["detail_number"],
            "temp_number": numbers[i]["temp_number"],
            "viewport_type_id": neighbour.get("viewport_type_id"),
            "label_offset": neighbour.get("label_offset"),
            "label_line_length": neighbour.get("label_line_length"),
        })

    return {
        "sheet": {"number": sheet_number,
                  "name": spec.get("sheet_name"),
                  "neighbour_number": neighbour.get("number"),
                  "title_block_type_id": neighbour.get("title_block_type_id"),
                  "series": neighbour.get("series"),
                  "group": neighbour.get("group"),
                  "order": neighbour.get("order"),
                  "capture_by": "sheet name, not sheet number"},
        "detail_type": detail_types[0] if detail_types else None,
        "templates": templates,
        "marks": resolved,
        "viewports": viewports,
        "numbering": dict(DEFAULT_NUMBERING, **(spec.get("numbering") or {})),
        "plan_marker_filter": plan_marker_proposal(
            spec.get("plan_marker"), sheet_number),
        "steps": [
            "Create each detail view with CreateDetail; assert the look "
            "direction at once (ViewDirection is -look).",
            "Set the view name and the chosen template.",
            "Create the sheet from the neighbour title block; copy "
            "series, group and order; use the next free number.",
            "Place each viewport; copy the neighbour viewport type "
            "(ChangeTypeId, then Regenerate, then SetBoxCenter).",
            "Set detail numbers through the temporary unique values "
            "first, then the final numbers.",
            "Capture the sheet by its name and check it.",
            "Open the new sheet in Revit; offer a reopen step.",
            "Tell the user nothing was synchronised with central.",
        ],
        "warnings": warnings,
        "blocked": any(w["severity"] == "error" for w in warnings),
    }


def text_table(plan):
    lines = []
    sheet = plan["sheet"]
    lines.append("New sheet %s (neighbour %s)" % (sheet["number"],
                                                  sheet["neighbour_number"]))
    top = plan["templates"]["top3"]
    if top:
        lines.append("Templates (top 3 of %d): %s" % (
            plan["templates"]["templates_seen"],
            ", ".join("%s x%d" % (t["template"], t["count"]) for t in top)))
    lines.append("%-24s %-10s %-8s %s" % ("View", "Looks", "Number", "Flags"))
    for mark, vp in zip(plan["marks"], plan["viewports"]):
        lines.append("%-24s %-10s %-8s %s" % (
            mark["name"], mark["look_compass"], vp["detail_number"],
            "; ".join(mark["flags"]) or "-"))
    for w in plan["warnings"]:
        lines.append("%s: %s" % (w["severity"].upper(), w["message"]))
    if plan["plan_marker_filter"]:
        lines.append("Plan markers: " + plan["plan_marker_filter"]["warning"])
    lines.append("BLOCKED" if plan["blocked"] else "PLAN READY")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command")
    plan_p = sub.add_parser("plan")
    plan_p.add_argument("--spec", required=True)
    plan_p.add_argument("--out")
    args = parser.parse_args(argv)
    if args.command != "plan":
        parser.print_help()
        return 2
    with open(args.spec, "r", encoding="utf-8") as fh:
        spec = json.load(fh)
    plan = build_plan(spec)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(plan, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    print(text_table(plan))
    return 1 if plan["blocked"] else 0


if __name__ == "__main__":
    sys.exit(main())
