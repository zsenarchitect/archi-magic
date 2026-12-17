#!/usr/bin/env python3
"""Scripted design-principle checks for am-design-principles.

Reads one layout description JSON file and runs the 18 scripted checks
(19 rule IDs; one check covers ORG-11 and CIR-04) from data/rules.json.
Each result is pass, warn, fail, or unknown. Unknown means the input
lacks the data for that check; it is never a pass.

Thresholds are adjustable defaults set for checkability. They are not
claims from the cited books. Override them in the input JSON:

    {"thresholds": {"PRO-02": {"pass_deviation_pct": 2.0}}}

Usage:
    python review.py layout.json            # JSON report on stdout
    python review.py layout.json --text     # one line per rule
    python review.py - < layout.json        # read stdin

Exit code: 0 = no fail, 1 = at least one fail, 2 = bad input.
Standard library only. ASCII only.
"""

import json
import math
import sys
from pathlib import Path

RULES_PATH = Path(__file__).resolve().parents[1] / "data" / "rules.json"
PHI = 1.6180339887
ORDER_RATIOS = {"tuscan": 7.0, "doric": 8.0, "ionic": 9.0,
                "corinthian": 10.0, "composite": 10.0}
# Modulor series values in cm (red and blue), as listed in the reference.
MODULOR_CM = [27, 43, 70, 113, 183, 296, 53, 86, 140, 226, 366]


def load_defaults():
    with open(RULES_PATH, encoding="utf-8") as handle:
        data = json.load(handle)
    return {r["id"]: dict(r["default_thresholds"]) for r in data["rules"]
            if r["scriptable"]}


def result(rule_id, status, evidence, message):
    return {"rule_id": rule_id, "status": status,
            "evidence": evidence, "message": message}


def unknown(rule_id, need):
    return result(rule_id, "unknown", {},
                  "No data for this check. Supply %s." % need)


