"""Tests for the first-run model-element versus model-line preference."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


SKILL_DIR = Path(__file__).parents[1]
SCRIPT = SKILL_DIR / "scripts" / "model_line_preference.py"
sys.path.insert(0, str(SKILL_DIR / "scripts"))

import model_line_preference as preference  # noqa: E402


def run_cli(settings_file, *args):
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--settings-file",
            str(settings_file),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_first_run_without_setting_asks_user(tmp_path):
    settings_file = tmp_path / "archi-magic" / "settings.json"

    result = preference.get_preference(settings_file)

    assert result["status"] == "not_set"
    assert result["action"] == "ask_user"
    assert result["question_id"] == "model_elements_vs_model_lines"
    assert [option["value"] for option in result["options"]] == [
        "elements_by_default",
        "ask_first",
        "lines_when_faster",
    ]
    assert not settings_file.exists()


def test_saved_user_answer_is_read_without_asking_and_preserves_keys(tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps({"language": "English", "orchestrator_mode": True}),
        encoding="utf-8",
    )

    saved = preference.set_preference(
        settings_file,
        "elements_by_default",
        "user-answer",
        "2026-12-17T19:35:00Z",
    )
    loaded = preference.get_preference(settings_file)
    stored = json.loads(settings_file.read_text(encoding="utf-8"))

    assert saved == loaded
    assert loaded["status"] == "set"
    assert loaded["action"] == "use_setting"
    assert loaded["value"] == "elements_by_default"
    assert loaded["evidence"] == {
        "source": "user_answer",
        "question_id": "model_elements_vs_model_lines",
        "question": (
            "When Revit has an element class for a thing, "
            "what should archi-magic do?"
        ),
        "answer": "elements_by_default",
        "recorded_at": "2026-12-17T19:35:00Z",
        "recorded_by": "am-safe-change",
    }
    assert stored["language"] == "English"
    assert stored["orchestrator_mode"] is True


def test_user_can_change_setting_and_history_keeps_evidence(tmp_path):
    settings_file = tmp_path / "settings.json"
    preference.set_preference(
        settings_file,
        "ask_first",
        "user-answer",
        "2026-12-17T19:35:00Z",
    )

    changed = preference.set_preference(
        settings_file,
        "lines_when_faster",
        "user-answer",
        "2026-12-18T09:00:00-05:00",
    )

    assert changed["value"] == "lines_when_faster"
    assert changed["evidence"]["recorded_at"] == "2026-12-18T14:00:00Z"
    assert [
        (item["previous_value"], item["value"], item["evidence"]["source"])
        for item in changed["history"]
    ] == [
        (None, "ask_first", "user_answer"),
        ("ask_first", "lines_when_faster", "user_answer"),
    ]


def test_agent_cannot_save_a_preference_without_user_answer_source(tmp_path):
    settings_file = tmp_path / "settings.json"

    with pytest.raises(preference.PreferenceError, match="user-answer"):
        preference.set_preference(
            settings_file, "elements_by_default", "agent-default"
        )

    assert not settings_file.exists()


def test_malformed_settings_file_is_not_overwritten(tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text("{not json", encoding="utf-8")

    with pytest.raises(preference.PreferenceError, match="invalid JSON"):
        preference.set_preference(
            settings_file, "ask_first", "user-answer"
        )

    assert settings_file.read_text(encoding="utf-8") == "{not json"


def test_stored_value_without_user_evidence_is_rejected(tmp_path):
    settings_file = tmp_path / "settings.json"
    settings_file.write_text(
        json.dumps({"model_line_preference": {"value": "ask_first"}}),
        encoding="utf-8",
    )

    with pytest.raises(preference.PreferenceError, match="evidence is missing"):
        preference.get_preference(settings_file)


def test_cli_first_run_then_saved_answer(tmp_path):
    settings_file = tmp_path / "settings.json"

    first = run_cli(settings_file, "get")
    assert first.returncode == 0, first.stderr
    assert json.loads(first.stdout)["action"] == "ask_user"

    saved = run_cli(
        settings_file,
        "set",
        "--value",
        "ask_first",
        "--source",
        "user-answer",
        "--recorded-at",
        "2026-12-17T19:35:00Z",
    )
    assert saved.returncode == 0, saved.stderr
    assert json.loads(saved.stdout)["action"] == "use_setting"

    later = run_cli(settings_file, "get")
    assert later.returncode == 0, later.stderr
    result = json.loads(later.stdout)
    assert result["value"] == "ask_first"
    assert "question" not in result
    assert "options" not in result


def test_skill_doc_names_first_ask_saved_evidence_and_change_path():
    skill = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")

    assert "model_line_preference.py get" in skill
    assert "first relevant build" in skill
    assert "--source user-answer" in skill
    assert "do not ask again" in skill
    assert "change the setting at any time" in skill
    assert "evidence" in skill
