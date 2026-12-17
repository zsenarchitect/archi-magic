# -*- coding: ascii -*-
"""Doc guard: field facts backfilled from issue comments stay in the docs.

    python -m pytest -q plugins/revit/skills/am-issue-board/tests/test_skill_doc.py

Sources: #74 (a board note hidden in its own view), #72 (the trailing
paragraph break after TextNote.Create, and one Keep prompt per plan),
#94 (a capture is not proof against a cut-off section, and bold text
lost on notes a run did not edit).
"""
import io
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.join(HERE, "..")


def _read(name):
    with io.open(os.path.join(SKILL, name), encoding="utf-8") as f:
        return f.read()


SKILL_MD = _read("SKILL.md")
STANDARDS_MD = _read("standards-view.md")


@pytest.mark.parametrize("phrase", [
    # #74: hidden board note, visibility check, move order, new ids.
    "A board note can be hidden in its own view",
    "A view-scoped collector does not return the note",
    "Before you report a read, and before every write, check visibility",
    "`IsHidden(view)`",
    "Only then delete the originals, in the same transaction",
    "Find the board by view name plus first line, not only by element id",
    # #72: one plan is one Keep prompt without batch; trailing break.
    "12 changes need 12 dry runs and 12 Keep prompts",
    'After `TextNote.Create`, `GetPlainText()` returns `final_text + "\\r"`',
    'Allow one trailing `"\\r"` in each verify compare',
    "Compare the read-back `sha1` with `sha1_after`",
])
def test_skill_md_keeps_backfilled_facts(phrase):
    assert phrase in SKILL_MD


@pytest.mark.parametrize("phrase", [
    # #94: capture is not proof; format status in the snapshot.
    "Your own `capture_view`",
    "picture is not proof",
    "Bold text can change on notes that your run does not edit",
    'The format\n    status of those notes became "Mixed"',
    "Record the format status",
    '"format changed since last read"',
    # #94 items that were already in the recipe: keep them too.
    "Never reuse placement offsets from an earlier run",
    "Pilot one section first",
    "run a before/after word diff",
])
def test_standards_view_keeps_backfilled_facts(phrase):
    assert phrase in STANDARDS_MD