def num(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def grade(rate, pass_max, warn_max):
    if rate <= pass_max:
        return "pass"
    if rate <= warn_max:
        return "warn"
    return "fail"


WORST = {"pass": 0, "warn": 1, "fail": 2, "unknown": 3}


def worst(statuses):
    known = [s for s in statuses if s != "unknown"]
    if not known:
        return "unknown"
    return max(known, key=lambda s: WORST[s])


# --- ORD-03 symmetry -------------------------------------------------------
def check_ord03(data, th):
    sym = data.get("symmetry")
    if not isinstance(sym, dict) or not sym.get("elements"):
        return [unknown("ORD-03", "symmetry.elements with x_m and y_m")]
    elements = [e for e in sym["elements"]
                if isinstance(e, dict) and num(e.get("x_m")) and num(e.get("y_m"))]
    if len(elements) < 2:
        return [unknown("ORD-03", "at least two symmetry elements")]
    tol = th["match_tolerance_m"]
    stype = str(sym.get("type", "bilateral")).lower()
    unmatched = []
    if stype == "radial":
        center = sym.get("center") or {}
        if not (num(center.get("x_m")) and num(center.get("y_m"))):
            return [unknown("ORD-03", "symmetry.center for radial symmetry")]
        cx, cy = center["x_m"], center["y_m"]
        radii = {}
        for e in elements:
            r = round(math.hypot(e["x_m"] - cx, e["y_m"] - cy), 1)
            ang = math.degrees(math.atan2(e["y_m"] - cy, e["x_m"] - cx)) % 360
            radii.setdefault(r, []).append(ang)
        gaps = []
        for angles in radii.values():
            if len(angles) < 3:
                continue
            angles.sort()
            gaps += [b - a for a, b in zip(angles, angles[1:] + [angles[0] + 360])]
        if not gaps:
            return [unknown("ORD-03", "three or more elements on one radius")]
        mean = sum(gaps) / len(gaps)
        cv = (math.sqrt(sum((g - mean) ** 2 for g in gaps) / len(gaps)) / mean
              if mean else 0.0)
        rate = max(0.0, 1.0 - cv)
        evidence = {"type": "radial", "angular_gap_cv": round(cv, 4),
                    "match_rate": round(rate, 4)}
    else:
        axis = sym.get("axis") or {}
        orientation = str(axis.get("orientation", "vertical")).lower()
        pos = axis.get("position_m")
        if not num(pos):
            return [unknown("ORD-03", "symmetry.axis.position_m")]
        points = [(e["x_m"], e["y_m"]) for e in elements]
        for e, (x, y) in zip(elements, points):
            if orientation == "horizontal":
                mirror = (x, 2 * pos - y)
            else:
                mirror = (2 * pos - x, y)
            if not any(abs(mirror[0] - px) <= tol and abs(mirror[1] - py) <= tol
                       for px, py in points):
                unmatched.append(e.get("id", "element"))
        rate = 1.0 - len(unmatched) / len(elements)
        evidence = {"type": "bilateral", "axis_orientation": orientation,
                    "axis_position_m": pos, "elements": len(elements),
                    "unmatched": unmatched, "match_rate": round(rate, 4)}
    if rate >= th["pass_match_rate"]:
        status, msg = "pass", "Mirror match rate meets the default."
    elif rate >= th["warn_match_rate"]:
        status, msg = "warn", "Some elements have no mirror partner. Confirm each break is intentional (ORD-04)."
    else:
        status, msg = "fail", "Claimed symmetry does not hold. Unmatched elements read as errors, not as intentional breaks."
    return [result("ORD-03", status, evidence, msg)]


# --- ORD-08 rhythm ---------------------------------------------------------
def check_ord08(data, th):
    rhythm = data.get("rhythm") or {}
    positions = rhythm.get("positions_m") if isinstance(rhythm, dict) else None
    if not positions or len(positions) < 3 or not all(num(p) for p in positions):
        return [unknown("ORD-08", "rhythm.positions_m with at least three positions")]
    positions = sorted(positions)
    spacings = [round(b - a, 6) for a, b in zip(positions, positions[1:])]
    if any(s <= 0 for s in spacings):
        return [result("ORD-08", "fail", {"spacings_m": spacings},
                       "Duplicate or overlapping unit positions.")]
    mean = sum(spacings) / len(spacings)
    cv = math.sqrt(sum((s - mean) ** 2 for s in spacings) / len(spacings)) / mean
    # ABAB pattern: two spacing values in strict alternation also passes.
    pattern = None
    if len(spacings) >= 4:
        a_vals = spacings[0::2]
        b_vals = spacings[1::2]
        if (max(a_vals) - min(a_vals) <= 0.01 * mean
                and max(b_vals) - min(b_vals) <= 0.01 * mean
                and abs(a_vals[0] - b_vals[0]) > 0.01 * mean):
            pattern = "ABAB"
    evidence = {"spacings_m": spacings, "mean_m": round(mean, 4),
                "cv": round(cv, 4), "pattern": pattern}
    if pattern or cv <= th["pass_cv"]:
        return [result("ORD-08", "pass", evidence,
                       "Spacing is equal or a stateable pattern.")]
    if cv <= th["warn_cv"]:
        return [result("ORD-08", "warn", evidence,
                       "Spacing drifts. State the pattern in one sentence or equalize it.")]
    return [result("ORD-08", "fail", evidence,
                   "Spacing has no countable rhythm. List the spacings and redesign the sequence.")]


# --- ORG-06 grid module fit ------------------------------------------------
def off_module(dimensions, module, tol):
    off = []
    for d in dimensions:
        rem = d % module
        if min(rem, module - rem) > tol:
            off.append(d)
    return off


def check_org06(data, th):
    grid = data.get("grid") or {}
    module = grid.get("module_m") if isinstance(grid, dict) else None
    dimensions = grid.get("dimensions_m") if isinstance(grid, dict) else None
    if not dimensions:
        dimensions = []
        for space in data.get("spaces") or []:
            if isinstance(space, dict):
                for key in ("width_m", "depth_m"):
                    if num(space.get(key)):
                        dimensions.append(space[key])
    if not num(module) or module <= 0 or not dimensions:
        return [unknown("ORG-06", "grid.module_m and grid.dimensions_m (or space width_m/depth_m)")]
    off = off_module(dimensions, module, th["remainder_tolerance_m"])
    rate = len(off) / len(dimensions)
    evidence = {"module_m": module, "dimensions_checked": len(dimensions),
                "off_module_m": off, "off_module_rate": round(rate, 4)}
    status = grade(rate, th["pass_off_module_rate"], th["warn_off_module_rate"])
    msg = {"pass": "Room dimensions sit on the grid module.",
           "warn": "Some dimensions miss the module. Show the remainder treatment.",
           "fail": "The module fights the rooms. Change the module or the room sizes."}[status]
    return [result("ORG-06", status, evidence, msg)]


# --- graph helpers (ORG-11 / CIR-04 / CIR-05) ------------------------------
def build_graph(data):
    circ = data.get("circulation") or {}
    nodes, edges = {}, []
    if isinstance(circ, dict) and circ.get("nodes"):
        for node in circ["nodes"]:
            if isinstance(node, dict) and node.get("id") is not None:
                nodes[str(node["id"])] = node
        for edge in circ.get("edges") or []:
            if isinstance(edge, (list, tuple)) and len(edge) == 2:
                a, b = str(edge[0]), str(edge[1])
                nodes.setdefault(a, {"id": a})
                nodes.setdefault(b, {"id": b})
                edges.append((a, b))
        return nodes, edges, "circulation"
    for space in data.get("spaces") or []:
        if isinstance(space, dict) and space.get("id") is not None:
            nodes[str(space["id"])] = space
    for edge in data.get("adjacency") or []:
        if isinstance(edge, (list, tuple)) and len(edge) == 2:
            a, b = str(edge[0]), str(edge[1])
            nodes.setdefault(a, {"id": a})
            nodes.setdefault(b, {"id": b})
            edges.append((a, b))
    if nodes and edges:
        return nodes, edges, "adjacency"
    return {}, [], None


def graph_stats(nodes, edges):
    degree = {n: 0 for n in nodes}
    neighbors = {n: set() for n in nodes}
    for a, b in edges:
        if a == b:
            continue
        degree[a] += 1
        degree[b] += 1
        neighbors[a].add(b)
        neighbors[b].add(a)
    seen, components = set(), 0
    for start in nodes:
        if start in seen:
            continue
        components += 1
        stack = [start]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(neighbors[cur] - seen)
    terminals = {"entry", "entrance", "terminal", "exit"}
    dead_ends = [n for n, d in degree.items() if d == 1
                 and str(nodes[n].get("kind", "")).lower() not in terminals]
    return {
        "nodes": len(nodes), "edges": len(edges), "components": components,
        "cyclomatic": len(edges) - len(nodes) + components,
        "max_degree": max(degree.values()) if degree else 0,
        "hub_nodes": sorted(n for n, d in degree.items() if d >= 3),
        "dead_ends": sorted(dead_ends),
        "degree": degree,
    }


def check_org11_cir04(data, th):
    nodes, edges, source = build_graph(data)
    if not nodes or not edges:
        need = "circulation.nodes/edges or spaces plus adjacency"
        return [unknown("ORG-11", need), unknown("CIR-04", need)]
    stats = graph_stats(nodes, edges)
    dead_rate = len(stats["dead_ends"]) / max(1, stats["nodes"])
    evidence = {k: stats[k] for k in ("nodes", "edges", "components",
                                      "cyclomatic", "max_degree",
                                      "hub_nodes", "dead_ends")}
    evidence["graph_source"] = source
    evidence["dead_end_rate"] = round(dead_rate, 4)

    org = str(data.get("organization", "")).lower()
    org_evidence = dict(evidence, organization=org or None)
    if not org:
        org_result = unknown("ORG-11", "organization (centralized, linear, radial, clustered, grid)")
    else:
        problems = []
        if stats["components"] > 1:
            problems.append("graph is disconnected")
        if org in ("centralized", "radial") and stats["max_degree"] < 3:
            problems.append("no hub node for a %s organization" % org)
        if org == "linear" and stats["max_degree"] > 3:
            problems.append("branching hub inside a linear organization")
        if org == "grid" and stats["cyclomatic"] < 1:
            problems.append("grid organization with a tree route and no loops")
        if dead_rate > th["max_dead_end_rate"]:
            problems.append("dead-end rate over the default")
        org_evidence["problems"] = problems
        if not problems:
            org_result = result("ORG-11", "pass", org_evidence,
                                "Route structure matches the organization type.")
        elif "graph is disconnected" in problems or len(problems) > 1:
            org_result = result("ORG-11", "fail", org_evidence,
                                "Organization and circulation are not congruent: "
                                + "; ".join(problems) + ".")
        else:
            org_result = result("ORG-11", "warn", org_evidence,
                                "Check congruence: " + "; ".join(problems) + ".")

    claim = str(data.get("path_configuration", "")).lower()
    cir_evidence = dict(evidence, path_configuration=claim or None)
    if not claim:
        cir_result = unknown("CIR-04", "path_configuration (linear, radial, spiral, grid, network, composite)")
    else:
        problems = []
        if claim in ("grid", "network") and stats["cyclomatic"] < 1:
            problems.append("claimed %s path has no loops" % claim)
        if claim == "linear" and stats["max_degree"] > 2:
            problems.append("claimed linear path branches (max degree %d)"
                            % stats["max_degree"])
        if claim == "radial" and stats["max_degree"] < 3:
            problems.append("claimed radial path has no hub")
        if stats["components"] > 1:
            problems.append("path graph is disconnected")
        cir_evidence["problems"] = problems
        if not problems:
            cir_result = result("CIR-04", "pass", cir_evidence,
                                "Path graph matches the claimed configuration.")
        elif "path graph is disconnected" in problems:
            cir_result = result("CIR-04", "fail", cir_evidence,
                                "Path configuration fails: " + "; ".join(problems) + ".")
        else:
            cir_result = result("CIR-04", "warn", cir_evidence,
                                "Name the configuration again or fix the graph: "
                                + "; ".join(problems) + ".")
    return [org_result, cir_result]


# --- CIR-05 decision points ------------------------------------------------
def check_cir05(data, th):
    nodes, edges, _source = build_graph(data)
    if not nodes or not edges:
        return [unknown("CIR-05", "circulation.nodes/edges")]
    stats = graph_stats(nodes, edges)
    decision = stats["hub_nodes"]
    widths = {}
    for node_id, node in nodes.items():
        if num(node.get("width_m")):
            widths[node_id] = node["width_m"]
    evidence = {"decision_points": decision,
                "widths_m": {k: widths[k] for k in sorted(widths)}}
    if not decision:
        return [result("CIR-05", "pass", evidence,
                       "No branching decision points in the route graph.")]
    if not widths:
        return [unknown("CIR-05", "width_m on circulation nodes")]
    levels = sorted({round(w / 0.05) for w in widths.values()})
    evidence["width_levels"] = len(levels)
    if len(levels) >= th["min_width_levels"]:
        return [result("CIR-05", "pass", evidence,
                       "Main and secondary paths differ in width.")]
    return [result("CIR-05", "warn", evidence,
                   "All paths share one width. Rank decision points by width, height, or placement.")]


# --- PRO-02 golden section -------------------------------------------------
def check_pro02(data, th):
    prop = data.get("proportion") or {}
    rects = prop.get("golden_rectangles") if isinstance(prop, dict) else None
    if not rects:
        return [unknown("PRO-02", "proportion.golden_rectangles with length_m and width_m")]
    items = []
    for rect in rects:
        if not isinstance(rect, dict):
            continue
        length, width = rect.get("length_m"), rect.get("width_m")
        if num(length) and num(width) and min(length, width) > 0:
            ratio = max(length, width) / min(length, width)
            deviation = abs(ratio - PHI) / PHI * 100
            items.append({"id": rect.get("id", "rectangle"),
                          "ratio": round(ratio, 4),
                          "deviation_pct": round(deviation, 2)})
    if not items:
        return [unknown("PRO-02", "golden rectangles with positive length_m and width_m")]
    worst_dev = max(i["deviation_pct"] for i in items)
    status = grade(worst_dev, th["pass_deviation_pct"], th["warn_deviation_pct"])
    msg = {"pass": "Claimed rectangles sit within the default deviation from phi.",
           "warn": "Deviation is past the pass default. Keep the claim only with designer evidence.",
           "fail": "Deviation is too large for a golden-section claim. Drop the claim or resize."}[status]
    return [result("PRO-02", status, {"rectangles": items}, msg)]


# --- PRO-04 classical order ------------------------------------------------
def check_pro04(data, th):
    prop = data.get("proportion") or {}
    order = prop.get("order") if isinstance(prop, dict) else None
    if not isinstance(order, dict):
        return [unknown("PRO-04", "proportion.order with name, column_height_m, column_diameter_m")]
    name = str(order.get("name", "")).lower()
    height, diameter = order.get("column_height_m"), order.get("column_diameter_m")
    if name not in ORDER_RATIOS or not (num(height) and num(diameter) and diameter > 0):
        return [unknown("PRO-04", "a known order name and positive column height and diameter")]
    expected = ORDER_RATIOS[name]
    ratio = height / diameter
    checks = [{"part": "column", "ratio_to_d": round(ratio, 3),
               "expected": expected,
               "deviation_pct": round(abs(ratio - expected) / expected * 100, 2)}]
    for part, key, fraction in (("entablature", "entablature_m", 0.25),
                                ("pedestal", "pedestal_m", 1.0 / 3.0)):
        value = order.get(key)
        if num(value) and height > 0:
            got = value / height
            checks.append({"part": part, "ratio_to_column": round(got, 3),
                           "expected": round(fraction, 3),
                           "deviation_pct": round(abs(got - fraction) / fraction * 100, 2)})
    worst_dev = max(c["deviation_pct"] for c in checks)
    status = grade(worst_dev, th["pass_deviation_pct"], th["warn_deviation_pct"])
    msg = {"pass": "Order proportions match the named system within the default.",
           "warn": "Order proportions drift from the named system. State the variant you use.",
           "fail": "Proportions do not match the named order. Rename the order or resize the parts."}[status]
    return [result("PRO-04", status, {"order": name, "checks": checks}, msg)]


# --- PRO-05 Modulor --------------------------------------------------------
def check_pro05(data, th):
    prop = data.get("proportion") or {}
    dims = prop.get("modulor_dimensions_cm") if isinstance(prop, dict) else None
    if not dims or not all(num(d) and d > 0 for d in dims):
        return [unknown("PRO-05", "proportion.modulor_dimensions_cm")]
    items = []
    for d in dims:
        nearest = min(MODULOR_CM, key=lambda s: abs(s - d))
        items.append({"dimension_cm": d, "nearest_series_cm": nearest,
                      "deviation_pct": round(abs(d - nearest) / nearest * 100, 2)})
    worst_dev = max(i["deviation_pct"] for i in items)
    status = grade(worst_dev, th["pass_deviation_pct"], th["warn_deviation_pct"])
    msg = {"pass": "Key dimensions sit on Modulor series values.",
           "warn": "Some dimensions sit between series values. Snap them or drop the claim.",
           "fail": "Dimensions do not follow the Modulor series. The claim borrows the concept only."}[status]
    return [result("PRO-05", status, {"dimensions": items}, msg)]


# --- PRO-08 module cuts ----------------------------------------------------
def check_pro08(data, th):
    materials = data.get("materials") or {}
    panels = materials.get("panels") if isinstance(materials, dict) else None
    if not panels:
        return [unknown("PRO-08", "materials.panels with size_m and stock_m")]
    items, cut, oversize = [], 0, []
    for panel in panels:
        if not isinstance(panel, dict):
            continue
        size, stock = panel.get("size_m"), panel.get("stock_m")
        if not (num(size) and num(stock) and size > 0 and stock > 0):
            continue
        if size > stock + th["remainder_tolerance_m"]:
            oversize.append(panel.get("id", "panel"))
            needs_cut = True
        else:
            rem = stock % size
            needs_cut = min(rem, size - rem) > th["remainder_tolerance_m"]
        cut += 1 if needs_cut else 0
        items.append({"id": panel.get("id", "panel"), "size_m": size,
                      "stock_m": stock, "needs_cut": needs_cut})
    if not items:
        return [unknown("PRO-08", "panels with positive size_m and stock_m")]
    rate = cut / len(items)
    evidence = {"panels": items, "cut_rate": round(rate, 4),
                "oversize": oversize}
    if oversize:
        return [result("PRO-08", "fail", evidence,
                       "Panels exceed stock size. Resize panels or change stock.")]
    status = grade(rate, th["pass_cut_rate"], th["warn_cut_rate"])
    msg = {"pass": "Panel sizes divide stock with few cuts.",
           "warn": "Cut rate is past the pass default. Align sizes to stock.",
           "fail": "Most panels need non-module cuts. Redesign the module."}[status]
    return [result("PRO-08", status, evidence, msg)]


# --- CON-03 column intrusion ----------------------------------------------
def check_con03(data, th):
    structure = data.get("structure") or {}
    if not isinstance(structure, dict):
        return [unknown("CON-03", "structure.columns and structure.door_clear_zones")]
    columns = structure.get("columns") or []
    zones = (structure.get("door_clear_zones") or []) + \
            (structure.get("corridor_clear_zones") or [])
    columns = [c for c in columns if isinstance(c, dict)
               and num(c.get("x_m")) and num(c.get("y_m"))]
    zones = [z for z in zones if isinstance(z, dict)
             and num(z.get("x_m")) and num(z.get("y_m")) and num(z.get("radius_m"))]
    if not columns or not zones:
        return [unknown("CON-03", "structure.columns and clear zones with x_m, y_m, radius_m")]
    collisions = []
    for col in columns:
        for zone in zones:
            dist = math.hypot(col["x_m"] - zone["x_m"], col["y_m"] - zone["y_m"])
            if dist < zone["radius_m"]:
                collisions.append({"column": col.get("id", "column"),
                                   "zone": zone.get("id", "zone"),
                                   "distance_m": round(dist, 3),
                                   "zone_radius_m": zone["radius_m"]})
    evidence = {"columns_checked": len(columns), "zones_checked": len(zones),
                "collisions": collisions}
    if collisions:
        return [result("CON-03", "fail", evidence,
                       "Columns intrude into door or corridor clear zones. Move the grid or the openings.")]
    return [result("CON-03", "pass", evidence,
                   "No column intrudes into a clear zone.")]


# --- CON-06 stairs ---------------------------------------------------------
def check_con06(data, th):
    stairs = data.get("stairs")
    if not stairs:
        return [unknown("CON-06", "stairs with riser_mm, tread_mm, headroom_m, width_m")]
    items, statuses = [], []
    for stair in stairs:
        if not isinstance(stair, dict):
            continue
        problems, warnings = [], []
        riser, tread = stair.get("riser_mm"), stair.get("tread_mm")
        if num(riser) and num(tread):
            comfort = 2 * riser + tread
            if not th["riser_min_mm"] <= riser <= th["riser_max_mm"]:
                problems.append("riser %s mm outside default range" % riser)
            if not th["tread_min_mm"] <= tread <= th["tread_max_mm"]:
                problems.append("tread %s mm outside default range" % tread)
            if not th["comfort_min_mm"] <= comfort <= th["comfort_max_mm"]:
                problems.append("2R+T = %s mm outside comfort default" % comfort)
        else:
            warnings.append("riser_mm or tread_mm missing")
            comfort = None
        headroom = stair.get("headroom_m")
        if num(headroom) and headroom < th["headroom_min_m"]:
            problems.append("headroom %s m under default" % headroom)
        width = stair.get("width_m")
        if num(width):
            if width < th["width_min_m"]:
                problems.append("width %s m under default minimum" % width)
            elif width < th["width_public_m"]:
                warnings.append("width %s m under public-building default" % width)
        risers = stair.get("risers_in_flight")
        if num(risers) and risers > th["max_risers_per_flight"]:
            problems.append("%s risers in one flight, over default" % risers)
        status = "fail" if problems else ("warn" if warnings else "pass")
        statuses.append(status)
        items.append({"id": stair.get("id", "stair"), "status": status,
                      "comfort_2r_plus_t_mm": comfort,
                      "problems": problems, "warnings": warnings})
    if not items:
        return [unknown("CON-06", "stair objects with dimensions")]
    status = worst(statuses)
    msg = {"pass": "Stair dimensions sit inside the general-knowledge defaults. Verify against local code.",
           "warn": "Stair dimensions need a code check at the flagged items.",
           "fail": "Stair dimensions break the defaults. Resize and verify against local code."}[status]
    return [result("CON-06", status, {"stairs": items}, msg)]


# --- CON-07 ramps ----------------------------------------------------------
def check_con07(data, th):
    ramps = data.get("ramps")
    if not ramps:
        return [unknown("CON-07", "ramps with length_m and rise_m")]
    items, statuses = [], []
    for ramp in ramps:
        if not isinstance(ramp, dict):
            continue
        length, rise = ramp.get("length_m"), ramp.get("rise_m")
        if not (num(length) and num(rise) and length > 0):
            continue
        slope = rise / length
        problems, warnings = [], []
        if slope > th["warn_slope_ratio"]:
            problems.append("slope 1:%.1f steeper than the fail default"
                            % (1 / slope if slope else 0))
        elif slope > th["max_slope_ratio"]:
            warnings.append("slope 1:%.1f steeper than 1:12 default"
                            % (1 / slope if slope else 0))
        landings = ramp.get("landings", 0)
        if length > th["max_run_without_landing_m"] and not landings:
            warnings.append("run over default length with no landing")
        if ramp.get("handrail") is False:
            warnings.append("no handrail recorded")
        status = "fail" if problems else ("warn" if warnings else "pass")
        statuses.append(status)
        items.append({"id": ramp.get("id", "ramp"), "status": status,
                      "slope_ratio": round(slope, 4),
                      "slope_1_to": round(1 / slope, 1) if slope else None,
                      "problems": problems, "warnings": warnings})
    if not items:
        return [unknown("CON-07", "ramp objects with positive length_m and rise_m")]
    status = worst(statuses)
    msg = {"pass": "Ramp slopes sit inside the general-knowledge defaults. Verify against local code.",
           "warn": "Ramp items need a code check at the flagged points.",
           "fail": "Ramp slope breaks the defaults. Lengthen the ramp or add landings."}[status]
    return [result("CON-07", status, {"ramps": items}, msg)]


# --- GRA-01 line weights ---------------------------------------------------
def drawing_layers(data):
    drawing = data.get("drawing") or {}
    layers = drawing.get("layers") if isinstance(drawing, dict) else None
    return [l for l in layers or [] if isinstance(l, dict)]


def check_gra01(data, th):
    layers = [l for l in drawing_layers(data) if num(l.get("lineweight_mm"))]
    if not layers:
        return [unknown("GRA-01", "drawing.layers with lineweight_mm and role")]
    weights = sorted({l["lineweight_mm"] for l in layers})
    cut = [l["lineweight_mm"] for l in layers
           if str(l.get("role", "")).lower() == "cut"]
    evidence = {"weight_levels_mm": weights, "levels": len(weights),
                "cut_weight_mm": max(cut) if cut else None}
    problems = []
    if len(weights) < th["min_weight_levels"]:
        problems.append("only %d line-weight levels" % len(weights))
    if cut and max(cut) < max(weights):
        problems.append("cut lines are not the heaviest")
    if not cut:
        problems.append("no layer has role cut")
    evidence["problems"] = problems
    if not problems:
        return [result("GRA-01", "pass", evidence,
                       "Line-weight hierarchy has enough levels and cut lines lead.")]
    status = "fail" if len(weights) <= 2 or (cut and max(cut) < max(weights)) else "warn"
    return [result("GRA-01", status, evidence,
                   "Fix the line-weight hierarchy: " + "; ".join(problems) + ".")]


# --- GRA-03 line-type semantics -------------------------------------------
def check_gra03(data, th):
    layers = drawing_layers(data)
    if not layers:
        return [unknown("GRA-03", "drawing.layers with linetype and meaning")]
    mapping, missing = {}, []
    for layer in layers:
        linetype = layer.get("linetype")
        meaning = layer.get("meaning")
        if not linetype:
            continue
        if not meaning:
            missing.append(layer.get("name", "layer"))
            continue
        mapping.setdefault(str(linetype).lower(), set()).add(str(meaning).lower())
    if not mapping and not missing:
        return [unknown("GRA-03", "linetype and meaning on drawing layers")]
    conflicts = {k: sorted(v) for k, v in mapping.items() if len(v) > 1}
    evidence = {"linetype_meanings": {k: sorted(v) for k, v in mapping.items()},
                "conflicts": conflicts, "layers_without_meaning": missing}
    if conflicts:
        return [result("GRA-03", "fail", evidence,
                       "One line type carries several meanings. Fix the legend and the layers.")]
    if missing:
        return [result("GRA-03", "warn", evidence,
                       "Some layers have no recorded meaning. Complete the legend.")]
    return [result("GRA-03", "pass", evidence,
                   "Each line type has one meaning across the set.")]


# --- GRA-06 annotation completeness ---------------------------------------
def check_gra06(data, th):
    drawing = data.get("drawing") or {}
    sheets = drawing.get("sheets") if isinstance(drawing, dict) else None
    if not sheets:
        return [unknown("GRA-06", "drawing.sheets with title, scale, kind")]
    required = ["title", "scale", "grid", "levels", "dimensions"]
    items, hard_missing = [], False
    for sheet in sheets:
        if not isinstance(sheet, dict):
            continue
        missing = [f for f in required if not sheet.get(f)]
        kind = str(sheet.get("kind", "")).lower()
        if kind in ("plan", "floor_plan", "site", "site_plan") \
                and not sheet.get("north_point"):
            missing.append("north_point")
        if "title" in missing or "scale" in missing:
            hard_missing = True
        items.append({"id": sheet.get("id", "sheet"), "missing": missing})
    if not items:
        return [unknown("GRA-06", "sheet objects")]
    evidence = {"sheets": items}
    if hard_missing:
        return [result("GRA-06", "fail", evidence,
                       "Sheets miss title or scale. Complete annotation before review.")]
    if any(i["missing"] for i in items):
        return [result("GRA-06", "warn", evidence,
                       "Annotation gaps remain. Complete grids, levels, dimensions, north points.")]
    return [result("GRA-06", "pass", evidence,
                   "Every sheet carries the required annotation.")]


# --- TAX-08 terminology governance ----------------------------------------
def check_tax08(data, th):
    terms = data.get("terminology")
    if not isinstance(terms, dict) or not terms.get("used"):
        return [unknown("TAX-08", "terminology.used and terminology.registered")]
    used = [str(t).lower() for t in terms["used"]]
    registered = {str(t).lower() for t in terms.get("registered") or []}
    unregistered = sorted(set(used) - registered)
    ambiguous = sorted({str(t).lower()
                        for t in terms.get("ambiguous_used") or []})
    rate = len(unregistered) / max(1, len(set(used)))
    evidence = {"used_terms": len(set(used)), "unregistered": unregistered,
                "unregistered_rate": round(rate, 4),
                "ambiguous_used": ambiguous}
    if rate > th["fail_unregistered_rate"]:
        return [result("TAX-08", "fail", evidence,
                       "Many used terms are unregistered. Classify and register them (TAX-01 to TAX-07).")]
    if unregistered or ambiguous:
        return [result("TAX-08", "warn", evidence,
                       "Register new terms and split ambiguous senses before they spread.")]
    return [result("TAX-08", "pass", evidence,
                   "All used terms are registered with no ambiguous senses.")]


# --- INT-02 interior passage and turning clearances ------------------------
def check_int02(data, th):
    interior = data.get("interior") or {}
    if not isinstance(interior, dict):
        return [unknown("INT-02", "interior.passages with clear_width_m")]
    passages = [p for p in interior.get("passages") or []
                if isinstance(p, dict) and num(p.get("clear_width_m"))]
    circles = [c for c in interior.get("turning_circles") or []
               if isinstance(c, dict) and num(c.get("diameter_m"))]
    if not passages and not circles:
        return [unknown("INT-02", "interior.passages with clear_width_m "
                        "and kind, or interior.turning_circles")]
    required = {"main": th["main_min_width_m"],
                "secondary": th["secondary_min_width_m"],
                "accessible": th["accessible_min_width_m"]}
    items, statuses = [], []
    for passage in passages:
        kind = str(passage.get("kind", "secondary")).lower()
        need = passage.get("required_m")
        need = need if num(need) else required.get(kind,
                                                   th["secondary_min_width_m"])
        width = passage["clear_width_m"]
        if width < th["fail_below_m"]:
            status = "fail"
        elif width < need:
            status = "warn"
        else:
            status = "pass"
        statuses.append(status)
        items.append({"id": passage.get("id", "passage"), "kind": kind,
                      "clear_width_m": width, "required_m": need,
                      "status": status})
    circle_items = []
    for circle in circles:
        need = th["turning_circle_diameter_m"]
        if circle.get("clear") is False or circle["diameter_m"] < need * 0.9:
            status = "fail"
        elif circle["diameter_m"] < need:
            status = "warn"
        else:
            status = "pass"
        statuses.append(status)
        circle_items.append({"id": circle.get("id", "turning_circle"),
                             "diameter_m": circle["diameter_m"],
                             "required_m": need, "status": status})
    status = worst(statuses)
    msg = {"pass": "Interior passages and turning circles meet the "
                   "general-knowledge defaults. Verify against local code.",
           "warn": "Some clearances sit under the defaults. Widen them or "
                   "record a project value.",
           "fail": "A passage or turning circle breaks the fail default. "
                   "Replan the furniture or the partitions."}[status]
    return [result("INT-02", status,
                   {"passages": items, "turning_circles": circle_items}, msg)]


# --- INT-14 furnishing grouping and clearances -----------------------------
def check_int14(data, th):
    interior = data.get("interior") or {}
    if not isinstance(interior, dict):
        return [unknown("INT-14", "interior.furniture_clearances")]
    clearances = [c for c in interior.get("furniture_clearances") or []
                  if isinstance(c, dict) and num(c.get("clear_m"))]
    if not clearances:
        return [unknown("INT-14", "interior.furniture_clearances with "
                        "kind and clear_m")]
    items, statuses = [], []
    for item in clearances:
        kind = str(item.get("kind", "")).lower()
        need = item.get("required_m")
        if not num(need):
            need = th.get(kind + "_m")
        if not num(need):
            statuses.append("warn")
            items.append({"id": item.get("id", "clearance"), "kind": kind,
                          "clear_m": item["clear_m"], "required_m": None,
                          "status": "warn"})
            continue
        if item["clear_m"] < need * th["fail_ratio"]:
            status = "fail"
        elif item["clear_m"] < need:
            status = "warn"
        else:
            status = "pass"
        statuses.append(status)
        items.append({"id": item.get("id", "clearance"), "kind": kind,
                      "clear_m": item["clear_m"], "required_m": need,
                      "status": status})
    status = worst(statuses)
    msg = {"pass": "Furniture clearances meet the general-knowledge "
                   "defaults. Verify against local code.",
           "warn": "Some furniture clearances sit under the defaults, or a "
                   "kind is unknown. Adjust the layout or record a value.",
           "fail": "A furniture clearance is far under its default. "
                   "Regroup the furniture."}[status]
    return [result("INT-14", status, {"clearances": items}, msg)]


CHECKS = [
    check_ord03, check_ord08, check_org06, check_org11_cir04, check_cir05,
    check_pro02, check_pro04, check_pro05, check_pro08, check_con03,
    check_con06, check_con07, check_gra01, check_gra03, check_gra06,
    check_tax08, check_int02, check_int14,
]


def review(data):
    if not isinstance(data, dict):
        raise ValueError("layout description must be a JSON object")
    defaults = load_defaults()
    overrides = data.get("thresholds") or {}
    results = []
    for check in CHECKS:
        results.extend(check(data, _thresholds_for(check, defaults, overrides)))
    summary = {s: sum(1 for r in results if r["status"] == s)
               for s in ("pass", "warn", "fail", "unknown")}
    return {"results": results, "summary": summary,
            "note": "Thresholds are adjustable defaults, not claims from "
                    "the cited books. Unknown means input data is missing."}


_CHECK_RULES = {
    "check_ord03": ["ORD-03"], "check_ord08": ["ORD-08"],
    "check_org06": ["ORG-06"], "check_org11_cir04": ["ORG-11", "CIR-04"],
    "check_cir05": ["CIR-05"], "check_pro02": ["PRO-02"],
    "check_pro04": ["PRO-04"], "check_pro05": ["PRO-05"],
    "check_pro08": ["PRO-08"], "check_con03": ["CON-03"],
    "check_con06": ["CON-06"], "check_con07": ["CON-07"],
    "check_gra01": ["GRA-01"], "check_gra03": ["GRA-03"],
    "check_gra06": ["GRA-06"], "check_tax08": ["TAX-08"],
    "check_int02": ["INT-02"], "check_int14": ["INT-14"],
}


def _thresholds_for(check, defaults, overrides):
    th = {}
    for rule_id in _CHECK_RULES[check.__name__]:
        th.update(defaults.get(rule_id, {}))
        if isinstance(overrides.get(rule_id), dict):
            th.update(overrides[rule_id])
    return th


def main(argv):
    args = [a for a in argv[1:] if a != "--text"]
    text_mode = "--text" in argv
    if len(args) != 1:
        print("usage: python review.py <layout.json|-> [--text]",
              file=sys.stderr)
        return 2
    try:
        if args[0] == "-":
            data = json.load(sys.stdin)
        else:
            with open(args[0], encoding="utf-8") as handle:
                data = json.load(handle)
        report = review(data)
    except (OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    if text_mode:
        for r in report["results"]:
            print("%s %-7s %s" % (r["rule_id"], r["status"].upper(),
                                  r["message"]))
        s = report["summary"]
        print("pass %d, warn %d, fail %d, unknown %d"
              % (s["pass"], s["warn"], s["fail"], s["unknown"]))
    else:
        print(json.dumps(report, indent=2))
    return 1 if report["summary"]["fail"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
