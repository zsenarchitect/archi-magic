#!/usr/bin/env python3
"""Thin wrapper for Cloud2BIM: point cloud (.e57 / .xyz) to IFC.

Cloud2BIM (VaclavNezerka/Cloud2BIM, MIT) is a research script, not a
package. Its documented call shape is:

    python cloud2entities.py config.yaml

run inside the Cloud2BIM checkout, with the heavy pinned dependencies
from its requirements.txt installed in that Python. This wrapper does
not bundle or copy Cloud2BIM. It probes the checkout, checks the
point cloud files, validates a plan, writes the config YAML, runs
only with --approved, and verifies the output IFC header. The IFC
then goes to am-ifc-check for acceptance.

Not verified on a real scan yet. The call shape above is the one the
Cloud2BIM README documents; config keys are the ones its config.yaml
ships. A mismatch is a loud stop, never a guess.

Exit codes: 0 done, 2 bad plan or bad arguments, 3 refused before
start, 4 Cloud2BIM not found, 5 probe, run or verification failed.
"""

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path

INPUT_EXTS = (".e57", ".xyz")
ENTRY = "cloud2entities.py"
CONFIG_KEYS = (
    "e57_input", "e57_files", "xyz_files", "dilute", "dilution_factor",
    "exterior_scan", "pc_resolution", "grid_coefficient",
    "bfs_thickness", "tfs_thickness", "min_wall_length",
    "min_wall_thickness", "max_wall_thickness",
    "exterior_walls_thickness", "output_ifc", "ifc_project_name",
    "material_for_objects",
)
# Plan tuning bounds. Defaults are the values Cloud2BIM ships in
# config.yaml; bounds keep a typo from becoming a silent bad run.
TUNING = {
    "pc_resolution": (0.002, 0.0005, 0.05),
    "grid_coefficient": (5, 1, 20),
    "bfs_thickness": (0.3, 0.05, 1.0),
    "tfs_thickness": (0.4, 0.05, 1.0),
    "min_wall_length": (0.10, 0.01, 2.0),
    "min_wall_thickness": (0.05, 0.01, 0.5),
    "max_wall_thickness": (0.75, 0.1, 2.0),
    "exterior_walls_thickness": (0.3, 0.05, 1.0),
    "dilution_factor": (10, 1, 100),
}
INSTALL_STEPS = """Cloud2BIM not found. Install it first:
  git clone https://github.com/VaclavNezerka/Cloud2BIM.git
  cd Cloud2BIM
  python -m venv .venv
  .venv/Scripts/pip install -r requirements.txt   (Windows)
  .venv/bin/pip install -r requirements.txt       (macOS / Linux)
Then name the checkout with --cloud2bim <path>, or set the
CLOUD2BIM_HOME environment variable. The dependency list is heavy
and pinned (Open3D, pye57, IfcOpenShell, pywin32 on Windows).
Use the Python from that environment with --python when you run."""


def fail(code, message):
    print(message, file=sys.stderr)
    return code


def locate(explicit):
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get("CLOUD2BIM_HOME")
    if env:
        candidates.append(Path(env))
    candidates.append(Path.cwd() / "Cloud2BIM")
    candidates.append(Path.home() / "Cloud2BIM")
    for cand in candidates:
        if (cand / ENTRY).is_file():
            return cand
    return None


def probe(explicit):
    root = locate(explicit)
    if root is None:
        return None, fail(4, INSTALL_STEPS)
    problems = []
    for name in (ENTRY, "generate_ifc.py", "config.yaml",
                 "requirements.txt"):
        if not (root / name).is_file():
            problems.append("missing %s" % name)
    config_text = ""
    if (root / "config.yaml").is_file():
        config_text = (root / "config.yaml").read_text(
            encoding="utf-8", errors="replace")
    missing_keys = [k for k in CONFIG_KEYS
                    if ("%s:" % k) not in config_text]
    if missing_keys:
        problems.append("config.yaml lacks keys: %s"
                        % ", ".join(missing_keys))
    report = {
        "cloud2bim": str(root),
        "entry": ENTRY,
        "call_shape": "python %s <config.yaml>" % ENTRY,
        "config_keys_ok": not missing_keys,
        "problems": problems,
    }
    print(json.dumps(report, indent=2))
    if problems:
        return None, fail(5, "Cloud2BIM checkout does not match the "
                             "expected shape. Stop and report it.")
    return root, 0


