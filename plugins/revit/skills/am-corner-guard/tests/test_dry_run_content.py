# -*- coding: utf-8 -*-
"""Dry-run content wiring (issue #256).

The placement script runs only inside Revit, so these tests check the wiring
in the script and in SKILL.md: the script collects the content of the new
guards and tags inside its transaction, and the skill tells the agent to set
the workspace and to run the content check on the dry run. The checks
themselves live in am-safe-change and have their own tests there.
"""
import io
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "place-corner-guards.py")
SKILL_MD = os.path.join(HERE, "..", "SKILL.md")


def _read(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def test_script_compiles():
    compile(_read(SCRIPT), SCRIPT, "exec")


def test_script_collects_content_inside_the_transaction():
    src = _read(SCRIPT)
    assert "import dry_run_content" in src
    collect = src.index("dry_run_content.collect(")
    # The new guards are the elements, the new tags go in as tag_ids, and the
    # read happens before the transaction commits.
    assert "tag_ids=tag_ids" in src
    assert '"content": content' in src
    assert collect < src.index("t.Commit()")
    # The import comes before the transaction starts, so a wrong workspace
    # fails before the script changes the model.
    assert src.index("import dry_run_content") < src.index('DB.Transaction(doc, "Corner guards and tags")')


def test_skill_doc_sets_workspace_and_runs_the_content_check():
    text = _read(SKILL_MD)
    assert "dry_run_content" in text
    assert "dry_run_checks.py content" in text
    assert "`workspace` to the absolute path of the `am-safe-change` skill's `scripts` folder" in text
