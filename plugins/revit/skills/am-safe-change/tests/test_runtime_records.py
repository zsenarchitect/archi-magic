# -*- coding: utf-8 -*-
"""Tests for the pyRevit agent runtime run-record shape (issues #429, #428).

The runtime record has a top-level "changes" block (added, added_count,
modified, modified_count, deleted, deleted_count, by_category) and no flat
"modified_count" or "modified_by_category". All ids here are fake.
"""
import importlib.util
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, os.path.join(SCRIPTS, "lib"))

import side_effects as se  # noqa: E402


def _cli(name):
    spec = importlib.util.spec_from_file_location(name + "_cli", os.path.join(SCRIPTS, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def record(added=(101, 102, 103), added_count=None, modified=(7,), deleted=()):
    return {"status": "completed", "decision": "committed",
            "result": {"view": "Level 1", "boxes": 3},
            "changes": {"added": list(added),
                        "added_count": len(added) if added_count is None else added_count,
                        "modified": list(modified), "modified_count": len(modified),
                        "deleted": list(deleted), "deleted_count": len(deleted),
                        "by_category": {"Lines": 3, "Views": 1},
                        "transactions": ["Agent: test"]}}


def write(path, data):
    with io.open(str(path), "w", encoding="utf-8") as f:
        f.write(json.dumps(data))
    return str(path)


# --- #429: readers accept the runtime record ----------------------------------

def test_unwrap_dryrun_maps_changes_to_flat_shape():
    dry = se.unwrap_dryrun(record())
    assert dry["modified_count"] == 4
    assert dry["modified_by_category"] == {"Lines": 3, "Views": 1}


def test_unwrap_dryrun_reads_a_saved_bridge_reply():
    assert se.unwrap_dryrun({"response": record()})["modified_count"] == 4


def test_unwrap_dryrun_keeps_the_flat_shape():
    flat = {"result": {"modified_count": 5, "modified_by_category": {"Sheets": 5}}}
    assert se.unwrap_dryrun(flat) == {"modified_count": 5, "modified_by_category": {"Sheets": 5}}


def test_by_category_from_listed_rows_when_the_block_is_missing():
    rec = record(added=())
    rec["changes"]["added"] = [{"id": 1, "category": "Lines"}, {"id": 2, "category": "Lines"}]
    rec["changes"]["added_count"] = 2
    del rec["changes"]["by_category"]
    assert se.read_changes(rec)["by_category"] == {"Lines": 2}


def test_by_category_nested_by_kind():
    rec = record()
    rec["changes"]["by_category"] = {"added": {"Lines": 3}, "modified": {"Views": 1}}
    assert se.read_changes(rec)["by_category"] == {"Lines": 3, "Views": 1}


def test_side_effects_on_a_runtime_record_shows_the_real_count():
    preview = {"steps": [{"id": 7}], "expected_dependent_categories": ["Lines"]}
    s = se.summarize(preview, record(), ["Views"])
    assert s["available"] is True
    assert s["modified_count"] == 4
    assert s["regenerated"] == 3


def test_ownership_inputs_take_categories_from_the_record(tmp_path):
    cli = _cli("ownership")
    prev = write(tmp_path / "p.json", {"steps": [{"id": 7}]})
    dry = write(tmp_path / "dry.json", record())
    out = str(tmp_path / "in.json")
    assert cli.main(["inputs", "--preview", prev, "--dryrun", dry, "--out", out]) == 0
    data = json.load(io.open(out, encoding="utf-8"))
    assert data["categories"] == ["Lines", "Views"]
    assert data["ids"] == [7]


def test_ownership_inputs_run_adds_the_added_ids(tmp_path, capsys):
    cli = _cli("ownership")
    prev = write(tmp_path / "p.json", {"steps": [{"id": 7}]})
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write(run_dir / "response.json", record())
    out = str(tmp_path / "in.json")
    assert cli.main(["inputs", "--preview", prev, "--run", str(run_dir),
                     "--dryrun", str(run_dir / "response.json"), "--out", out]) == 0
    data = json.load(io.open(out, encoding="utf-8"))
    assert data["ids"] == [7, 101, 102, 103]
    assert "WARN" not in capsys.readouterr().out


def test_ownership_inputs_run_without_a_preview(tmp_path):
    cli = _cli("ownership")
    run = write(tmp_path / "response.json", record())
    out = str(tmp_path / "in.json")
    assert cli.main(["inputs", "--run", run, "--out", out]) == 0
    assert json.load(io.open(out, encoding="utf-8"))["ids"] == [101, 102, 103, 7]


def test_ownership_inputs_warns_when_the_record_lists_too_few_ids(tmp_path, capsys):
    cli = _cli("ownership")
    run = write(tmp_path / "response.json", record(added_count=9))
    out = str(tmp_path / "in.json")
    assert cli.main(["inputs", "--run", run, "--out", out]) == 0
    text = capsys.readouterr().out
    assert ("The run created 9 elements, but the record lists 3. "
            "Pass the other ids with --ids.") in text


def test_ownership_inputs_run_needs_a_changes_block(tmp_path, capsys):
    cli = _cli("ownership")
    run = write(tmp_path / "response.json", {"result": {"a": 1}})
    assert cli.main(["inputs", "--run", run, "--out", str(tmp_path / "in.json")]) == 2
    assert "changes" in capsys.readouterr().out


def test_content_check_on_a_summary_result_is_bad_input(tmp_path, capsys):
    cli = _cli("dry_run_checks")
    dry = write(tmp_path / "dry.json", {"result": {"view": "Level 1", "boxes": 3}})
    assert cli.main(["content", "--dryrun", dry]) == 2
    assert "No dry-run content found" in capsys.readouterr().out


def test_content_check_on_a_runtime_record_with_a_summary_is_bad_input(tmp_path, capsys):
    cli = _cli("dry_run_checks")
    assert cli.main(["content", "--dryrun", write(tmp_path / "d.json", record())]) == 2
    assert "dry_run_content.collect()" in capsys.readouterr().out


def test_content_check_still_takes_a_bare_content_object(tmp_path):
    cli = _cli("dry_run_checks")
    dry = write(tmp_path / "dry.json", {"result": {"view": {"id": 1}, "elements": [], "tags": []}})
    assert cli.main(["content", "--dryrun", dry]) in (0, 1)


# --- #428: labels for deletes in a dry run -------------------------------------

FACTS = {
    501: {"is_symbol": True, "family": "Fam A", "instances": 0, "in_family_symbols": False},
    502: {"is_symbol": True, "family": "Fam A", "instances": 2, "in_family_symbols": True},
    503: {"is_symbol": False, "host_id": 7},
    504: {"is_symbol": True, "family": "Fam B", "instances": 0, "in_family_symbols": False},
}


def kinds(labels):
    return dict((r["id"], r["kind"]) for r in labels)


def test_hidden_variant_hosted_dependent_and_unexplained():
    labels = se.label_deletes([501, 502, 503, 504, 999], FACTS,
                              edited_families=["Fam A"], edited_ids=[7])
    assert kinds(labels) == {501: se.HIDDEN_VARIANT, 502: se.UNEXPLAINED,
                             503: se.HOSTED_DEPENDENT, 504: se.UNEXPLAINED,
                             999: se.UNEXPLAINED}


def test_label_deletes_accepts_string_keys_from_json():
    facts = dict((str(k), v) for k, v in FACTS.items())
    assert kinds(se.label_deletes([501], facts, ["Fam A"]))[501] == se.HIDDEN_VARIANT


def test_deletes_text_groups_by_label_and_warns_on_unexplained():
    text = se.deletes_text(se.label_deletes([501, 503, 999], FACTS, ["Fam A"], [7]))
    assert "hidden family type variant, no users" in text
    assert "hosted on an edited element" in text
    assert "WARN: Deleted, unexplained delete (1): 999." in text
    assert se.deletes_text([]) == "No deleted elements."


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))
