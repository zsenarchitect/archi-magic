#!/usr/bin/env python3
"""Thin wrapper for the official D5 Lite workflow CLI (D5LiteWorkflowCli.exe).

D5 Lite is the D5 plug-in inside SketchUp, Rhino and Revit. Since
SketchUp 1.7.0 / Rhino 1.2.0 / Revit 1.2.0 (2026-09-17) it ships a
Windows connector, D5LiteWorkflowCli.exe, so an outside agent can talk
to a running D5 Lite session on the same computer and user account.
The connector is Beta: its operation set changes with the version, the
host program and the session. The vendor guide therefore says to read
the connector help first and to work in this order: read-only check,
plan, approval, run, read back. This script is that order as code.

Discovery first, never guesswork:

1. ``locate`` finds the connector program and prints its path.
2. ``probe`` reads the connector help and lists the operations it
   offers, grouped by capability (scene read, material, light, camera,
   environment, effect, render, import). A missing core group, or help
   text with no operations in it, is a loud stop. An operation that
   fits no known group is listed as unknown and a plan may not use it.
3. ``check`` is the read-only live check: probe, then one read
   operation against the running session.
4. ``plan`` checks a plan file against the discovered operations. It
   runs nothing. Show its output to the user and get approval.
5. ``run`` runs an approved plan step by step, reads the scene back,
   compares the expected values, and checks the render files.
6. ``verify-files`` checks the render files of a plan on their own.

The exact operation names and argument shapes come from the connector
help on the user's computer, not from this file. The default call
shape is ``<exe> <operation> --json <args as JSON>``. When the help
shows a different shape, pass ``--invoke-template`` with ``{op}`` and
``{json}`` placeholders, for example ``"run {op} {json}"``. When the
help shape fits no template, stop and report it. Do not improvise.

Not verified on a live D5 Lite yet. The pure-Python layer is tested
with a fake connector. The first live run may need small fixes.

Usage:
    python d5_lite.py locate [--cli <path>]
    python d5_lite.py probe [--cli <path>]
    python d5_lite.py check --read-operation <name> [--args-json <json>]
    python d5_lite.py plan --plan plan.json [--cli <path>]
    python d5_lite.py run --plan plan.json --approved [--report report.json]
    python d5_lite.py verify-files --plan plan.json

Exit codes: 0 done, 2 bad plan or bad arguments, 3 refused before
start, 4 D5 Lite CLI not found, 5 probe, run or verification failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

EXE_NAME = "D5LiteWorkflowCli.exe"
ENV_CLI = "D5_LITE_CLI"
HOSTS = ("sketchup", "rhino", "revit")
# First D5 Lite versions with the CLI for AI agents (2026-09-17).
MIN_LITE_VERSION = {"sketchup": "1.7.0", "rhino": "1.2.0", "revit": "1.2.0"}
READ_VERBS = ("read", "get", "list", "show", "info", "query",
              "describe", "inspect", "status")
# Capability groups, matched on the operation name. Import is
# SketchUp-only in D5 Lite, so it is not a core group.
CORE_GROUPS = ("scene read", "material", "light", "camera",
               "environment", "effect", "render")
GROUPS = CORE_GROUPS + ("import",)
PLAN_KEYS = {"name", "host", "steps", "expected_files", "overwrite_outputs"}
STEP_KEYS = {"operation", "args", "phase", "expect", "allow_text"}
FILE_KEYS = {"path", "min_bytes", "channel"}
MAX_STEPS = 200
FORBIDDEN_EXTS = (".drs", ".d5a", ".d5m")
DEFAULT_TEMPLATE = "{op} --json {json}"
INSTALL_GUIDE = (
    "D5 Lite CLI not found. Install D5 Lite for your host program "
    "(SketchUp, Rhino or Revit) from https://docs.d5render.com/lite/ "
    "and update it: the CLI for AI agents needs SketchUp 1.7.0, "
    "Rhino 1.2.0 or Revit 1.2.0 or newer. Then start the host program, "
    "start D5 Lite in it, and run this check again. When the connector "
    "sits in a folder this script does not search, name it with "
    "--cli <path> or set the D5_LITE_CLI environment variable."
)
HOST_REMINDERS = {
    "rhino": ("Rhino: update the scene in Rhino and save the .3dm file. "
              "The D5 Lite adjustments are kept only after that save."),
    "sketchup": "SketchUp: save the .skp file to keep the adjustments.",
    "revit": ("Revit: save the model in Revit yourself to keep the "
              "adjustments. This skill never saves the host file."),
}


class D5Error(Exception):
    """An error with the exit code the command line must return."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def fail(message, code):
    raise D5Error(message, code)


