"""Dry-run checks name each missing or wrong field, and say which record to save."""

import json
from pathlib import Path
import sys

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import family_preview_plan  # noqa: E402
import run_record  # noqa: E402
import sheet_creation_preview as creation  # noqa: E402
import sheet_placement_preview as placement  # noqa: E402
import verify_toposolid_alignment  # noqa: E402
import view_filter_transfer_preview  # noqa: E402
import warning_repair_preview  # noqa: E402
from test_sheet_creation import runtime_record, sheet_host  # noqa: E402,F401

HINT = "save the get_run record for this run_id, not the run_modify response."
CHANGES = {"added_count": 0, "modified_count": 0, "deleted_count": 0, "by_category": {}}


def full_dry_run():
    """A dry-run record as get_run returns it."""
    return {"mode": "dry_run", "status": "ok", "decision": "rolled_back", "approval": None,
            "run_id": "0123456789ab", "exit_code": 0, "error": None, "result_truncated": False,
            "failures": [], "dialogs": [], "blocked": [], "warnings": [],
            "closed_documents": [], "unclosed_documents": [], "changes": dict(CHANGES), "result": {}}


def run_modify_shaped():
    """The run_modify response has no mode, exit_code, error, result_truncated or document lists."""
    record = full_dry_run()
    for field in ("mode", "exit_code", "error", "result_truncated", "closed_documents", "unclosed_documents"):
        del record[field]
    return record


# --- the shared helper ---

def test_helper_names_every_missing_field():
    message = run_record.run_problem({"status": "ok"}, ("status", "mode", "exit_code", "result_truncated"))
    assert message == "Missing 'mode', 'exit_code' and 'result_truncated': " + HINT


def test_helper_names_every_wrong_field():
    record = dict(full_dry_run(), decision="committed", exit_code=1, failures=[{"severity": "Error"}])
    message = run_record.run_problem(record, ("decision",), (("decision", ("rolled_back",)), ("exit_code", (0,))),
                                     ("failures",))
    assert "'decision' is \"committed\", not \"rolled_back\"" in message
    assert "'exit_code' is 1, not 0" in message
    assert "'failures' is not empty" in message


def test_helper_passes_a_full_record():
    assert run_record.run_problem(full_dry_run(), ("mode",), (("mode", ("dry_run",)),), ("failures",)) is None


# --- sheet creation and placement ---

def test_creation_run_modify_response_gets_the_field_naming_message():
    with pytest.raises(ValueError) as error:
        creation.checked_run(run_modify_shaped(), "rolled_back", mode="dry_run")
    assert str(error.value) == "Missing 'mode', 'exit_code' and 'result_truncated': " + HINT


def test_creation_full_record_passes():
    assert creation.checked_run(full_dry_run(), "rolled_back", mode="dry_run")["added_count"] == 0


@pytest.mark.parametrize("change, text", [
    ({"decision": "committed"}, "'decision' is \"committed\", not \"rolled_back\""),
    ({"status": "error"}, "'status' is \"error\""),
    ({"exit_code": 1}, "'exit_code' is 1, not 0"),
    ({"result_truncated": True}, "'result_truncated' is true, not false"),
    ({"failures": [{"severity": "Error"}]}, "'failures' is not empty"),
    ({"error": "boom"}, "'error' is not empty"),
    ({"mode": "modify"}, "'mode' is \"modify\", not \"dry_run\""),
])
def test_creation_dry_run_that_did_not_roll_back_or_failed_still_blocks(change, text):
    with pytest.raises(ValueError) as error:
        creation.checked_run(dict(full_dry_run(), **change), "rolled_back", mode="dry_run")
    assert text in str(error.value)


def test_placement_names_missing_fields_and_still_blocks_a_committed_record():
    record = full_dry_run()
    del record["changes"]
    with pytest.raises(ValueError, match="Missing 'changes': save the get_run record"):
        placement.checked_run(record, "rolled_back")
    with pytest.raises(ValueError, match="'decision' is \"committed\", not \"rolled_back\""):
        placement.checked_run(dict(full_dry_run(), decision="committed"), "rolled_back")
    assert placement.checked_run(full_dry_run(), "rolled_back")["deleted_count"] == 0


# --- --run-id for the sheet scripts ---

def write_record(runs, folder, record):
    target = runs / folder
    target.mkdir(parents=True)
    (target / "response.json").write_text(json.dumps(record), encoding="utf-8")


@pytest.mark.parametrize("module", [creation, placement])
def test_run_id_reads_the_runtime_record_and_names_missing_fields(module, tmp_path, capsys):
    runs = tmp_path / "runs"
    write_record(runs, "20260101-120000-abc123def456", run_modify_shaped())
    write_record(runs, "20260101-120100-fresh0000000", dict(full_dry_run(), run_id="fresh0000000"))
    plan = tmp_path / "plan.json"
    plan.write_text("{}")
    code = module.main([str(plan), "--run-id", "abc123def456", "--fresh-run-id", "fresh0000000",
                        "--decision", "rolled_back", "--run-dir", str(runs)])
    assert code == 2
    error = capsys.readouterr().err
    if module is creation:
        assert "Missing 'mode', 'exit_code' and 'result_truncated'" in error
        assert "get_run record" in error


