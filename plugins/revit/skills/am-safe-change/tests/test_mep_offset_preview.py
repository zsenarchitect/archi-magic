import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

from decimal import Decimal

from mep_offset_preview import preview


def row(identifier="101", current="9.5", target="10", **extra):
    data = {"id": identifier, "uid": "uid-" + identifier, "category": "Ducts",
            "system": "SA-01", "current_offset_ft": Decimal(current),
            "target_offset_ft": Decimal(target)}
    data.update(extra)
    return data


def test_delta_table_is_review_only_with_no_write_steps():
    result = preview({"max_delta_ft": Decimal("1"), "rows": [row(), row("102", "10.25", "10")]})
    assert result["kind"] == "change-preview"
    assert result["recipe"] == "mep-offset-standardization"
    assert result["review_only"] is True and result["blocked"] is False
    assert result["steps"] == [] and result["ownership_ids"] == ["101", "102"]
    assert result["before"] == [["101", "SA-01", "9.5", None, None],
                                ["102", "SA-01", "10.25", None, None]]
    assert result["after"] == [["101", "SA-01", "9.5", "10", "0.5"],
                               ["102", "SA-01", "10.25", "10", "-0.25"]]


def test_oversize_delta_blocks_and_at_target_row_is_noted():
    result = preview({"max_delta_ft": Decimal("1"),
                      "rows": [row("101", "8", "10"), row("102", "10", "10")]})
    assert result["blocked"] is True and result["ownership_ids"] == []
    assert [(item["row"], item["blocking"]) for item in result["warnings"]] == [
        ("101", True), ("102", False),
    ]
    assert result["after"][0][-2:] == [None, None]


def test_all_at_target_blocks_with_no_change():
    result = preview({"max_delta_ft": Decimal("1"), "rows": [row("101", "10", "10")]})
    assert result["blocked"] is True
    assert result["warnings"][-1]["text"] == "No selected run needs an offset change."


@pytest.mark.parametrize("data", [
    {"max_delta_ft": Decimal("0"), "rows": [row()]},
    {"max_delta_ft": Decimal("1"), "rows": []},
    {"max_delta_ft": Decimal("1"), "rows": [row(), row()]},
    {"max_delta_ft": Decimal("1"), "rows": [row(category="Walls")]},
    {"max_delta_ft": Decimal("1"), "rows": [row(current_offset_ft="9.5")]},
    {"max_delta_ft": Decimal("1"), "rows": [row(id="0")]},
    {"rows": [row()]},
])
def test_invalid_input_is_refused(data):
    with pytest.raises(ValueError):
        preview(data)


def test_cli_exit_codes_and_input_digest(tmp_path):
    source = tmp_path / "offsets.json"
    script = os.path.join(HERE, "..", "scripts", "mep_offset_preview.py")
    good = {"max_delta_ft": 1, "rows": [
        {"id": "101", "uid": "uid-101", "category": "Pipes", "system": "CW-01",
         "current_offset_ft": 8.5, "target_offset_ft": 9}]}
    source.write_text(json.dumps(good))
    result = subprocess.run([sys.executable, script, str(source)],
                            capture_output=True, text=True)
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert len(payload["basis_sha256"]) == 64 and payload["steps"] == []

    good["rows"][0]["target_offset_ft"] = 12
    source.write_text(json.dumps(good))
    result = subprocess.run([sys.executable, script, str(source)],
                            capture_output=True, text=True)
    assert result.returncode == 1 and json.loads(result.stdout)["blocked"] is True

    source.write_text('{"max_delta_ft": 1, "max_delta_ft": 2, "rows": []}')
    result = subprocess.run([sys.executable, script, str(source)],
                            capture_output=True, text=True)
    assert result.returncode == 2 and result.stdout == ""
