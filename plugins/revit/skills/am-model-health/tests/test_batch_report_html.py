import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import batch_report_html as rep


def summary(warn=0, bad=0, offenders=0, partial=False):
    return {"health_metrics": 1, "health_bad": bad, "health_warn": warn, "parameter_offenders": offenders,
            "parameter_categories": 1, "parameter_unknown_categories": 0,
            "cad_coverage_partial": partial, "parameter_details_truncated": False,
            "health_checks": {"warnings": {"status": "warn" if warn else "ok", "value": 60 * warn}},
            "parameter_checks": {"OST_Doors": {"total": 4, "passed": 4 - offenders, "failed": offenders,
                                               "by_parameter": {"Mark": {"missing": 0, "empty": offenders, "on_type": 0}}}}}


def report(models=None):
    models = models or [
        {"id": 1, "model": "A.rvt", "status": "audited", "original_unchanged": True, "staged_unchanged": True,
         "summary": summary()},
        {"id": 2, "model": "B.rvt", "status": "incomplete", "original_unchanged": True, "staged_unchanged": True,
         "summary": summary(warn=1, offenders=2, partial=True)},
        {"id": 3, "model": "C.rvt", "status": "source_changed", "original_unchanged": False, "staged_unchanged": True},
    ]
    return {"kind": "revit-batch-audit", "run_id": "ab" * 16, "status": "incomplete", "failure": None,
            "runtime": {"revit_build": "26.3", "engine": "CPython"}, "models": models}


def test_page_shows_every_model_and_check():
    page = rep.render(report())
    for text in ("A.rvt", "B.rvt", "C.rvt", "source file changed", "CAD coverage partial",
                 "warnings", "OST_Doors", "2 of 4", "Mark: 0 missing, 2 empty", "incomplete"):
        assert text in page


def test_page_is_static_and_offline():
    page = rep.render(report())
    assert "<script" not in page.lower()
    assert not re.search(r"https?://|src=|<link|@import|url\(", page, re.I)


def test_names_are_escaped():
    models = report()["models"]
    models[0]["model"] = '<img src=x onerror=alert(1)>"&.rvt'
    page = rep.render(report(models))
    assert "<img" not in page and "&lt;img" in page and "&amp;" in page


def test_cli_writes_new_file_only(tmp_path):
    src = tmp_path / "r.json"
    src.write_text(json.dumps(report()))
    out = tmp_path / "r.html"
    cmd = [sys.executable, str(SCRIPTS / "batch_report_html.py"), str(src), "--out", str(out)]
    assert subprocess.run(cmd, capture_output=True, text=True).returncode == 0
    assert out.read_text(encoding="utf-8").startswith("<!doctype html>")
    again = subprocess.run(cmd, capture_output=True, text=True)
    assert again.returncode == 2


@pytest.mark.parametrize("data", [{"kind": "other", "models": []}, [], {"kind": "revit-batch-audit"}])
def test_other_json_is_refused(tmp_path, data):
    src = tmp_path / "r.json"
    src.write_text(json.dumps(data))
    run = subprocess.run([sys.executable, str(SCRIPTS / "batch_report_html.py"), str(src),
                          "--out", str(tmp_path / "o.html")], capture_output=True, text=True)
    assert run.returncode == 2 and not (tmp_path / "o.html").exists()


def test_renders_real_collect_output(tmp_path):
    # collect() output with no audited rows (missing receipt) still renders.
    models = [{"id": 1, "model": "A.rvt", "status": "receipt_invalid", "original_unchanged": True,
               "staged_unchanged": True}]
    page = rep.render(dict(report(models), failure="The host receipt or staged audit sources could not be verified.", runtime=None))
    assert "receipt_invalid" in page and "could not be verified" in page