# ---------------------------------------------------------------- locate

def _search_roots(extra_roots):
    roots = list(extra_roots or [])
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        value = os.environ.get(var)
        if value:
            roots.append(value)
            if var == "LOCALAPPDATA":
                roots.append(os.path.join(value, "Programs"))
    return roots


def _find_in_root(root):
    """Find the connector under one root. Only D5-named folders are walked."""
    direct = os.path.join(root, EXE_NAME)
    if os.path.isfile(direct):
        return direct
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return None
    for name in names:
        folder = os.path.join(root, name)
        if "d5" not in name.lower() or not os.path.isdir(folder):
            continue
        for dirpath, dirnames, filenames in os.walk(folder):
            dirnames.sort()
            if EXE_NAME in filenames:
                return os.path.join(dirpath, EXE_NAME)
    return None


def locate_cli(cli_arg=None, extra_roots=None):
    """Return the connector path, or stop loud with install steps."""
    for source, candidate in (("--cli", cli_arg),
                              (ENV_CLI, os.environ.get(ENV_CLI))):
        if candidate:
            if os.path.isfile(candidate):
                return candidate
            fail("%s names a file that does not exist: %s\n%s"
                 % (source, candidate, INSTALL_GUIDE), 4)
    on_path = shutil.which(EXE_NAME) or shutil.which("D5LiteWorkflowCli")
    if on_path:
        return on_path
    for root in _search_roots(extra_roots):
        found = _find_in_root(root)
        if found:
            return found
    fail(INSTALL_GUIDE, 4)


# ---------------------------------------------------------------- calling

def cli_argv(cli, args):
    """The full argument list. A .py connector runs with this Python.

    The .py form exists for the tests, which use a fake connector.
    A real install is the .exe and runs as itself.
    """
    if cli.lower().endswith(".py"):
        return [sys.executable, cli] + list(args)
    return [cli] + list(args)


