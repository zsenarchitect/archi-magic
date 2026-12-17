"""Tests for scripts/show_viewer.py: preference evidence, one-step show, server reuse."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import show_viewer  # noqa: E402

DEMO = Path(__file__).resolve().parent.parent / "viewer" / "demo.json"


@pytest.fixture()
def settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setenv("AM_SETTINGS_PATH", str(path))
    return path


def test_pref_unset_then_set_keeps_evidence(settings):
    assert show_viewer.pref_get()["viewer_auto_show"] is None
    result = show_viewer.pref_set("auto", source="user-answer")
    assert result["viewer_auto_show"] == "auto"
    assert result["source"] == "user-answer"
    assert result["set_at"]
    # Other settings survive; the user can change the value any time.
    data = json.loads(settings.read_text(encoding="utf-8"))
    data["language"] = "en"
    settings.write_text(json.dumps(data), encoding="utf-8")
    show_viewer.pref_set("off")
    data = json.loads(settings.read_text(encoding="utf-8"))
    assert data["viewer_auto_show"] == "off"
    assert data["language"] == "en"


def test_pref_rejects_bad_value(settings):
    with pytest.raises(SystemExit):
        show_viewer.pref_set("sometimes")


def test_show_missing_json_fails_loud(tmp_path, settings):
    with pytest.raises(SystemExit, match="not found"):
        show_viewer.show(tmp_path / "nope.json", tmp_path)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_show_builds_serves_and_reuses(tmp_path, settings):
    show_viewer.pref_set("auto")
    first = show_viewer.show(DEMO, tmp_path, port=18765)
    assert first["url"] == "http://127.0.0.1:18765/model.viewer.html"
    assert first["server"] == "started"
    assert first["pref"] == "auto"
    assert Path(first["file"]).exists()
    assert (tmp_path / ".model-viewer-out" / "server.json").exists()
    second = show_viewer.show(DEMO, tmp_path, port=18765)
    assert second["server"] == "reused"
    assert second["url"] == first["url"]
    state = json.loads((tmp_path / ".model-viewer-out" / "server.json").read_text(encoding="utf-8"))
    if os.name != "nt":
        os.kill(state["pid"], 9)


def test_cli_pref_roundtrip(settings):
    env = dict(os.environ, AM_SETTINGS_PATH=str(settings))
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "show_viewer.py"), "pref", "set", "ask"],
        capture_output=True, text=True, env=env, check=True,
    )
    assert json.loads(out.stdout)["viewer_auto_show"] == "ask"
