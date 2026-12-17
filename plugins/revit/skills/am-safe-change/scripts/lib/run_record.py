# -*- coding: utf-8 -*-
"""Shared dry-run record checks that name each missing or wrong field.

The `run_modify` response is not the same as the `get_run` record for the
same run_id. The `run_modify` response lacks some fields, for example
`mode`, `exit_code`, `error`, `result_truncated`, `closed_documents` and
`unclosed_documents`. A script that needs them must say which ones are
missing, and which record to save, instead of a generic message.

These helpers only add a clearer message. Each script keeps its own check
as well, so a dry run that did not roll back, failed or was truncated still
blocks.

Works in CPython 3 and IronPython 2.7 (no f-strings).
"""
import json
import os
import re

GET_RUN_HINT = "save the get_run record for this run_id, not the run_modify response."


def quoted_list(names):
    quoted = ["'" + name + "'" for name in names]
    if len(quoted) <= 2:
        return " and ".join(quoted)
    return ", ".join(quoted[:-1]) + " and " + quoted[-1]


def missing_message(record, required):
    """Return the message for missing fields, or None when all are present."""
    missing = [name for name in required if name not in record]
    if missing:
        return "Missing %s: %s" % (quoted_list(missing), GET_RUN_HINT)
    return None


def run_problem(record, required, expect=(), empty=(), label="a successful rolled-back dry run"):
    """Name each field that fails. Return None when none fails.

    required: field names that must be in the record.
    expect:   (name, allowed values) pairs.
    empty:    field names that must be empty or null when present.
    """
    if not isinstance(record, dict):
        return "The record is not a JSON object: " + GET_RUN_HINT
    message = missing_message(record, required)
    if message:
        return message
    wrong = []
    for name, allowed in expect:
        if name in record and record[name] not in allowed:
            wrong.append("'%s' is %s, not %s" % (
                name, json.dumps(record[name]), " or ".join(json.dumps(item) for item in allowed)))
    for name in empty:
        if record.get(name):
            wrong.append("'%s' is not empty" % name)
    if wrong:
        return "This is not %s. %s. Run it again." % (label, "; ".join(wrong))
    return None


def default_run_dir():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise ValueError("APPDATA is not set. Give --run-dir.")
    return os.path.join(appdata, "pyRevit", "agent", "runs")


def find_run_record(run_dir, run_id):
    """Find <run_dir>/<date>-<time>-<run_id>/response.json, the runtime's own record."""
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9_.-]*\Z", run_id):
        raise ValueError("The run id has characters that are not allowed.")
    run_dir = str(run_dir)
    if not os.path.isdir(run_dir):
        raise ValueError("Run folder not found: %s" % run_dir)
    hits = []
    for name in sorted(os.listdir(run_dir)):
        folder = os.path.join(run_dir, name)
        target = os.path.join(folder, "response.json")
        if (os.path.isdir(folder) and (name == run_id or name.endswith("-" + run_id))
                and os.path.isfile(target)):
            hits.append(target)
    if not hits:
        raise ValueError("No run folder with response.json for run id %s in %s." % (run_id, run_dir))
    if len(hits) > 1:
        raise ValueError("%d run folders match run id %s. Use a longer run id or a saved file." % (len(hits), run_id))
    return hits[0]


def record_path(path, run_id, run_dir, what):
    """Return the saved-file path, or the runtime's record for run_id. Give one, not both."""
    if path and run_id:
        raise ValueError("Give %s as a file or as a run id, not both." % what)
    if run_id:
        return find_run_record(run_dir or default_run_dir(), run_id)
    return path