def inspect_xyz(path):
    count = 0
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    bad = 0
    with open(path, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            parts = line.replace(",", " ").split()
            if len(parts) < 3:
                if parts:
                    bad += 1
                continue
            try:
                xyz = [float(parts[0]), float(parts[1]),
                       float(parts[2])]
            except ValueError:
                bad += 1
                continue
            count += 1
            for i in range(3):
                lo[i] = min(lo[i], xyz[i])
                hi[i] = max(hi[i], xyz[i])
    if count == 0:
        return {"file": str(path), "format": "xyz", "points": 0,
                "problems": ["no numeric xyz rows found"]}
    size = [round(hi[i] - lo[i], 3) for i in range(3)]
    footprint = max(size[0] * size[1], 1e-9)
    warnings = []
    if max(size) > 1000:
        warnings.append("bounding box over 1000 units: the file "
                        "is probably in millimetres, not metres")
    if max(size) < 0.5:
        warnings.append("bounding box under 0.5 units: the file "
                        "is probably not in metres")
    if count < 10000:
        warnings.append("under 10000 points: wall segmentation "
                        "will probably fail")
    return {
        "file": str(path), "format": "xyz", "points": count,
        "bad_rows": bad, "bbox_min": [round(v, 3) for v in lo],
        "bbox_size_m": size,
        "points_per_m2_footprint": round(count / footprint, 1),
        "warnings": warnings,
    }


def inspect_e57(path):
    size = path.stat().st_size
    with open(path, "rb") as handle:
        head = handle.read(8)
    problems = []
    if not head.startswith(b"ASTM-E57"):
        problems.append("file does not start with the ASTM-E57 "
                        "header; it is probably not an E57 file")
    return {
        "file": str(path), "format": "e57", "bytes": size,
        "header_ok": not problems, "problems": problems,
        "note": "point count and density need pye57 in the "
                "Cloud2BIM environment; this check reads the "
                "header only",
    }


def inspect(paths):
    reports = []
    problems = []
    for raw in paths:
        path = Path(raw)
        if path.suffix.lower() not in INPUT_EXTS:
            problems.append("%s: only .e57 and .xyz inputs are "
                            "supported" % raw)
            continue
        if not path.is_file():
            problems.append("%s: file not found" % raw)
            continue
        if path.suffix.lower() == ".xyz":
            reports.append(inspect_xyz(path))
        else:
            reports.append(inspect_e57(path))
    kinds = {r["format"] for r in reports}
    if len(kinds) > 1:
        problems.append("mixed .e57 and .xyz inputs: one run "
                        "takes one kind")
    print(json.dumps({"inputs": reports, "problems": problems},
                     indent=2))
    if problems or any(r.get("problems") for r in reports):
        return 3
    return 0


def validate_plan(plan):
    problems = []
    if not isinstance(plan, dict):
        return ["plan must be one JSON object"]
    if not plan.get("name"):
        problems.append("plan needs a name")
    inputs = plan.get("inputs") or []
    if not inputs:
        problems.append("plan needs at least one input file")
    kinds = set()
    for raw in inputs:
        path = Path(raw)
        if path.suffix.lower() not in INPUT_EXTS:
            problems.append("%s: only .e57 and .xyz inputs" % raw)
        else:
            kinds.add(path.suffix.lower())
        if not path.is_file():
            problems.append("%s: input file not found" % raw)
    if len(kinds) > 1:
        problems.append("mixed .e57 and .xyz inputs in one plan")
    if plan.get("units") != "m":
        problems.append('plan must declare "units": "m"; convert '
                        "the point cloud to metres first")
    output = plan.get("output_ifc") or ""
    if not output.lower().endswith(".ifc"):
        problems.append("output_ifc must end with .ifc")
    elif Path(output).exists():
        problems.append("output_ifc already exists; the script "
                        "refuses to overwrite: %s" % output)
    for key, value in (plan.get("tuning") or {}).items():
        if key not in TUNING:
            problems.append("unknown tuning key: %s" % key)
            continue
        _default, low, high = TUNING[key]
        if not isinstance(value, (int, float)) or \
                not (low <= value <= high):
            problems.append("%s must be between %s and %s"
                            % (key, low, high))
    return problems


def config_yaml(plan):
    inputs = [str(Path(p).resolve()) for p in plan["inputs"]]
    is_e57 = inputs[0].lower().endswith(".e57")
    tuning = dict((k, v[0]) for k, v in TUNING.items())
    tuning.update(plan.get("tuning") or {})
    lines = [
        "# Generated by am-scan-to-bim. Do not edit by hand;",
        "# change the plan and generate again.",
        "e57_input: %s" % ("true" if is_e57 else "false"),
        "e57_files:",
    ]
    lines += ["  - %s" % p for p in inputs] if is_e57 else ["  []"]
    lines.append("xyz_files:")
    lines += ["  - %s" % p for p in inputs] if not is_e57 else ["  []"]
    lines += [
        "dilute: %s" % ("true" if plan.get("dilute") else "false"),
        "dilution_factor: %s" % tuning["dilution_factor"],
        "exterior_scan: %s" % (
            "true" if plan.get("exterior_scan") else "false"),
        "pc_resolution: %s" % tuning["pc_resolution"],
        "grid_coefficient: %s" % tuning["grid_coefficient"],
        "bfs_thickness: %s" % tuning["bfs_thickness"],
        "tfs_thickness: %s" % tuning["tfs_thickness"],
        "min_wall_length: %s" % tuning["min_wall_length"],
        "min_wall_thickness: %s" % tuning["min_wall_thickness"],
        "max_wall_thickness: %s" % tuning["max_wall_thickness"],
        "exterior_walls_thickness: %s"
        % tuning["exterior_walls_thickness"],
        "output_ifc: %s" % Path(plan["output_ifc"]).resolve(),
        "ifc_project_name: %s" % plan.get("project_name",
                                          "Scan to BIM"),
        "ifc_project_long_name: %s" % plan.get(
            "project_long_name", "Converted from a point cloud"),
        "ifc_project_version: version 1.0",
        "ifc_author_name: %s" % plan.get("author_name", "Unknown"),
        "ifc_author_surname: %s" % plan.get("author_surname",
                                            "Unknown"),
        "ifc_author_organization: %s" % plan.get("organization",
                                                 "Unknown"),
        "ifc_building_name: %s" % plan.get("building_name",
                                           "Building"),
        "ifc_building_type: %s" % plan.get("building_type",
                                           "Building"),
        "ifc_building_phase: %s" % plan.get("building_phase",
                                            "Existing"),
        "ifc_site_latitude: %s" % plan.get("site_latitude",
                                           [0, 0, 0]),
        "ifc_site_longitude: %s" % plan.get("site_longitude",
                                            [0, 0, 0]),
        "ifc_site_elevation: %s" % plan.get("site_elevation", 0.0),
        "material_for_objects: %s" % plan.get("material",
                                              "Concrete"),
        "",
    ]
    return "\n".join(lines)


def load_plan(raw):
    try:
        return json.loads(Path(raw).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print("cannot read plan: %s" % exc, file=sys.stderr)
        return None


def cmd_plan(args):
    plan = load_plan(args.plan)
    if plan is None:
        return 2
    problems = validate_plan(plan)
    if problems:
        for problem in problems:
            print("problem: %s" % problem, file=sys.stderr)
        return 2
    text = config_yaml(plan)
    print(text)
    if args.write_config:
        target = Path(args.write_config)
        if target.exists():
            return fail(3, "config file already exists; refusing "
                           "to overwrite: %s" % target)
        target.write_text(text, encoding="utf-8")
        print("config written: %s" % target, file=sys.stderr)
    return 0


def cmd_run(args):
    if not args.approved:
        return fail(3, "run needs --approved for this exact plan")
    plan = load_plan(args.plan)
    if plan is None:
        return 2
    problems = validate_plan(plan)
    if problems:
        for problem in problems:
            print("problem: %s" % problem, file=sys.stderr)
        return 2
    root, code = probe(args.cloud2bim)
    if root is None:
        return code
    config_path = Path(args.config) if args.config else \
        Path(plan["output_ifc"]).with_suffix(".cloud2bim.yaml")
    if config_path.exists():
        return fail(3, "config file already exists; refusing to "
                       "overwrite: %s" % config_path)
    config_path.parent.mkdir(parents=True, exist_ok=True)
    Path(plan["output_ifc"]).parent.mkdir(parents=True,
                                          exist_ok=True)
    config_path.write_text(config_yaml(plan), encoding="utf-8")
    python = args.python or sys.executable
    command = [python, str(root / ENTRY), str(config_path.resolve())]
    print("running: %s (cwd %s)" % (" ".join(command), root),
          file=sys.stderr)
    try:
        proc = subprocess.run(command, cwd=str(root),
                              capture_output=True, text=True,
                              timeout=args.timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return fail(5, "Cloud2BIM run failed to start or timed "
                       "out: %s" % exc)
    tail = (proc.stdout + proc.stderr).strip().splitlines()[-20:]
    output = Path(plan["output_ifc"])
    report = {
        "plan": plan["name"],
        "config": str(config_path),
        "returncode": proc.returncode,
        "output_ifc": str(output),
        "log_tail": tail,
    }
    if proc.returncode != 0:
        print(json.dumps(report, indent=2))
        return fail(5, "Cloud2BIM exited with code %s. The call "
                       "shape is an assumption from its README; "
                       "report the log tail, do not guess a fix."
                    % proc.returncode)
    if not output.is_file() or output.stat().st_size == 0:
        print(json.dumps(report, indent=2))
        return fail(5, "run finished but the output IFC is "
                       "missing or empty")
    with open(output, "rb") as handle:
        head = handle.read(64)
    if b"ISO-10303-21" not in head:
        print(json.dumps(report, indent=2))
        return fail(5, "output file has no IFC STEP header "
                       "(ISO-10303-21)")
    report["output_bytes"] = output.stat().st_size
    report["next"] = ("run am-ifc-check on the output IFC before "
                      "you trust it")
    print(json.dumps(report, indent=2))
    if args.report:
        Path(args.report).write_text(
            json.dumps(report, indent=2), encoding="utf-8")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Cloud2BIM thin wrapper: point cloud to IFC. "
                    "Exit codes: 0 done, 2 bad plan or bad "
                    "arguments, 3 refused before start, "
                    "4 Cloud2BIM not found, 5 probe, run or "
                    "verification failed.")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("probe")
    p.add_argument("--cloud2bim")
    p = sub.add_parser("inspect")
    p.add_argument("--input", action="append", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--plan", required=True)
    p.add_argument("--write-config")
    p = sub.add_parser("run")
    p.add_argument("--plan", required=True)
    p.add_argument("--approved", action="store_true")
    p.add_argument("--cloud2bim")
    p.add_argument("--python")
    p.add_argument("--config")
    p.add_argument("--report")
    p.add_argument("--timeout", type=int, default=3600)
    args = parser.parse_args(argv)
    if args.command == "probe":
        _root, code = probe(args.cloud2bim)
        return code
    if args.command == "inspect":
        return inspect(args.input)
    if args.command == "plan":
        return cmd_plan(args)
    return cmd_run(args)


if __name__ == "__main__":
    sys.exit(main())
