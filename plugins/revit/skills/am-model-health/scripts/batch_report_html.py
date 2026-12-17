"""Render the JSON from `batch_model_audit.py collect` as one static HTML page (issue #174).

The page has inline CSS only. It needs no script, no font and no network.
"""

import argparse
import html
import json
import os
import stat
import sys

LIMIT = 4 * 1024 * 1024
CSS = """
body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;margin:2rem;color:#1c1c1b;background:#f4f4f1}
h1{font-size:1.4rem;margin:0 0 .25rem}h2{font-size:1.05rem;margin:2rem 0 .5rem}
table{border-collapse:collapse;background:#fff;margin:.5rem 0}
th,td{border:1px solid #c9c9c4;padding:.3rem .6rem;text-align:left;vertical-align:top}
th{background:#e7e7e3}td.n{text-align:right;font-variant-numeric:tabular-nums}
.meta{color:#3a3a38}.ok{color:#14532d}.warn{color:#92400e;font-weight:600}
.bad{color:#991b1b;font-weight:600}.info{color:#3a3a38}
.badge{display:inline-block;padding:0 .5rem;border:1px solid currentColor;border-radius:.6rem}
"""
STATUS_CLASS = {"audited": "ok", "incomplete": "warn", "ok": "ok", "warn": "warn", "bad": "bad", "info": "info"}


def esc(value):
    return html.escape(str(value), quote=True)


def badge(status):
    return '<span class="badge %s">%s</span>' % (STATUS_CLASS.get(status, "bad"), esc(status))


def cell(value, css=""):
    return "<td%s>%s</td>" % (' class="%s"' % css if css else "", value)


def table(head, rows):
    out = ["<table><thead><tr>%s</tr></thead><tbody>" % "".join("<th>%s</th>" % esc(h) for h in head)]
    out += ["<tr>%s</tr>" % "".join(row) for row in rows]
    out.append("</tbody></table>")
    return "\n".join(out)


def read_report(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
        raise ValueError("Use a regular JSON file up to 4 MiB.")
    with open(path, "rb") as stream:
        data = json.loads(stream.read().decode("utf-8-sig"))
    if not isinstance(data, dict) or data.get("kind") != "revit-batch-audit" or not isinstance(data.get("models"), list):
        raise ValueError("This is not a batch_model_audit.py collect report.")
    return data


def render(report):
    models = report["models"]
    runtime = report.get("runtime") or {}
    audited = [m for m in models if isinstance(m.get("summary"), dict)]
    parts = ['<!doctype html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             "<title>Batch model audit</title><style>%s</style></head><body>" % CSS,
             "<h1>Batch model audit</h1>",
             '<p class="meta">Run %s. Overall %s. %d model(s).</p>' % (
                 esc(report.get("run_id", "?")), badge(report.get("status", "?")), len(models))]
    if runtime:
        parts.append('<p class="meta">Host: %s</p>' % esc(", ".join("%s %s" % (k, v) for k, v in sorted(runtime.items()))))
    if report.get("failure"):
        parts.append('<p class="bad">%s</p>' % esc(report["failure"]))
    if report.get("fixture_checks_matched"):
        parts.append('<p class="ok">The fixture expectations matched.</p>')

    parts.append("<h2>Models</h2>")
    rows = []
    for m in models:
        s = m.get("summary") or {}
        notes = []
        if not m.get("original_unchanged", True):
            notes.append("source file changed")
        if not m.get("staged_unchanged", True):
            notes.append("staged copy changed")
        if m.get("host_close_failed"):
            notes.append("close failed")
        if s.get("cad_coverage_partial"):
            notes.append("CAD coverage partial")
        if s.get("parameter_details_truncated"):
            notes.append("parameter details truncated")
        rows.append([cell(esc(m.get("id", ""))), cell(esc(m.get("model", ""))), cell(badge(m.get("status", "?"))),
                     cell(esc(s.get("health_bad", "")), "n"), cell(esc(s.get("health_warn", "")), "n"),
                     cell(esc(s.get("parameter_offenders", "")), "n"), cell(esc("; ".join(notes)))])
    parts.append(table(["#", "Model", "Status", "Health bad", "Health warn", "Parameter offenders", "Notes"], rows))

    names = sorted({n for m in audited for n in m["summary"].get("health_checks", {})})
    if names:
        parts.append("<h2>Health checks by model</h2>")
        rows = []
        for name in names:
            row = [cell(esc(name))]
            for m in audited:
                c = m["summary"]["health_checks"].get(name)
                row.append(cell("%s %s" % (badge(c["status"]), esc(c["value"])) if c else "-"))
            rows.append(row)
        parts.append(table(["Check"] + ["#%s" % m.get("id") for m in audited], rows))

    cats = sorted({n for m in audited for n in m["summary"].get("parameter_checks", {})})
    if cats:
        parts.append("<h2>Parameter checks by model</h2>")
        parts.append('<p class="meta">Each cell shows failed of total elements.</p>')
        rows = []
        for cat in cats:
            row = [cell(esc(cat))]
            for m in audited:
                c = m["summary"]["parameter_checks"].get(cat)
                if not c:
                    row.append(cell("-"))
                    continue
                detail = ", ".join("%s: %d missing, %d empty" % (esc(k), v["missing"], v["empty"])
                                   for k, v in sorted(c["by_parameter"].items()) if v["missing"] or v["empty"])
                row.append(cell("<span class=\"%s\">%d of %d</span>%s" % (
                    "bad" if c["failed"] else "ok", c["failed"], c["total"], "<br>" + detail if detail else "")))
            rows.append(row)
        parts.append(table(["Category"] + ["#%s" % m.get("id") for m in audited], rows))
    parts.append("</body></html>")
    return "\n".join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", help="JSON saved from batch_model_audit.py collect.")
    parser.add_argument("--out", required=True, help="New HTML file to write. It is not overwritten.")
    args = parser.parse_args(argv)
    try:
        page = render(read_report(args.report))
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(args.out, flags, 0o600), "w", encoding="utf-8") as stream:
            stream.write(page)
        print(json.dumps({"kind": "batch-report-html", "out": args.out}))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Batch report failed: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
