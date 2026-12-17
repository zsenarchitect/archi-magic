"""Ground-against-floor site check (issue #614).

Two pure-Python steps that run before any outside door, window, or
service room is planned on an outside wall:

  fit   Prove the survey frame against the model frame. Input JSON:
        {"control": [{"name": "A", "survey": [x, y, z],
                      "model": [x, y, z]}, ...],
         "limit_m": 0.05}
        Fits a 2D rotation and shift (no scale) plus a height
        offset, by least squares. Reports the rotation, the shift,
        the rms error, and the worst control point. Exit 1 when the
        worst error is above limit_m: stop, do not read heights.

  wall  Read the ground along the full length of each outside wall.
        Input JSON:
        {"spacing_m": 1.5, "door_limit_m": 0.15,
         "walls": [{"name": "north", "length_m": 30.0,
                    "floor_elevation_m": 100.0,
                    "ground_kind": "natural",
                    "samples": [{"at_m": 0.0, "height_m": 101.8},
                                {"at_m": 30.0, "height_m": 102.9}]}]}
        Samples are ground heights in the model frame, already
        transformed with the fit step. The table gives ground above
        floor at the start, at the end, highest, and lowest, by
        linear interpolation between samples. A wall whose ground
        is above the floor by more than door_limit_m anywhere gets
        no outside door. One sample, or a gap wider than twice the
        spacing, is reported as not enough evidence: a range from
        one point is not a wall reading.

Units are meters. The floor elevation must come from
Level.ProjectElevation, not Level.Elevation (issue #428).
Exit codes: 0 done, 1 check failed (stop), 2 bad input.
The script only reads the input file.
"""

import json
import math
import sys


def fit_frame(control):
    """Least-squares rotation + shift (no scale) survey -> model."""
    if len(control) < 3:
        raise ValueError("need at least 3 control points")
    n = len(control)
    sx = sum(p["survey"][0] for p in control) / n
    sy = sum(p["survey"][1] for p in control) / n
    mx = sum(p["model"][0] for p in control) / n
    my = sum(p["model"][1] for p in control) / n
    num = den = 0.0
    for p in control:
        ax, ay = p["survey"][0] - sx, p["survey"][1] - sy
        bx, by = p["model"][0] - mx, p["model"][1] - my
        num += ax * by - ay * bx
        den += ax * bx + ay * by
    if den == 0 and num == 0:
        raise ValueError("control points do not define a rotation")
    theta = math.atan2(num, den)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    shift_x = mx - (cos_t * sx - sin_t * sy)
    shift_y = my - (sin_t * sx + cos_t * sy)
    z_offset = sum(p["model"][2] - p["survey"][2] for p in control) / n
    rows = []
    for p in control:
        x, y, z = p["survey"]
        px = cos_t * x - sin_t * y + shift_x
        py = sin_t * x + cos_t * y + shift_y
        err = math.hypot(px - p["model"][0], py - p["model"][1])
        z_err = (z + z_offset) - p["model"][2]
        rows.append({"name": p.get("name", "?"), "error_m": err,
                     "height_error_m": z_err})
    rms = math.sqrt(sum(r["error_m"] ** 2 for r in rows) / n)
    return {"rotation_deg": math.degrees(theta),
            "shift_m": [shift_x, shift_y],
            "height_offset_m": z_offset,
            "rms_m": rms,
            "worst_m": max(r["error_m"] for r in rows),
            "points": rows}


def ground_at(samples, at_m):
    """Linear interpolation of ground height at a wall position."""
    pts = sorted(samples, key=lambda s: s["at_m"])
    if at_m <= pts[0]["at_m"]:
        return pts[0]["height_m"]
    if at_m >= pts[-1]["at_m"]:
        return pts[-1]["height_m"]
    for a, b in zip(pts, pts[1:]):
        if a["at_m"] <= at_m <= b["at_m"]:
            span = b["at_m"] - a["at_m"]
            if span == 0:
                return b["height_m"]
            t = (at_m - a["at_m"]) / span
            return a["height_m"] + t * (b["height_m"] - a["height_m"])
    return pts[-1]["height_m"]


def wall_table(wall, spacing_m, door_limit_m):
    samples = sorted(wall["samples"], key=lambda s: s["at_m"])
    length = float(wall["length_m"])
    floor = float(wall["floor_elevation_m"])
    problems = []
    if len(samples) < 2:
        problems.append("one sample is not a wall reading; "
                        "read points along the full length")
    gaps = [b["at_m"] - a["at_m"] for a, b in zip(samples, samples[1:])]
    if gaps and max(gaps) > 2 * spacing_m:
        problems.append("sample gap %.2f m is wider than twice the "
                        "spacing %.2f m" % (max(gaps), spacing_m))
    if samples and (samples[0]["at_m"] > spacing_m
                    or length - samples[-1]["at_m"] > spacing_m):
        problems.append("samples do not cover both wall ends")
    steps = max(1, int(round(length / spacing_m)))
    readings = []
    for i in range(steps + 1):
        at = length * i / steps
        readings.append(ground_at(samples, at) - floor)
    row = {"wall": wall.get("name", "?"),
           "ground_kind": wall.get("ground_kind", "unknown"),
           "above_floor_start_m": readings[0],
           "above_floor_end_m": readings[-1],
           "above_floor_highest_m": max(readings),
           "above_floor_lowest_m": min(readings),
           "problems": problems}
    if problems:
        row["outside_door"] = "unknown: not enough evidence"
    elif max(readings) > door_limit_m:
        row["outside_door"] = ("no: ground is above the floor by up "
                               "to %.2f m" % max(readings))
    else:
        row["outside_door"] = "possible: ground stays at or below " \
                              "the door limit along the wall"
    return row


def main(argv):
    if len(argv) != 3 or argv[1] not in ("fit", "wall"):
        print("usage: ground_against_floor.py fit|wall input.json",
              file=sys.stderr)
        return 2
    try:
        with open(argv[2], encoding="utf-8") as handle:
            data = json.load(handle)
        if argv[1] == "fit":
            result = fit_frame(data["control"])
            limit = float(data.get("limit_m", 0.05))
            result["limit_m"] = limit
            result["verdict"] = ("stop: worst control error %.3f m is "
                                 "above the limit %.3f m; the survey "
                                 "frame is not proven"
                                 % (result["worst_m"], limit)
                                 if result["worst_m"] > limit else
                                 "frame proven within the limit")
            print(json.dumps(result, indent=2))
            return 1 if result["worst_m"] > limit else 0
        spacing = float(data.get("spacing_m", 1.5))
        door_limit = float(data.get("door_limit_m", 0.15))
        rows = [wall_table(w, spacing, door_limit)
                for w in data["walls"]]
        print(json.dumps({"walls": rows}, indent=2))
        return 1 if any(r["problems"] for r in rows) else 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        print("bad input: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
