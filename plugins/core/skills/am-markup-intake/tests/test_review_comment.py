import json
from pathlib import Path
import subprocess
import sys

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/review_comment.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, check=False)


def record(tmp_path, changes, claims=None):
    path = tmp_path / "record.json"
    if claims is None:
        claims = [{"id": "C1", "text": "Assembly F-1 is shown on sheet A-101",
                   "verdict": "disagrees", "evidence": ["spec says F-2"]}]
    path.write_text(json.dumps({"kind": "review-comment-record", "claims": claims,
                                "changes": changes}), encoding="utf-8")
    return path


def test_new_writes_empty_record_and_refuses_overwrite(tmp_path):
    path = tmp_path / "r.json"
    assert run("new", path).returncode == 0
    assert json.loads(path.read_text(encoding="utf-8"))["claims"] == []
    assert run("new", path).returncode == 1
    assert run("new", path, "--force").returncode == 0


def test_model_change_is_blocked_until_owner_is_confirmed(tmp_path):
    path = record(tmp_path, [{"id": "R1", "kind": "model", "claims": ["C1"], "text": "Mark extent"}])
    out = run("check", path)
    assert out.returncode == 0
    assert "R1: blocked: ask who owns the answer" in out.stdout
    data = json.loads(path.read_text(encoding="utf-8"))
    data["changes"][0]["owner"] = "Project A design lead"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert "owner not confirmed" in run("check", path).stdout
    data["changes"][0]["owner_confirmed"] = True
    path.write_text(json.dumps(data), encoding="utf-8")
    assert "R1: ready for am-safe-change" in run("check", path).stdout


def test_synced_and_pdf_changes_need_text_and_stay_text_only(tmp_path):
    path = record(tmp_path, [
        {"id": "R1", "kind": "synced-source", "text": "Add row F-1"},
        {"id": "R2", "kind": "pdf-image", "text": "Add row F-1", "text_for_owner": "Add F-1 to the index."}])
    out = run("check", path)
    assert out.returncode == 1
    assert "change R1: kind synced-source needs text_for_owner" in out.stdout
    assert "R2: text only: give it to the owner, do not edit" in out.stdout


def test_text_only_change_cannot_hold_added_ids(tmp_path):
    path = record(tmp_path, [{"id": "R1", "kind": "pdf-image", "text_for_owner": "x", "added_ids": ["5"]}])
    out = run("check", path)
    assert out.returncode == 1
    assert "must not have added ids" in out.stdout


def test_bad_kind_unknown_claim_and_missing_evidence(tmp_path):
    claims = [{"id": "C1", "text": "t", "verdict": "disagrees"}]
    path = record(tmp_path, [{"id": "R1", "kind": "sheet"}, {"id": "R2", "kind": "model", "claims": ["C9"]}], claims)
    out = run("check", path).stdout
    assert "needs evidence" in out
    assert "kind must be one of" in out
    assert "unknown claim C9" in out


def test_record_ids_then_takeback(tmp_path):
    path = record(tmp_path, [{"id": "R1", "kind": "model", "text": "Mark extent"}])
    assert run("takeback", path).returncode == 1
    assert run("record-ids", path, "--change", "R1", "--ids", 101, 102, "--run-id", "run-a").returncode == 0
    assert run("record-ids", path, "--change", "R1", "--ids", 102, 103).returncode == 0
    out = run("takeback", path)
    assert out.returncode == 0
    item = json.loads(out.stdout)["takeback"][0]
    assert item["ids"] == ["101", "102", "103"]
    assert item["run_ids"] == ["run-a"]


def test_record_ids_refuses_text_only_change_and_unknown_change(tmp_path):
    path = record(tmp_path, [{"id": "R1", "kind": "pdf-image", "text_for_owner": "x"}])
    assert run("record-ids", path, "--change", "R1", "--ids", 1).returncode == 1
    assert run("record-ids", path, "--change", "R7", "--ids", 1).returncode == 1


def test_missing_or_bad_file_exits_2(tmp_path):
    assert run("check", tmp_path / "none.json").returncode == 2
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    assert run("check", bad).returncode == 2
