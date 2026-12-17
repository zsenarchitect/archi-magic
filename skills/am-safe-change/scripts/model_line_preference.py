#!/usr/bin/env python3
"""Read or save the user's model-element versus model-line preference.

The setting lives in the per-user archi-magic settings file:
    %LOCALAPPDATA%\\archi-magic\\settings.json

The first relevant build asks the user what they expect. This script never
invents that answer: ``set`` accepts only ``--source user-answer`` and stores
the selected value with evidence and a change history. Later runs use ``get``
and do not ask again. The user can change the answer at any time with ``set``.

Commands:
    get   Print JSON. ``not_set`` means ask the user; ``set`` means use it.
    set   Save the user's answer and update the evidence history.
    path  Print the settings file path.

Exit 0 = done. Exit 1 = file or stored-setting problem. Exit 2 = bad input.
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


SETTING_KEY = "model_line_preference"
QUESTION_ID = "model_elements_vs_model_lines"
QUESTION = (
    "When Revit has an element class for a thing, what should archi-magic do?"
)
OPTIONS = (
    {
        "value": "elements_by_default",
        "label": "Build elements by default (Recommended)",
        "description": (
            "Use the element class. Keep a line only when no element class "
            "fits, and say why."
        ),
    },
    {
        "value": "ask_first",
        "label": "Ask first each time",
        "description": (
            "Ask before each relevant build chooses an element or a line."
        ),
    },
    {
        "value": "lines_when_faster",
        "label": "Allow lines when faster",
        "description": (
            "A model line may hold the thing when it is faster. The report "
            "still names each line and why it stayed."
        ),
    },
)
VALUES = tuple(option["value"] for option in OPTIONS)


class PreferenceError(Exception):
    """A settings file or stored preference problem."""


def default_settings_path(environ=None):
    """Return the per-user settings path, or None when it cannot be known."""
    environ = os.environ if environ is None else environ
    local_app_data = environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "archi-magic" / "settings.json"
    user_profile = environ.get("USERPROFILE")
    if user_profile:
        return (
            Path(user_profile)
            / "AppData"
            / "Local"
            / "archi-magic"
            / "settings.json"
        )
    xdg_config = environ.get("XDG_CONFIG_HOME")
    if xdg_config:
        return Path(xdg_config) / "archi-magic" / "settings.json"
    home = environ.get("HOME")
    if home:
        return Path(home) / ".config" / "archi-magic" / "settings.json"
    return None


def _parse_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        raise PreferenceError("recorded_at must be an ISO 8601 timestamp")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise PreferenceError(
            "recorded_at must be an ISO 8601 timestamp"
        ) from exc
    if parsed.tzinfo is None:
        raise PreferenceError("recorded_at must include a time zone")
    return parsed.astimezone(timezone.utc)


def _format_timestamp(value):
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load_settings(path):
    if not path.exists():
        return {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise PreferenceError(f"cannot read {path}: {exc}") from exc
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PreferenceError(
            f"cannot read {path}: invalid JSON ({exc}). "
            "Fix or back up the file, then try again."
        ) from exc
    if not isinstance(data, dict):
        raise PreferenceError(
            f"cannot read {path}: the top level is not a JSON object. "
            "Fix or back up the file, then try again."
        )
    return data


def _validate_evidence(evidence, expected_value=None):
    if not isinstance(evidence, dict):
        raise PreferenceError("stored preference evidence is missing")
    if evidence.get("source") != "user_answer":
        raise PreferenceError(
            "stored preference evidence does not prove a user answer"
        )
    if evidence.get("question_id") != QUESTION_ID:
        raise PreferenceError("stored preference evidence has a bad question_id")
    answer = evidence.get("answer")
    if answer not in VALUES:
        raise PreferenceError("stored preference evidence has a bad answer")
    if expected_value is not None and answer != expected_value:
        raise PreferenceError(
            "stored preference value does not match its evidence answer"
        )
    recorded_at = _parse_timestamp(evidence.get("recorded_at"))
    return {
        "source": "user_answer",
        "question_id": QUESTION_ID,
        "question": QUESTION,
        "answer": answer,
        "recorded_at": _format_timestamp(recorded_at),
        "recorded_by": "am-safe-change",
    }


def _validate_preference(preference):
    if not isinstance(preference, dict):
        raise PreferenceError("stored model_line_preference is not an object")
    value = preference.get("value")
    if value not in VALUES:
        raise PreferenceError("stored model_line_preference has a bad value")
    evidence = _validate_evidence(preference.get("evidence"), value)
    history = preference.get("history", [])
    if not isinstance(history, list):
        raise PreferenceError("stored preference history is not a list")
    clean_history = []
    for item in history:
        if not isinstance(item, dict):
            raise PreferenceError("stored preference history has a bad entry")
        previous = item.get("previous_value")
        if previous is not None and previous not in VALUES:
            raise PreferenceError(
                "stored preference history has a bad previous_value"
            )
        item_evidence = _validate_evidence(item.get("evidence"))
        clean_history.append(
            {
                "previous_value": previous,
                "value": item_evidence["answer"],
                "evidence": item_evidence,
            }
        )
    if clean_history and clean_history[-1]["value"] != value:
        raise PreferenceError(
            "stored preference history does not end at the current value"
        )
    return {"value": value, "evidence": evidence, "history": clean_history}


def get_preference(path):
    """Return the ask-first state for a settings file path."""
    settings = _load_settings(path)
    if SETTING_KEY not in settings:
        return {
            "status": "not_set",
            "action": "ask_user",
            "setting": SETTING_KEY,
            "question_id": QUESTION_ID,
            "question": QUESTION,
            "options": list(OPTIONS),
            "settings_file": str(path),
        }
    preference = _validate_preference(settings[SETTING_KEY])
    return {
        "status": "set",
        "action": "use_setting",
        "setting": SETTING_KEY,
        "value": preference["value"],
        "evidence": preference["evidence"],
        "history": preference["history"],
        "settings_file": str(path),
    }


def _save_settings(path, settings):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
    fd, temp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, path)
    except OSError as exc:
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise PreferenceError(f"cannot write {path}: {exc}") from exc


def set_preference(path, value, source, recorded_at=None):
    """Save a user answer, preserving other settings and prior evidence."""
    if value not in VALUES:
        raise PreferenceError(f"bad value {value!r}; use one of {', '.join(VALUES)}")
    if source != "user-answer":
        raise PreferenceError("source must be user-answer")
    when = (
        _parse_timestamp(recorded_at)
        if recorded_at is not None
        else datetime.now(timezone.utc)
    )
    settings = _load_settings(path)
    previous_value = None
    history = []
    if SETTING_KEY in settings:
        try:
            current = _validate_preference(settings[SETTING_KEY])
        except PreferenceError:
            # A fresh user answer may repair this one key. Other keys and a
            # malformed whole file stay protected by _load_settings above.
            current = None
        if current is not None:
            previous_value = current["value"]
            history = current["history"]

    evidence = {
        "source": "user_answer",
        "question_id": QUESTION_ID,
        "question": QUESTION,
        "answer": value,
        "recorded_at": _format_timestamp(when),
        "recorded_by": "am-safe-change",
    }
    history.append(
        {
            "previous_value": previous_value,
            "value": value,
            "evidence": evidence,
        }
    )
    settings[SETTING_KEY] = {
        "value": value,
        "evidence": evidence,
        "history": history,
    }
    _save_settings(path, settings)
    return get_preference(path)


def _resolve_path(settings_file):
    if settings_file:
        return Path(settings_file)
    path = default_settings_path()
    if path is None:
        raise PreferenceError(
            "no per-user settings path: LOCALAPPDATA and HOME are not set. "
            "Give --settings-file for a test."
        )
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read or save the model-element versus model-line preference."
    )
    parser.add_argument(
        "--settings-file",
        help="settings JSON file (default: per-user archi-magic settings)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("get", help="print the saved preference or ask state")
    set_parser = subparsers.add_parser("set", help="save the user's answer")
    set_parser.add_argument("--value", required=True, choices=VALUES)
    set_parser.add_argument(
        "--source",
        required=True,
        choices=("user-answer",),
        help="proof source; only a direct user answer is accepted",
    )
    set_parser.add_argument(
        "--recorded-at",
        help="ISO 8601 time with time zone (default: current UTC time)",
    )
    subparsers.add_parser("path", help="print the settings file path")
    args = parser.parse_args(argv)

    try:
        path = _resolve_path(args.settings_file)
        if args.command == "path":
            print(path)
            return 0
        if args.command == "get":
            result = get_preference(path)
        else:
            result = set_preference(
                path, args.value, args.source, args.recorded_at
            )
    except PreferenceError as exc:
        print(f"model_line_preference: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
