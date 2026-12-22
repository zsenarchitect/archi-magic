# -*- coding: utf-8 -*-
"""Guard test: no step may post on a closed issue or pull request. Reads the real files."""

import os

HERE = os.path.dirname(os.path.abspath(__file__))
CORE = os.path.join(HERE, "..", "..", "..")


def _read(*parts):
    with open(os.path.join(CORE, *parts), encoding="utf-8") as fh:
        return fh.read()


def _post_step():
    text = _read("skills", "am-feedback", "SKILL.md")
    start = text.index("10. **Post.**")
    return text[start:text.index("11. **Do the follow-up.**", start)]


def test_post_step_reads_the_state_before_a_comment():
    step = _post_step()
    assert "Never comment on a closed issue" in step
    assert "gh issue view <number> --repo zsenarchitect/archi-magic --json state" in step
    assert "Comment only when the state is `OPEN`" in step


def test_scout_never_plans_a_comment_on_a_closed_issue():
    assert "Never plan a comment on a closed issue" in _read("agents", "am-feedback-scout.md")


def test_backlog_never_posts_on_a_closed_item():
    assert "Never post on a closed issue" in _read("skills", "am-backlog", "SKILL.md")
