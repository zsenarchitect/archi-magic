#! python 3
# -*- coding: utf-8 -*-
"""Live Rhino harness: run one read-only skill script and capture its AM_RESULT (issue #381).

run_live.py copies this file to a work folder and replaces the three lines below.
Rhino runs the copy with the command _-RunPythonScript. That route sends no print()
output back to the shell, so this runner captures stdout itself, parses the one
AM_RESULT line, and writes <OUT_BASE>.json:
  {"skill": name, "ok": true, "result": {...}, "stdout_tail": [...]}
On any failure it writes {"skill": name, "ok": false, "error": ..., "stdout_tail": [...]}.
The runner itself changes nothing. Some scripts that it runs change the harness document
(transfer_cases.py).

The skill script runs the way the rhino-mcp tool run_python runs it: the full script
text, with __rhino_doc__ set to the active document and INPUTS set before it.
The pure helpers have no Rhino import, so the offline tests load this file with
plain Python. The run starts only when Rhino can be imported.
"""
import io
import json
import sys
import traceback

OUT_BASE = r"C:\temp\am-rhino-live-skill"
SKILL_NAME = "am-rhino-model-health"
SKILL_PATH = r"C:\temp\skill.py"
INPUTS = {}

RESULT_PREFIX = "AM_RESULT "


def parse_am_result(text):
    """Return (result, error). result is the JSON object on the AM_RESULT line.

    Lines that Rhino prints itself are ignored. Exactly one AM_RESULT line is the
    contract of the skill scripts; zero or more than one is an error, and so is
    JSON that does not parse or is not an object.
    """
    lines = [l for l in text.splitlines() if l.startswith(RESULT_PREFIX)]
    if not lines:
        return None, "no AM_RESULT line in the script output"
    if len(lines) > 1:
        return None, "%d AM_RESULT lines, expected one" % len(lines)
    try:
        result = json.loads(lines[0][len(RESULT_PREFIX):])
    except ValueError as exc:
        return None, "AM_RESULT is not JSON: %s" % exc
    if not isinstance(result, dict):
        return None, "AM_RESULT JSON is not an object"
    return result, None


def run_skill_source(source, doc, inputs):
    """Run skill script text with __rhino_doc__ set, as run_python does.

    Returns (result, error, stdout_text). An exception in the script is an error
    with its traceback, never a crash of the runner.
    """
    buf, out = io.StringIO(), io.StringIO()

    def capture(*args, **kwargs):
        # A Rhino command can replace sys.stdout or write to it. Keep the print() lines apart.
        kwargs.setdefault("file", out)
        print(*args, **kwargs)

    g = {"__name__": "am_live_skill", "__rhino_doc__": doc, "INPUTS": dict(inputs or {}), "print": capture}
    old_stdout = sys.stdout
    sys.stdout = buf
    try:
        exec(compile(source, SKILL_NAME, "exec"), g)
    except Exception:
        return None, traceback.format_exc(), buf.getvalue() + out.getvalue()
    finally:
        sys.stdout = old_stdout
    result, error = parse_am_result(out.getvalue())
    return result, error, buf.getvalue() + out.getvalue()


def _text(value):
    # IronPython 2: json.dumps returns a byte string; io.open in text mode needs unicode.
    if isinstance(value, bytes) and not isinstance(value, type(u"")):
        return value.decode("utf-8")
    return value


def write_result(payload, path):
    text = json.dumps(payload, indent=2, sort_keys=True, default=str)
    with io.open(path, "w", encoding="utf-8") as f:
        f.write(_text(text))


def main(doc):
    with io.open(SKILL_PATH, "r", encoding="utf-8") as f:
        source = f.read()
    result, error, stdout_text = run_skill_source(source, doc, INPUTS)
    payload = {"skill": SKILL_NAME, "ok": error is None,
               "stdout_tail": stdout_text.splitlines()[-5:]}
    if error is None:
        payload["result"] = result
    else:
        payload["error"] = error
    write_result(payload, OUT_BASE + ".json")
    return payload


try:
    import Rhino
except ImportError:
    Rhino = None

if Rhino is not None:
    try:
        main(Rhino.RhinoDoc.ActiveDoc)
    except Exception:
        write_result({"skill": SKILL_NAME, "ok": False,
                      "error": traceback.format_exc(), "stdout_tail": []},
                     OUT_BASE + ".json")