def run_cli(cli, args, timeout):
    """Run the connector once. Return (exit code, stdout, stderr)."""
    try:
        done = subprocess.run(cli_argv(cli, args), capture_output=True,
                              text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        fail("The D5 Lite CLI did not answer in %s seconds: %s. "
             "Check that the host program and D5 Lite still run, "
             "then read the scene again before you retry."
             % (timeout, " ".join(args)), 5)
    except OSError as exc:
        fail("Cannot start the D5 Lite CLI (%s): %s" % (cli, exc), 5)
    return done.returncode, done.stdout, done.stderr


def build_call(template, operation, args):
    """Turn an invoke template into an argument list for one operation."""
    if "{op}" not in template:
        fail("The invoke template must hold {op}: %r" % template, 2)
    if args and "{json}" not in template:
        fail("The invoke template has no {json} placeholder, but the "
             "step has arguments: %r" % template, 2)
    argv = []
    for token in shlex.split(template):
        if token == "{json}":
            argv.append(json.dumps(args, sort_keys=True))
        else:
            argv.append(token.replace("{op}", operation)
                        .replace("{json}", json.dumps(args, sort_keys=True)))
    return argv


# ---------------------------------------------------------------- probe

_RESERVED = {"usage", "options", "option", "commands", "command",
             "operations", "operation", "help", "version", "examples",
             "example", "arguments", "argument", "flags", "flag"}
_HELP_LINE = re.compile(
    r"^(\s*)([A-Za-z][A-Za-z0-9]*(?:[._-][A-Za-z0-9]+)+"
    r"|[a-z][a-z0-9_-]{2,})(\s{2,}|\s+[-:]\s+)\S")


def _operations_from_json(data):
    if isinstance(data, dict):
        for key in ("operations", "commands"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            return None
    if not isinstance(data, list):
        return None
    names = []
    for item in data:
        if isinstance(item, str):
            names.append(item)
        elif isinstance(item, dict):
            for key in ("name", "operation", "command", "id"):
                if isinstance(item.get(key), str):
                    names.append(item[key])
                    break
    return names or None


def parse_help(text):
    """Read operation names out of connector help text.

    Two shapes are understood: a JSON object or list that names the
    operations, and a plain command list (one indented operation name
    per line, then its description). Anything else returns an empty
    list and the probe stops loud. The shape is a guess until the
    first live run; a wrong guess must fail, never improvise.
    """
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            names = _operations_from_json(json.loads(stripped))
        except ValueError:
            names = None
        if names:
            return list(dict.fromkeys(names))
    names = []
    for line in text.splitlines():
        match = _HELP_LINE.match(line)
        if not match:
            continue
        indent, name = match.group(1), match.group(2)
        if name.lower() in _RESERVED:
            continue
        # A bare word counts only in an indented command list. A name
        # with a separator (scene.read, material-set) counts anywhere.
        if not indent and not re.search(r"[._-]", name):
            continue
        if name not in names:
            names.append(name)
    return names


def _tokens(operation):
    return [t for t in re.split(r"[^a-z0-9]+", operation.lower()) if t]


def operation_groups(operation):
    """The capability groups one operation name fits. May be empty."""
    tokens = _tokens(operation)
    joined = " ".join(tokens)
    groups = []
    if "scene" in tokens and any(v in tokens for v in READ_VERBS):
        groups.append("scene read")
    if "material" in joined:
        groups.append("material")
    if "light" in joined:
        groups.append("light")
    if "camera" in joined:
        groups.append("camera")
    if ({"environment", "env", "sky", "sun", "weather"} & set(tokens)):
        groups.append("environment")
    if ({"effect", "effects", "post", "filter"} & set(tokens)):
        groups.append("effect")
    if "render" in joined:
        groups.append("render")
    if "import" in tokens:
        groups.append("import")
    return groups


def classify(operation):
    """The phase of one operation: read, write or render."""
    tokens = _tokens(operation)
    if "render" in " ".join(tokens):
        return "render"
    if any(v in tokens for v in READ_VERBS):
        return "read"
    return "write"


def probe(cli, timeout=60):
    """Read the connector help and version. Stop loud on any mismatch."""
    operations = []
    help_errors = []
    for args in (["--help"], ["help"], ["-h"]):
        code, out, err = run_cli(cli, args, timeout)
        if code == 0:
            operations = parse_help(out)
            if operations:
                break
            help_errors.append("%s: help text holds no operation list"
                               % " ".join(args))
        else:
            help_errors.append("%s: exit %s %s"
                               % (" ".join(args), code, err.strip()[:200]))
    if not operations:
        fail("The D5 Lite CLI help names no operations (%s). The "
             "connector version or shape is not the expected one. "
             "Stop here and report the help text; do not guess "
             "operation names." % "; ".join(help_errors), 5)
    version = None
    version_raw = None
    for args in (["--version"], ["version"], ["-v"]):
        code, out, err = run_cli(cli, args, timeout)
        if code == 0 and (out.strip() or err.strip()):
            version_raw = (out.strip() or err.strip()).splitlines()[0]
            found = re.search(r"\d+\.\d+(?:\.\d+)?", version_raw)
            version = found.group(0) if found else None
            break
    groups = {group: [] for group in GROUPS}
    unknown = []
    for operation in operations:
        fits = operation_groups(operation)
        if not fits:
            unknown.append(operation)
        for group in fits:
            groups[group].append(operation)
    missing = [g for g in CORE_GROUPS if not groups[g]]
    return {
        "cli": cli,
        "version": version,
        "version_raw": version_raw,
        "operations": operations,
        "groups": groups,
        "missing_core_groups": missing,
        "unknown_operations": unknown,
    }


def probe_or_stop(cli, timeout=60):
    """Probe, and stop loud when the operation set does not match."""
    result = probe(cli, timeout)
    if result["missing_core_groups"]:
        fail("The D5 Lite operation set does not match the expected "
             "one. No operation fits: %s. Operations found: %s. "
             "This is Beta drift or the wrong connector version. "
             "Stop and report it; do not work around it."
             % (", ".join(result["missing_core_groups"]),
                ", ".join(result["operations"])), 5)
    return result


# ---------------------------------------------------------------- plan

def _forbidden_text(value):
    """The first forbidden file name in a value, or None."""
    if isinstance(value, str):
        lowered = value.lower()
        for ext in FORBIDDEN_EXTS:
            if lowered.endswith(ext):
                return value
    elif isinstance(value, dict):
        for item in value.values():
            found = _forbidden_text(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _forbidden_text(item)
            if found:
                return found
    return None


def validate_plan(plan, operations):
    """Check a plan against the discovered operations.

    Returns a normalized copy with the phase of each step filled in.
    Every problem is one line; all lines are reported at once.
    """
    problems = []
    if not isinstance(plan, dict):
        fail("The plan must be a JSON object.", 2)
    for key in sorted(set(plan) - PLAN_KEYS):
        problems.append("unknown plan key: %s" % key)
    host = plan.get("host")
    if host not in HOSTS:
        problems.append("host must be one of %s, not %r"
                        % (", ".join(HOSTS), host))
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        problems.append("steps must be a non-empty list")
        steps = []
    if len(steps) > MAX_STEPS:
        problems.append("steps holds %s steps; the max is %s"
                        % (len(steps), MAX_STEPS))
    known = set(operations)
    normalized = []
    for index, step in enumerate(steps):
        where = "step %s" % (index + 1)
        if not isinstance(step, dict):
            problems.append("%s must be an object" % where)
            continue
        for key in sorted(set(step) - STEP_KEYS):
            problems.append("%s: unknown key %s" % (where, key))
        operation = step.get("operation")
        if not isinstance(operation, str) or not operation:
            problems.append("%s: operation must be a name" % where)
            continue
        if operation not in known:
            problems.append(
                "%s: unknown operation %r. The connector offers: %s. "
                "An unknown operation is never run."
                % (where, operation, ", ".join(operations)))
            continue
        if not operation_groups(operation):
            problems.append(
                "%s: operation %r fits no known capability group. "
                "It may be new Beta surface. Stop and report it; "
                "do not run it." % (where, operation))
        args = step.get("args", {})
        if not isinstance(args, dict):
            problems.append("%s: args must be an object" % where)
            args = {}
        bad_file = _forbidden_text(operation) or _forbidden_text(args)
        if bad_file:
            problems.append(
                "%s: %r names a D5 project or asset file (.drs, .d5a, "
                ".d5m). This skill never reads or writes those files."
                % (where, bad_file))
        phase = classify(operation)
        if "phase" in step and step["phase"] != phase:
            problems.append("%s: phase %r does not match operation %r "
                            "(read as %r). Fix the plan or stop."
                            % (where, step["phase"], operation, phase))
        if "import" in operation_groups(operation) and host != "sketchup":
            problems.append(
                "%s: import operation %r is SketchUp-only in D5 Lite. "
                "The %s edition does not change the host model."
                % (where, operation, host))
        expect = step.get("expect", {})
        if not isinstance(expect, dict):
            problems.append("%s: expect must be an object" % where)
            expect = {}
        if expect and phase != "read":
            problems.append("%s: expect belongs on a read step, so the "
                            "value is read back after the change" % where)
        allow_text = step.get("allow_text", False)
        if not isinstance(allow_text, bool):
            problems.append("%s: allow_text must be true or false" % where)
            allow_text = False
        normalized.append({"operation": operation, "args": args,
                           "phase": phase, "expect": expect,
                           "allow_text": allow_text})
    if normalized:
        if normalized[0]["phase"] != "read":
            problems.append("the first step must be a read step "
                            "(read-only check before any change)")
        change_at = [i for i, s in enumerate(normalized)
                     if s["phase"] in ("write", "render")]
        if change_at and not any(s["phase"] == "read"
                                 for s in normalized[change_at[-1] + 1:]):
            problems.append("a read step must follow the last change "
                            "step (read back before you report success)")
    files = plan.get("expected_files", [])
    if not isinstance(files, list):
        problems.append("expected_files must be a list")
        files = []
    normalized_files = []
    seen_paths = set()
    for index, item in enumerate(files):
        where = "expected_files %s" % (index + 1)
        if not isinstance(item, dict):
            problems.append("%s must be an object" % where)
            continue
        for key in sorted(set(item) - FILE_KEYS):
            problems.append("%s: unknown key %s" % (where, key))
        path = item.get("path")
        if not isinstance(path, str) or not path:
            problems.append("%s: path must be a file path" % where)
            continue
        if path in seen_paths:
            problems.append("%s: path is listed twice: %s" % (where, path))
        seen_paths.add(path)
        min_bytes = item.get("min_bytes", 1)
        if not isinstance(min_bytes, int) or min_bytes < 1:
            problems.append("%s: min_bytes must be a whole number "
                            "of 1 or more" % where)
            min_bytes = 1
        channel = item.get("channel")
        if channel is not None and not isinstance(channel, str):
            problems.append("%s: channel must be text" % where)
            channel = None
        normalized_files.append({"path": path, "min_bytes": min_bytes,
                                 "channel": channel})
    if any(s["phase"] == "render" for s in normalized) \
            and not normalized_files:
        problems.append("a render step needs expected_files, so each "
                        "render file and channel can be checked")
    overwrite = plan.get("overwrite_outputs", False)
    if not isinstance(overwrite, bool):
        problems.append("overwrite_outputs must be true or false")
        overwrite = False
    if problems:
        fail("The plan is not valid:\n- " + "\n- ".join(problems), 2)
    return {"name": plan.get("name"), "host": host, "steps": normalized,
            "expected_files": normalized_files,
            "overwrite_outputs": overwrite}


def read_plan_file(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except OSError as exc:
        fail("Cannot read the plan file %s: %s" % (path, exc), 2)
    except ValueError as exc:
        fail("The plan file %s is not valid JSON: %s" % (path, exc), 2)


def plan_summary(plan, probe_result):
    return {
        "name": plan["name"],
        "host": plan["host"],
        "cli": probe_result["cli"],
        "cli_version": probe_result["version"],
        "steps": [{"operation": s["operation"], "phase": s["phase"],
                   "args": s["args"], "expect": s["expect"]}
                  for s in plan["steps"]],
        "expected_files": plan["expected_files"],
        "overwrite_outputs": plan["overwrite_outputs"],
        "approval_needed": any(s["phase"] != "read"
                               for s in plan["steps"]),
        "unknown_operations": probe_result["unknown_operations"],
        "reminder": HOST_REMINDERS[plan["host"]],
    }


# ---------------------------------------------------------------- run

def lookup(data, dotted):
    """Read a dotted path such as materials.wall.roughness. KeyError if absent."""
    current = data
    for part in dotted.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() \
                and int(part) < len(current):
            current = current[int(part)]
        else:
            raise KeyError(dotted)
    return current


def verify_files(expected_files):
    """Check render files: each one exists and holds enough bytes."""
    checks = []
    problems = []
    for item in expected_files:
        path = item["path"]
        size = os.path.getsize(path) if os.path.isfile(path) else None
        ok = size is not None and size >= item["min_bytes"]
        checks.append({"path": path, "channel": item["channel"],
                       "bytes": size, "min_bytes": item["min_bytes"],
                       "ok": ok})
        if not ok:
            label = path + (" (channel %s)" % item["channel"]
                            if item["channel"] else "")
            if size is None:
                problems.append("render file is missing: %s" % label)
            else:
                problems.append("render file is too small: %s holds "
                                "%s bytes, expected at least %s"
                                % (label, size, item["min_bytes"]))
    return checks, problems


def run_plan(cli, plan, probe_result, approved, template, timeout):
    """Run a validated plan. Return the report dict."""
    needs_approval = any(s["phase"] != "read" for s in plan["steps"])
    if needs_approval and not approved:
        fail("The plan changes the D5 Lite scene. Show the plan to "
             "the user, get approval, then run again with --approved.", 3)
    if not plan["overwrite_outputs"]:
        existing = [f["path"] for f in plan["expected_files"]
                    if os.path.exists(f["path"])]
        if existing:
            fail("These render files already exist: %s. Use new file "
                 "names, or set overwrite_outputs in the plan after "
                 "the user approves the overwrite."
                 % ", ".join(existing), 3)
    step_reports = []
    read_outputs = []
    expect_checks = []
    for index, step in enumerate(plan["steps"]):
        argv = build_call(template, step["operation"], step["args"])
        code, out, err = run_cli(cli, argv, timeout)
        if code != 0:
            fail("Step %s (%s) failed with exit %s. %s Steps before "
                 "it may already have changed the scene: read the "
                 "scene again before you retry."
                 % (index + 1, step["operation"], code,
                    err.strip()[:500]), 5)
        output = out.strip()
        parsed = None
        if output:
            try:
                parsed = json.loads(output)
            except ValueError:
                if not step["allow_text"]:
                    fail("Step %s (%s) answered with text, not JSON: "
                         "%s. The connector shape may have changed. "
                         "Stop and report the answer."
                         % (index + 1, step["operation"],
                            output[:300]), 5)
                parsed = output
        step_reports.append({"operation": step["operation"],
                             "phase": step["phase"], "output": parsed})
        if step["phase"] == "read":
            read_outputs.append(parsed)
            for dotted, expected in sorted(step["expect"].items()):
                try:
                    actual = lookup(parsed, dotted)
                except (KeyError, TypeError):
                    actual = None
                    ok = False
                else:
                    ok = actual == expected
                expect_checks.append({"path": dotted,
                                      "expected": expected,
                                      "actual": actual, "ok": ok})
                if not ok:
                    fail("Read-back check failed at step %s: %s is "
                         "%r, expected %r. The change did not land "
                         "as planned. Report the before and after "
                         "values; do not claim success."
                         % (index + 1, dotted, actual, expected), 5)
    file_checks, file_problems = verify_files(plan["expected_files"])
    if file_problems:
        fail("Render file check failed:\n- " + "\n- ".join(file_problems), 5)
    before = read_outputs[0] if read_outputs else None
    after = read_outputs[-1] if read_outputs else None
    changes = []
    last_expect = {}
    for step in plan["steps"]:
        if step["phase"] == "read" and step["expect"]:
            last_expect = step["expect"]
    for dotted in sorted(last_expect):
        try:
            before_value = lookup(before, dotted)
        except (KeyError, TypeError):
            before_value = None
        try:
            after_value = lookup(after, dotted)
        except (KeyError, TypeError):
            after_value = None
        changes.append({"path": dotted, "before": before_value,
                        "after": after_value})
    return {
        "name": plan["name"],
        "host": plan["host"],
        "cli": cli,
        "cli_version": probe_result["version"],
        "steps": step_reports,
        "expect_checks": expect_checks,
        "changes": changes,
        "files": file_checks,
        "reminder": HOST_REMINDERS[plan["host"]],
    }


def write_report(path, report):
    if os.path.exists(path):
        fail("The report file already exists: %s. Use a new name." % path, 3)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, sort_keys=True)
        handle.write("\n")


# ---------------------------------------------------------------- commands

def _add_cli_args(parser, timeout_default=60):
    parser.add_argument("--cli", help="path to D5LiteWorkflowCli.exe")
    parser.add_argument("--search-root", action="append", default=[],
                        help="extra folder to search for the connector")
    parser.add_argument("--timeout", type=int, default=timeout_default,
                        help="seconds to wait for one connector call")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Thin wrapper for the official D5 Lite workflow CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_locate = sub.add_parser("locate", help="find the connector program")
    _add_cli_args(p_locate)

    p_probe = sub.add_parser("probe", help="read the connector help")
    _add_cli_args(p_probe)

    p_check = sub.add_parser("check", help="read-only live check")
    _add_cli_args(p_check)
    p_check.add_argument("--read-operation", required=True,
                         help="a read operation from the probe output")
    p_check.add_argument("--args-json", default="{}",
                         help="arguments for the read operation, as JSON")
    p_check.add_argument("--invoke-template", default=DEFAULT_TEMPLATE)

    p_plan = sub.add_parser("plan", help="check a plan, run nothing")
    _add_cli_args(p_plan)
    p_plan.add_argument("--plan", required=True)

    p_run = sub.add_parser("run", help="run an approved plan")
    _add_cli_args(p_run, timeout_default=1800)
    p_run.add_argument("--plan", required=True)
    p_run.add_argument("--approved", action="store_true",
                       help="the user approved this exact plan")
    p_run.add_argument("--invoke-template", default=DEFAULT_TEMPLATE)
    p_run.add_argument("--report", help="write the report to this new file")

    p_verify = sub.add_parser("verify-files",
                              help="check the render files of a plan")
    p_verify.add_argument("--plan", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "verify-files":
            raw = read_plan_file(args.plan)
            files = raw.get("expected_files", []) if isinstance(raw, dict) \
                else []
            # Shape-check the file list without a connector: reuse the
            # plan rules with a read-only step that needs no discovery.
            checked = validate_plan(
                {"host": raw.get("host", "sketchup"),
                 "steps": [{"operation": "scene.read"}],
                 "expected_files": files},
                ["scene.read"])
            checks, problems = verify_files(checked["expected_files"])
            print(json.dumps({"files": checks}, indent=2, sort_keys=True))
            if problems:
                fail("Render file check failed:\n- "
                     + "\n- ".join(problems), 5)
            return 0

        cli = locate_cli(args.cli, args.search_root)
        if args.command == "locate":
            print(json.dumps({"cli": cli}, indent=2))
            return 0
        if args.command == "probe":
            result = probe(cli, args.timeout)
            print(json.dumps(result, indent=2, sort_keys=True))
            if result["unknown_operations"]:
                print("WARNING: operations that fit no known group: %s. "
                      "A plan may not use them."
                      % ", ".join(result["unknown_operations"]),
                      file=sys.stderr)
            if result["missing_core_groups"]:
                fail("The D5 Lite operation set does not match the "
                     "expected one. No operation fits: %s. This is "
                     "Beta drift or the wrong connector version. "
                     "Stop and report it; do not work around it."
                     % ", ".join(result["missing_core_groups"]), 5)
            return 0
        result = probe_or_stop(cli, args.timeout)
        if args.command == "check":
            operation = args.read_operation
            if operation not in result["operations"]:
                fail("Unknown operation %r. The connector offers: %s."
                     % (operation, ", ".join(result["operations"])), 2)
            if classify(operation) != "read":
                fail("Operation %r is not a read operation. The check "
                     "must stay read-only." % operation, 2)
            try:
                call_args = json.loads(args.args_json)
            except ValueError as exc:
                fail("--args-json is not valid JSON: %s" % exc, 2)
            if not isinstance(call_args, dict):
                fail("--args-json must be a JSON object.", 2)
            argv_call = build_call(args.invoke_template, operation, call_args)
            code, out, err = run_cli(cli, argv_call, args.timeout)
            if code != 0:
                fail("The read operation failed with exit %s. %s Is "
                     "the host program running, with D5 Lite started "
                     "in it, under the same Windows user?"
                     % (code, err.strip()[:500]), 5)
            try:
                scene = json.loads(out) if out.strip() else None
            except ValueError:
                fail("The read operation answered with text, not "
                     "JSON: %s. The connector shape may have "
                     "changed. Stop and report the answer."
                     % out.strip()[:300], 5)
            print(json.dumps(
                {"cli": cli, "cli_version": result["version"],
                 "operation": operation, "scene": scene},
                indent=2, sort_keys=True))
            return 0
        plan = validate_plan(read_plan_file(args.plan), result["operations"])
        if args.command == "plan":
            print(json.dumps(plan_summary(plan, result),
                             indent=2, sort_keys=True))
            return 0
        if args.report and os.path.exists(args.report):
            fail("The report file already exists: %s. Use a new name."
                 % args.report, 3)
        report = run_plan(cli, plan, result, args.approved,
                          args.invoke_template, args.timeout)
        if args.report:
            write_report(args.report, report)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0
    except D5Error as exc:
        print("ERROR: %s" % exc, file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())
