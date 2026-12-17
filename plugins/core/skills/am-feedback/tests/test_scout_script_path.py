# -*- coding: utf-8 -*-
"""Guard test for the scout script path rule (issue #286). Reads the real agent file.

The scout runs in the background, without asking the user. It must resolve
its scripts from the archi-magic plugin root. A Glob search across all
plugins would run a file that any other plugin or cache folder put at
that path.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.join(HERE, "..", "..", "..", "agents", "am-feedback-scout.md")


def _text():
    with open(AGENT, encoding="utf-8") as fh:
        return fh.read()


def test_skill_folder_comes_from_the_plugin_root():
    text = _text()
    assert "Resolve the skill folder from the archi-magic plugin root only" in text
    assert "<plugin root>\\agents\\" in text
    assert "<plugin root>\\skills\\am-feedback" in text
    assert "one folder up from `agents`" in text


def test_no_search_across_all_plugins():
    text = _text()
    assert "Glob `**/skills/am-feedback/scripts/transcript_digest.py`" not in text
    assert "Use the newest copy" not in text
    assert "Do not Glob across `%USERPROFILE%\\.claude\\plugins\\`" in text
    assert "do not run the newest copy that a search finds" in text


def test_safety_reason_is_stated():
    text = _text()
    assert "You run in the background, without asking the user" in text
    assert "any other plugin or cache folder put at that path" in text
    assert "The same rule covers the scan scripts in step 7" in text


def test_missing_script_fails_closed():
    text = _text()
    assert "do not search other plugins for a copy" in text
    assert "Use the Grep fallback below" in text
    assert "Report the draft as `NOT CLEAN`" in text


def test_scan_clean_gate_is_unchanged():
    text = _text()
    assert "Only `SCAN CLEAN` with exit code 0 is clean" in text
    assert "A scan that printed an error is not clean" in text
