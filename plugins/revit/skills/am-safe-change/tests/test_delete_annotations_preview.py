"""Tests for scripts/delete_annotations_preview.py and its use with delete_approval.py and dry_run_checks.py
(issues #443 and #444). Fixture data only."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))

import delete_annotations_preview as dap  # noqa: E402
import run_checks as checks  # noqa: E402


def read_fixture(views=8, per_view=18, on_sheet=True):
    """144 keynote tags with the text K-01 in 8 plan views, plus tags that stay."""
    view_rows = [{"id": 100 + v, "name": "Plan %d" % v, "on_sheet": on_sheet} for v in range(views)]
    tags = []
    next_id = 1000
    for v in range(views):
        for _ in range(per_view):
            tags.append({"id": next_id, "view_id": 100 + v, "category": "Keynote Tags", "class": "IndependentTag",
                         "text": "K-01", "host_ids": [next_id + 5000]})
            next_id += 1
        tags.append({"id": next_id, "view_id": 100 + v, "category": "Keynote Tags", "class": "IndependentTag",
                     "text": "K-02", "host_ids": []})
        next_id += 1
    return {"document": "Test Doc", "views": view_rows, "tags": tags}


def test_preview_has_one_deletion_per_tag_and_counts_per_view():
    preview = dap.plan(read_fixture(), "K-01")
    assert len(preview["deletions"]) == 144
    assert preview["counts_by_view"]["Plan 0"] == 18 and len(preview["counts_by_view"]) == 8
    assert preview["expected_dependent_categories"] == ["Views", "Sheets", "Title Blocks"]
    assert preview["expected_uncategorized"] == [dap.TRACKER]
    keep = set(t["id"] for t in read_fixture()["tags"] if t["text"] == "K-02")
    assert not keep & set(d["id"] for d in preview["deletions"])
    assert not preview["blocked"]


def test_views_not_on_sheets_expect_no_sheet_dependents():
    preview = dap.plan(read_fixture(on_sheet=False), "K-01")
    assert preview["expected_dependent_categories"] == ["Views"]


def test_view_and_category_filters_and_block_on_no_match():
    preview = dap.plan(read_fixture(), "K-01", views=["Plan 1"])
    assert len(preview["deletions"]) == 18
    assert dap.plan(read_fixture(), "nothing")["blocked"]
    with pytest.raises(ValueError):
        dap.plan(read_fixture(), "K-01", views=["Missing view"])
    with pytest.raises(ValueError):
        dap.plan(read_fixture(), "  ")


def test_144_tags_flow_through_receipt_and_change_list(tmp_path):
    read = read_fixture()
    preview = dap.plan(read, "K-01")
    ids = [d["id"] for d in preview["deletions"]]
    preview_file = tmp_path / "p.json"
    preview_file.write_text(json.dumps(preview), encoding="utf-8")
    # The runtime record lists 50 of the 144 deleted ids (issue #443).
    modified = ([{"id": 1 + i, "category": "Sheets", "name": "S"} for i in range(8)]
                + [{"id": 20 + i, "category": "Title Blocks", "name": "T"} for i in range(8)]
                + [{"id": 40 + i, "category": "Views", "name": "V"} for i in range(8)]
                + [{"id": 60, "name": "Keynote Tags On Sheets Tracker", "class": "Element"}])
    run = {"mode": "dry_run", "status": "ok", "decision": "rolled_back", "result_truncated": False,
           "run_id": "r1", "exit_code": 0, "error": None, "blocked": [], "failures": [], "dialogs": [],
           "warnings": [], "closed_documents": [], "unclosed_documents": [],
           "changes": {"deleted_count": 144, "deleted": ids[:50], "modified": modified,
                       "by_category": {"Keynote Tags": 144, "Sheets": 8, "Title Blocks": 8, "Views": 8,
                                       "(no category)": 1}}}
    run_file = tmp_path / "run.json"
    run_file.write_text(json.dumps({"response": run}), encoding="utf-8")
    receipt = tmp_path / "receipt.json"
    receipt.write_text(json.dumps({"kind": "delete-receipt", "deleted_ids": ids}), encoding="utf-8")
    digest = hashlib.sha256(preview_file.read_bytes()).hexdigest()
    done = subprocess.run([sys.executable, str(SCRIPTS / "delete_approval.py"), str(preview_file), "--dry-run",
                           str(run_file), "--approved-preview-sha256", digest, "--receipt", str(receipt)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    review = checks.review_change_list(run, preview, dap.annotation_rows(preview, read)["annotations"])
    assert not review["blocking"], review["stops"]
    assert len(review["text_changes"]) == 144
