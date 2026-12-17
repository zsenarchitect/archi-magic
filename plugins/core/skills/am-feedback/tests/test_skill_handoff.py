# -*- coding: utf-8 -*-
"""Guard test for the handoff note rule of SKILL.md step 11 (issue #483). Reads the real file."""

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..", "SKILL.md")


def _text():
    with open(SKILL, encoding="utf-8") as fh:
        return fh.read()


def _handoff():
    text = _text()
    start = text.index("**Handoff note before an archive**")
    end = text.index("The follow-up choice from step 1 is not approval", start)
    return text[start:end]


def test_note_path_is_the_one_the_issue_names():
    assert "docs/plans/<YYYY-MM-DD>-<slug>-handoff.md" in _handoff()


def test_each_left_work_kind_is_checked():
    block = _handoff()
    for word in ("not merged", "still open", "uncommitted or unpushed", "no fix"):
        assert word in block, word


def test_note_content_is_listed():
    block = _handoff()
    for word in ("issue links", "branch", "PR number", "what is done", "what is left", "next step"):
        assert word in block, word


def test_nothing_left_writes_no_note():
    block = _handoff()
    assert "no handoff needed" in block
    assert "write no note" in block


def test_remote_is_checked_before_archive():
    block = _handoff()
    assert "git ls-remote" in block
    assert block.index("git ls-remote") < block.index("Then archive")


def test_note_is_scanned_for_private_data():
    block = _handoff()
    assert "step 5" in block and "SCAN CLEAN" in block
    assert "client, project, office or person name" in block


def test_both_archive_follow_ups_run_the_check():
    text = _text()
    refs = [m.start() for m in re.finditer(r'see "Handoff note before an archive"', text)]
    assert len(refs) == 2
    # one reference sits in the fix-and-archive option, one in the archive-only option
    assert text.index("**Post, then fix, PR, merge, clean up and archive:**") < refs[0] < text.index("**Post, then archive:**") < refs[1]


def test_pr_route_for_feedback_without_write_access():
    text = _text()
    assert "## PR route: feedback as a document" in text
    for phrase in ("docs/feedback/<date>-<topic>.md",
                   "the task, what worked, gaps and friction, proposals, "
                   "done when",
                   "branch from `upstream/main`",
                   "needs no write access"):
        assert phrase in text, phrase