def test_run_id_unknown_or_with_a_file_for_the_same_record_blocks(tmp_path, capsys):
    runs = tmp_path / "runs"
    runs.mkdir()
    plan = tmp_path / "plan.json"
    plan.write_text("{}")
    assert creation.main([str(plan), "--run-id", "nosuchrun000", "--fresh-run-id", "x", "--decision",
                          "rolled_back", "--run-dir", str(runs)]) == 2
    assert "No run folder" in capsys.readouterr().err
    assert creation.main([str(plan), "--run", str(plan), "--run-id", "abc", "--fresh", str(plan),
                          "--decision", "rolled_back", "--run-dir", str(runs)]) == 2
    assert "not both" in capsys.readouterr().err
    assert creation.main([str(plan), "--run-dir", str(runs)]) == 2
    assert "--run-dir needs" in capsys.readouterr().err


def test_run_id_full_records_pass_end_to_end(sheet_host, tmp_path):
    doc, main, request = sheet_host
    baseline = json.loads(main(doc, {"request": request})["snapshot_json"])
    plan = creation.compute(baseline)
    receipt = json.loads(main(doc, {"mode": "apply", "plan": plan})["receipt_json"])
    dry_receipt = {**receipt, "created": [{"sheet_id": "700", "sheet_uid": "aa-700",
                                          "title_block_id": "701", "title_block_uid": "aa-701"}]}
    dry = runtime_record(dry_receipt, "receipt_json", added=("700", "701"))
    fresh = runtime_record(baseline, "snapshot_json")
    runs = tmp_path / "runs"
    write_record(runs, "20260101-120000-dry000000000", dict(dry, run_id="dry000000000"))
    write_record(runs, "20260101-120100-fresh0000000", dict(fresh, run_id="fresh0000000"))
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(creation.encode(plan))
    assert creation.main([str(plan_file), "--run-id", "dry000000000", "--fresh-run-id", "fresh0000000",
                          "--decision", "rolled_back", "--run-dir", str(runs)]) == 0


# --- the other scripts that read a dry-run record ---

def test_view_filter_transfer_names_missing_fields():
    with pytest.raises(ValueError, match="Missing 'mode', 'status'.*get_run record"):
        view_filter_transfer_preview.checked_record({"run_id": "0123456789ab"}, "dry_run")
    with pytest.raises(ValueError, match="'decision' is \"committed\", not \"rolled_back\""):
        view_filter_transfer_preview.checked_record(dict(full_dry_run(), decision="committed"), "dry_run")


def test_warning_repair_names_missing_fields():
    with pytest.raises(ValueError, match="Missing 'mode', 'status', 'decision' and 'result_truncated'.*get_run"):
        warning_repair_preview.check_runtime_receipt({}, {"run_id": "0123456789ab"}, "rolled_back")
    with pytest.raises(ValueError, match="'result_truncated' is true, not false"):
        warning_repair_preview.check_runtime_receipt({}, dict(full_dry_run(), result_truncated=True), "rolled_back")


def test_toposolid_record_names_missing_fields(tmp_path):
    path = tmp_path / "trial.json"
    path.write_text(json.dumps(run_modify_shaped()))
    with pytest.raises(ValueError, match="Missing 'mode', 'exit_code' and 'result_truncated'.*get_run"):
        verify_toposolid_alignment.load_record(path, "dry_run")
    path.write_text(json.dumps(dict(full_dry_run(), decision="committed")))
    with pytest.raises(ValueError, match="'decision' is \"committed\""):
        verify_toposolid_alignment.load_record(path, "dry_run")


def test_family_preview_names_missing_fields():
    with pytest.raises(ValueError, match="Missing 'mode' and 'decision'.*get_run"):
        family_preview_plan.verify_run({}, {"run_id": "0123456789ab"})
    with pytest.raises(ValueError, match="'decision' is \"committed\", not \"rolled_back\""):
        family_preview_plan.verify_run({}, dict(full_dry_run(), decision="committed"))


@pytest.mark.parametrize("change, text", [
    ({"decision": "committed"}, "'decision' is \"committed\", not \"rolled_back\""),
    ({"mode": "modify"}, "'mode' is \"modify\", not \"dry_run\""),
    ({"exit_code": 1}, "'exit_code' is 1, not 0"),
    ({"error": "boom"}, "'error' is not empty"),
    ({"result_truncated": True}, "'result_truncated' is true, not false"),
    ({"failures": [{"severity": "Error"}]}, "'failures' is not empty"),
])
def test_placement_dry_run_that_is_not_a_clean_rollback_blocks(change, text):
    with pytest.raises(ValueError) as error:
        placement.check_receipt_record({}, dict(full_dry_run(), **change), "rolled_back")
    assert text in str(error.value)


def test_placement_run_modify_shaped_dry_run_names_the_missing_fields():
    with pytest.raises(ValueError) as error:
        placement.check_receipt_record({}, run_modify_shaped(), "rolled_back")
    assert str(error.value) == "Missing 'mode', 'exit_code' and 'result_truncated': " + HINT


def test_placement_real_and_fresh_records_need_their_mode(monkeypatch):
    with pytest.raises(ValueError, match="'mode' is \"dry_run\", not \"modify\""):
        placement.check_receipt_record({}, dict(full_dry_run(), decision="committed", approval="user"),
                                       "committed")
    monkeypatch.setattr(placement, "check_receipt_record", lambda plan, record, outcome: {})
    with pytest.raises(ValueError, match="'mode' is \"dry_run\", not \"query\""):
        placement.verify_outcome({}, dict(full_dry_run(), run_id="a"), dict(full_dry_run(), run_id="b"),
                                 "rolled_back")
