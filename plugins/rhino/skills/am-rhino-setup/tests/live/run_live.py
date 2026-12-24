#!/usr/bin/env python3
"""Opt-in live Rhino test harness for am-rhino-setup (issue #381). No AI.

Run:   python run_live.py --run        (or set AM_RHINO_LIVE=1)
Skips: exit 0 with one "skipped: ..." line when the harness is not switched on, when
       Rhino 8 or 9 is not found, or when this is not Windows.
Route: the RhinoCode fallback of am-rhino-setup (the Rhino command _-RunPythonScript, with
       the file contract of scripts/rhinocode_job.py). The harness starts its OWN Rhino
       process with an empty new document and a work folder of its own. It never uses a Rhino
       that the user opened and never opens or saves a file of yours. It ends only its own process.
       Order in that one Rhino: the probe and the template job on the empty document, then
       fixture.py builds known geometry, then skill_runner.py runs each read-only skill
       script in SKILL_SCRIPTS and captures its AM_RESULT line to a file, then finish.py
       marks the document as unchanged so that Rhino exits. The rows below check those
       results against EXPECTED, the fixture values.
       After the read-only scripts, transfer_cases.py runs the Rhino scripts of am-revit2rhino
       and am-rhino2revit. They change only the harness document and files in the work folder.
       `dwg_import` is not verified live. They are skipped when the revit plugin is missing.
       When Rhino does not close itself after the last script, the harness ends its own
       process and prints WARN. The skill results are complete at that point.
Exit:  0 all checks pass (WARN is not a failure) or skipped, 1 a check failed or Rhino gave no result.
CI does not run this file. The pytest file next to it tests the skip paths only.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SETUP_DIR = os.path.dirname(os.path.dirname(HERE))
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(SETUP_DIR))))
TEMPLATE = os.path.join(SETUP_DIR, "scripts", "rhinocode_job.py")
PROBE = os.path.join(HERE, "probe_checks.py")
FIXTURE = os.path.join(HERE, "fixture.py")
RUNNER = os.path.join(HERE, "skill_runner.py")
FINISH = os.path.join(HERE, "finish.py")
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import transfer_cases  # noqa: E402

TIMEOUT_SECONDS = 300
# After finish.py, Rhino gets this time to close itself. In the live runs (Rhino 8.30) the
# windows closed but the process stayed, also with an empty document and only _-Exit.
EXIT_GRACE_SECONDS = 20

# The read-only skill scripts, in run order: (skill name, script path from the repo root).
# Each prints one AM_RESULT line; skill_runner.py captures and parses it.
SKILL_SCRIPTS = [
    ("am-rhino-model-health", "plugins/rhino/skills/am-rhino-model-health/scripts/rhino_health.py"),
    ("am-rhino-area-report", "plugins/rhino/skills/am-rhino-area-report/scripts/rhino_area_report.py"),
    ("am-rhino-layer-cleanup",
     "plugins/rhino/skills/am-rhino-layer-cleanup/scripts/rhino_layer_plan.py"),
]

# What fixture.py builds, and what the skill results must say about it.
# Change fixture.py and this table together.
EXPECTED = {
    "units": "Meters",
    "object_count": 3,
    "by_layer": {"AMLive::Areas": 2, "Default": 1},
    "area_count": 2,
    "area_total": 62.0,  # 10 x 5 rectangle curve + 4 x 3 planar surface, in m2
    "empty_layers": ["AMLive::Dup-A", "AMLive::Dup_A", "AMLive::Empty"],
    "duplicate_names": [["AMLive::Dup-A", "AMLive::Dup_A"]],
    "default_objects": 1,
    "current_layer": "AMLive::Areas",
}


def opted_in(argv, environ):
    return "--run" in argv or environ.get("AM_RHINO_LIVE", "") == "1"


def find_rhino_exe(environ):
    """Return the path of Rhino.exe for Rhino 9 (first) or 8, or None."""
    override = environ.get("RHINO_EXE", "")
    if override:
        return override if os.path.isfile(override) else None
    roots = []
    for var in ("ProgramFiles", "ProgramW6432"):
        value = environ.get(var, "")
        if value and value not in roots:
            roots.append(value)
    if not roots:
        roots.append(r"C:\Program Files")
    for version in ("Rhino 9", "Rhino 8"):
        for root in roots:
            exe = os.path.join(root, version, "System", "Rhino.exe")
            if os.path.isfile(exe):
                return exe
    return None


def make_script(source_path, out_base, dest_path):
    """Copy a script and point its OUT_BASE line at out_base. Return dest_path."""
    with open(source_path, encoding="utf-8") as f:
        text = f.read()
    new_text, n = re.subn(r'(?m)^OUT_BASE = r".*"$', lambda m: 'OUT_BASE = r"%s"' % out_base, text)
    if n != 1:
        raise ValueError("%s needs exactly one OUT_BASE line, found %d" % (source_path, n))
    with open(dest_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_text)
    return dest_path


def build_command(exe, script_paths):
    """One command line: a new Rhino, no splash, no template, run each script, then exit.
    _-Exit asks nothing because finish.py, the last script, marks the document as unchanged."""
    macro = " ".join('-_RunPythonScript ""%s""' % p for p in script_paths) + " _-Exit"
    return '"%s" /nosplash /notemplate /runscript="%s"' % (exe, macro)


def read_json(path):
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def evaluate(probe, template):
    """Turn the two result files into (name, status, detail) rows. status is PASS, FAIL or SKIP."""
    rows = []
    if probe is None:
        rows.append(("probe_ran", "FAIL", "no probe result file; the script did not run in Rhino"))
    else:
        for c in probe.get("checks", []):
            rows.append((c["name"], "PASS" if c["ok"] else "FAIL", c["detail"]))
    # The template (scripts/rhinocode_job.py) writes document and objects, and a log that ends in "done".
    if template is None:
        rows.append(("template_job_contract", "FAIL", "no template result file"))
    else:
        ok = isinstance(template, dict) and "document" in template and template.get("objects") == 0
        rows.append(("template_job_contract", "PASS" if ok else "FAIL", json.dumps(template, sort_keys=True)))
    return rows


def set_lines(source_path, dest_path, lines):
    """Copy a script and replace one "NAME = ..." line for each (name, new line). Return dest_path."""
    with open(source_path, encoding="utf-8") as f:
        text = f.read()
    for name, line in lines:
        text, n = re.subn(r"(?m)^%s = .*$" % name, lambda m, line=line: line, text)
        if n != 1:
            raise ValueError("%s needs exactly one %s line, found %d" % (source_path, name, n))
    with open(dest_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return dest_path


def make_runner(skill_name, skill_path, out_base, dest_path, inputs=None):
    """Copy skill_runner.py and point it at one skill script. Return dest_path."""
    return set_lines(RUNNER, dest_path, [
        ("OUT_BASE", 'OUT_BASE = r"%s"' % out_base),
        ("SKILL_NAME", 'SKILL_NAME = "%s"' % skill_name),
        ("SKILL_PATH", 'SKILL_PATH = r"%s"' % skill_path),
        ("INPUTS", "INPUTS = %r" % (inputs or {}))])


def _row(name, ok, detail):
    return (name, "PASS" if ok else "FAIL", str(detail))


def _close(a, b):
    return isinstance(a, (int, float)) and abs(a - b) < 1e-6


def _skill_result(payloads, skill_name, rows):
    """The AM_RESULT object of one skill, or None with a FAIL row that says why."""
    payload = payloads.get(skill_name)
    if payload is None:
        rows.append(_row("skill_%s_ran" % skill_name, False,
                         "no result file; the runner did not run in Rhino"))
        return None
    if not payload.get("ok"):
        rows.append(_row("skill_%s_ran" % skill_name, False,
                         payload.get("error") or "runner reported no result"))
        return None
    result = payload.get("result") or {}
    rows.append(_row("skill_%s_status_ok" % skill_name, result.get("status") == "ok",
                     result.get("status")))
    return result


def evaluate_skills(fixture, payloads):
    """Check the fixture and the three skill results against EXPECTED.

    fixture is the fixture.py result (or None). payloads maps skill name to the
    skill_runner.py result file content (or None). Returns (name, status, detail) rows.
    """
    rows = []
    if fixture is None:
        rows.append(_row("fixture_built", False, "no fixture result file"))
    elif not fixture.get("ok"):
        rows.append(_row("fixture_built", False, fixture.get("error") or "fixture failed"))
    else:
        ok = (fixture.get("objects") == EXPECTED["object_count"]
              and fixture.get("units") == EXPECTED["units"]
              and fixture.get("current_layer") == EXPECTED["current_layer"])
        rows.append(_row("fixture_built", ok, json.dumps(fixture, sort_keys=True)))

    health = _skill_result(payloads, "am-rhino-model-health", rows)
    if health is not None:
        rows.append(_row("health_object_count",
                         health.get("object_count") == EXPECTED["object_count"]
                         and health.get("by_layer") == EXPECTED["by_layer"],
                         "objects=%s by_layer=%s" % (health.get("object_count"),
                                                     health.get("by_layer"))))
        findings = {f.get("code"): f for f in health.get("findings", [])}
        empty = findings.get("EMPTY_LAYERS", {})
        rows.append(_row("health_empty_layer_finding",
                         "AMLive::Empty" in (empty.get("paths") or []),
                         empty.get("paths")))
        default = findings.get("DEFAULT_LAYER_OBJECTS", {})
        rows.append(_row("health_default_layer_finding",
                         default.get("count") == EXPECTED["default_objects"],
                         default.get("count")))

    area = _skill_result(payloads, "am-rhino-area-report", rows)
    if area is not None:
        totals = area.get("totals", {})
        rows.append(_row("area_total",
                         totals.get("count") == EXPECTED["area_count"]
                         and _close(totals.get("area_doc_units"), EXPECTED["area_total"])
                         and _close(totals.get("area_m2"), EXPECTED["area_total"])
                         and area.get("units") == EXPECTED["units"],
                         json.dumps(totals, sort_keys=True)))
        area_rows = [r for r in area.get("rows", []) if r.get("layer") == "AMLive::Areas"]
        rows.append(_row("area_row",
                         len(area_rows) == 1
                         and area_rows[0].get("count") == EXPECTED["area_count"]
                         and _close(area_rows[0].get("area_doc_units"), EXPECTED["area_total"]),
                         json.dumps(area_rows, sort_keys=True)))

    plan = _skill_result(payloads, "am-rhino-layer-cleanup", rows)
    if plan is not None:
        empty_paths = sorted(e.get("path") for e in plan.get("empty_layers", []))
        rows.append(_row("layer_empty_plan", empty_paths == EXPECTED["empty_layers"],
                         empty_paths))
        rows.append(_row("layer_duplicate_names",
                         plan.get("duplicate_names") == EXPECTED["duplicate_names"],
                         plan.get("duplicate_names")))
        rows.append(_row("layer_default_objects",
                         plan.get("default_objects", {}).get("count")
                         == EXPECTED["default_objects"]
                         and plan.get("current_layer") == EXPECTED["current_layer"],
                         "default=%s current=%s"
                         % (plan.get("default_objects", {}).get("count"),
                            plan.get("current_layer"))))
    return rows


def log_says_done(path):
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        lines = [l.strip() for l in f if l.strip()]
    return bool(lines) and lines[-1] == "done"


def wait_for_rhino(proc, done_path, timeout=TIMEOUT_SECONDS, grace=EXIT_GRACE_SECONDS,
                   clock=time.time, sleep=time.sleep):
    """Wait until Rhino exits, or `grace` seconds after done_path shows, or the timeout.

    Returns (exited, done). It ends nothing.
    """
    deadline = clock() + timeout
    done = False
    while clock() < deadline:
        if proc.poll() is not None:
            break
        if not done and os.path.isfile(done_path):
            done = True
            deadline = min(deadline, clock() + grace)
        sleep(1)
    return proc.poll() is not None, done or os.path.isfile(done_path)


def exit_row(exited, done):
    """Rhino that stays open after the last script is a warning. Before that it is a failure."""
    if exited and done:
        return ("rhino_exited", "PASS", "Rhino closed itself")
    if done:
        return ("rhino_exited", "WARN",
                "all scripts are done, but Rhino did not close itself; the harness ended its own process")
    return ("rhino_exited", "FAIL", "finish.py did not run")


def main(argv=None, environ=None):
    argv = sys.argv[1:] if argv is None else argv
    environ = os.environ if environ is None else environ
    if not opted_in(argv, environ):
        print("skipped: live Rhino harness is opt-in (pass --run or set AM_RHINO_LIVE=1)")
        return 0
    if os.name != "nt":
        print("skipped: Rhino not found (the harness runs on Windows only)")
        return 0
    exe = find_rhino_exe(environ)
    if exe is None:
        print("skipped: Rhino not found (no Rhino 8 or 9 under Program Files; set RHINO_EXE to override)")
        return 0
    work = tempfile.mkdtemp(prefix="am-rhino-live-")
    if " " in work:
        print("skipped: work folder path has a space (%s); set TEMP to a path with no spaces" % work)
        shutil.rmtree(work, ignore_errors=True)
        return 0
    print("Rhino: %s" % exe)
    print("Work folder: %s" % work)
    proc = None
    try:
        probe_base = os.path.join(work, "probe")
        job_base = os.path.join(work, "job")
        fixture_base = os.path.join(work, "fixture")
        # Probe and template first: both need the empty document. Then the fixture,
        # then one runner per read-only skill script.
        scripts = [make_script(PROBE, probe_base, probe_base + ".py"),
                   make_script(TEMPLATE, job_base, job_base + ".py"),
                   make_script(FIXTURE, fixture_base, fixture_base + ".py")]
        skill_bases = {}
        for skill_name, rel_path in SKILL_SCRIPTS:
            base = os.path.join(work, skill_name)
            skill_bases[skill_name] = base
            scripts.append(make_runner(skill_name, os.path.join(REPO_ROOT, rel_path),
                                       base, base + ".py"))
        scripts += transfer_cases.prepare(REPO_ROOT, work, make_runner, set_lines)
        finish_base = os.path.join(work, "finish")
        scripts.append(make_script(FINISH, finish_base, finish_base + ".py"))
        proc = subprocess.Popen(build_command(exe, scripts))
        print("Started its own Rhino (pid %d), waiting up to %d s" % (proc.pid, TIMEOUT_SECONDS))
        exited, done = wait_for_rhino(proc, finish_base + ".json")
        if not exited:
            print("Rhino did not exit in time; ending only its own pid %d" % proc.pid)
            proc.kill()
        rows = evaluate(read_json(probe_base + ".json"), read_json(job_base + ".json"))
        payloads = dict((name, read_json(base + ".json"))
                        for name, base in skill_bases.items())
        rows += evaluate_skills(read_json(fixture_base + ".json"), payloads)
        rows += transfer_cases.evaluate(REPO_ROOT, work)
        if not log_says_done(job_base + ".log"):
            rows.append(("template_log_done", "FAIL", "job.log has no final 'done' line"))
        else:
            rows.append(("template_log_done", "PASS", "done"))
        rows.append(exit_row(exited, done))
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        shutil.rmtree(work, ignore_errors=True)
    failed = 0
    for name, status, detail in rows:
        print("%-5s %s: %s" % (status, name, detail))
        if status == "FAIL":
            failed += 1
    print("%d passed, %d failed, %d warning(s), %d skipped"
          % tuple([sum(1 for r in rows if r[1] == s) for s in ("PASS", "FAIL", "WARN", "SKIP")]))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
