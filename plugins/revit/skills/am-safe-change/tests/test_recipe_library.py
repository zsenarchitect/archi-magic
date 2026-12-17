# -*- coding: utf-8 -*-
"""Tests for recipe_library.py (issue #179: team recipe library and proven fast path).

Run:
    python -m pytest plugins/revit/skills/am-safe-change/tests/test_recipe_library.py
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
RECIPE_LIB_SCRIPT = os.path.join(HERE, "..", "scripts", "recipe_library.py")
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import recipe_library as rl


def test_save_and_list_recipes(tmp_path):
    recipes_dir = str(tmp_path / "recipes")
    rec, fp = rl.save_recipe(
        recipes_dir=recipes_dir,
        name="Repath Textures",
        description="Fix broken material asset paths",
        script_code="print('repath')",
        tested_years=["2025", "2026"],
        author="alice",
        run_id="run-101",
        dryrun_matched_preview=True,
    )

    assert os.path.exists(fp)
    assert rec["slug"] == "repath_textures"
    assert rec["runs_count"] == 1
    assert rec["proven"] is False  # Only 1 run, threshold is 3

    all_recipes = rl.list_recipes(recipes_dir)
    assert len(all_recipes) == 1
    assert all_recipes[0]["name"] == "Repath Textures"

    # Search keyword
    assert len(rl.list_recipes(recipes_dir, keyword="textures")) == 1
    assert len(rl.list_recipes(recipes_dir, keyword="sheets")) == 0


def test_earns_proven_after_three_clean_runs(tmp_path):
    recipes_dir = str(tmp_path / "recipes")
    rec, fp = rl.save_recipe(recipes_dir, "Renumber Sheets", "Safe sheet shift", "pass", run_id="run-1", dryrun_matched_preview=True)
    assert rec["proven"] is False

    # Run 2: clean
    rec2 = rl.record_run(fp, run_id="run-2", dryrun_matched_preview=True)
    assert rec2["consecutive_clean_runs"] == 2
    assert rec2["proven"] is False

    # Run 3: clean -> earns PROVEN
    rec3 = rl.record_run(fp, run_id="run-3", dryrun_matched_preview=True)
    assert rec3["consecutive_clean_runs"] == 3
    assert rec3["proven"] is True


def test_stale_guard_failure_stops_fast_path():
    proven_recipe = {
        "name": "Proven Task",
        "proven": True,
        "proven_threshold": 3,
    }

    # Clean stale guard: hashes match
    ok, msg = rl.evaluate_fast_path(proven_recipe, baseline_hash="abc", current_hash="abc")
    assert ok is True
    assert "Fast path approved" in msg

    # Broken stale guard: hashes differ
    ok_stale, msg_stale = rl.evaluate_fast_path(proven_recipe, baseline_hash="abc", current_hash="xyz")
    assert ok_stale is False
    assert "Model changed since the preview" in msg_stale


def test_regression_drops_proven_status(tmp_path):
    recipes_dir = str(tmp_path / "recipes")
    rec, fp = rl.save_recipe(recipes_dir, "Tested Task", "desc", "pass", run_id="run-1", dryrun_matched_preview=True)
    rl.record_run(fp, "run-2", dryrun_matched_preview=True)
    rec3 = rl.record_run(fp, "run-3", dryrun_matched_preview=True)
    assert rec3["proven"] is True

    # Run 4: dry-run did not match preview -> drops back to normal mode
    rec4 = rl.record_run(fp, "run-4", dryrun_matched_preview=False)
    assert rec4["proven"] is False
    assert rec4["consecutive_clean_runs"] == 0


def test_cli_execution(tmp_path):
    recipes_dir = str(tmp_path / "recipes")
    proc = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "save",
        "--name", "Fast Shift",
        "--desc", "Quick sheet renumber",
        "--run-id", "run-55",
        "--dir", recipes_dir,
    ], capture_output=True, text=True)
    assert proc.returncode == 0
    assert "Saved recipe 'Fast Shift'" in proc.stdout

    proc_list = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "list",
        "--dir", recipes_dir,
    ], capture_output=True, text=True)
    assert proc_list.returncode == 0
    assert "Fast Shift" in proc_list.stdout


def test_run_id_alone_is_not_a_clean_run(tmp_path):
    rec, _fp = rl.save_recipe(str(tmp_path), "Unproven Save", "d", "pass",
                              run_id="run-9")
    assert rec["runs_count"] == 0
    assert rec["consecutive_clean_runs"] == 0
    assert rec["last_run_id"] == "run-9"
    assert rec["tested_years"] == []  # no year named, none claimed


def test_update_bumps_version_and_keeps_years(tmp_path):
    d = str(tmp_path)
    rec, _ = rl.save_recipe(d, "Shift", "d", "pass", tested_years=["2025"])
    assert rec["version"] == "1.0.0"
    rec2, _ = rl.save_recipe(d, "Shift", "d2", "pass2")
    assert rec2["version"] == "1.0.1"
    assert rec2["tested_years"] == ["2025"]
    rec3, _ = rl.save_recipe(d, "Shift", "d3", "pass3",
                             tested_years=["2026"])
    assert rec3["version"] == "1.0.2"
    assert rec3["tested_years"] == ["2025", "2026"]


def test_store_dir_from_settings(tmp_path):
    shared = tmp_path / "team" / "recipes"
    assert rl.get_recipes_dir(settings={"recipe_dir": str(shared)}) == str(shared)
    assert shared.exists()
    # The default store is never inside the installed skill folder.
    assert "am-safe-change" not in rl.default_recipes_dir()


def test_set_dir_saves_choice_and_keeps_other_keys(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"language": "English"}))
    env = dict(os.environ, ARCHI_MAGIC_SETTINGS=str(settings))
    shared = str(tmp_path / "shared")
    proc = subprocess.run([sys.executable, RECIPE_LIB_SCRIPT, "set-dir", shared],
                          capture_output=True, text=True, env=env)
    assert proc.returncode == 0
    data = json.loads(settings.read_text())
    assert data["recipe_dir"] == shared
    assert data["language"] == "English"
    proc = subprocess.run([sys.executable, RECIPE_LIB_SCRIPT, "dir"],
                          capture_output=True, text=True, env=env)
    assert proc.stdout.strip() == shared


def test_saved_recipe_runs_in_new_session(tmp_path):
    """Acceptance: save, then a fresh process runs it with no edits."""
    recipes_dir = str(tmp_path / "recipes")
    script = tmp_path / "job.py"
    script.write_text("print(inputs['prefix'])\n")
    schema = {"prefix": {"type": "string", "required": True}}
    save = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "save", "--dir", recipes_dir,
        "--name", "Prefix Notes", "--desc", "Add a prefix",
        "--script", str(script), "--author", "alice", "--years", "2026",
        "--inputs-schema", json.dumps(schema),
        "--preview-format", "table of notes",
        "--stale-guard", "note count hash",
        "--run-id", "run-1", "--matched",
    ], capture_output=True, text=True)
    assert save.returncode == 0, save.stdout + save.stderr
    rec = rl.list_recipes(recipes_dir)[0]
    assert rec["author"] == "alice" and rec["owner"] == "alice"
    assert rec["tested_years"] == ["2026"]
    assert rec["preview_format"] == "table of notes"
    assert rec["stale_guard"] == "note count hash"
    assert rec["runs_count"] == 1

    out = tmp_path / "work"
    run = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "run", "Prefix Notes",
        "--dir", recipes_dir, "--out", str(out),
        "--inputs", json.dumps({"prefix": "NOTE: "}),
        "--baseline-hash", "abc", "--current-hash", "abc",
    ], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    plan = json.loads((out / "recipe-run.json").read_text())
    assert plan["gate"] == ["preview", "dry run", "Keep/Discard"]
    assert plan["inputs"] == {"prefix": "NOTE: "}
    assert (out / "prefix_notes.py").read_text() == "print(inputs['prefix'])\n"

    # Stale guard: the model changed since the preview.
    stale = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "run", "Prefix Notes",
        "--dir", recipes_dir, "--out", str(out),
        "--inputs", json.dumps({"prefix": "x"}),
        "--baseline-hash", "abc", "--current-hash", "xyz",
    ], capture_output=True, text=True)
    assert stale.returncode == 2
    assert "Model changed since the preview" in stale.stdout

    # Bad inputs stop the run before the gate.
    bad = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "run", "Prefix Notes",
        "--dir", recipes_dir, "--out", str(out), "--inputs", "{}",
    ], capture_output=True, text=True)
    assert bad.returncode == 2
    assert "missing required input: prefix" in bad.stdout


def test_record_and_check_fast_path_cli(tmp_path):
    recipes_dir = str(tmp_path / "recipes")
    _rec, fp = rl.save_recipe(recipes_dir, "Shift", "d", "pass",
                              run_id="run-1", dryrun_matched_preview=True)
    for run_id in ("run-2", "run-3"):
        proc = subprocess.run([
            sys.executable, RECIPE_LIB_SCRIPT, "record", fp,
            "--run-id", run_id, "--matched",
            "--baseline-hash", "abc", "--current-hash", "abc",
        ], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    assert rl.load_recipe(fp)["proven"] is True

    ok = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "check-fast-path", fp,
        "--baseline-hash", "abc", "--current-hash", "abc",
    ], capture_output=True, text=True)
    assert ok.returncode == 0 and "ALLOWED" in ok.stdout
    stale = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "check-fast-path", fp,
        "--baseline-hash", "abc", "--current-hash", "xyz",
    ], capture_output=True, text=True)
    assert stale.returncode == 2
    assert "Model changed since the preview" in stale.stdout

    # A mismatch record drops proven status.
    proc = subprocess.run([
        sys.executable, RECIPE_LIB_SCRIPT, "record", "Shift",
        "--dir", recipes_dir, "--run-id", "run-4", "--mismatch",
    ], capture_output=True, text=True)
    assert proc.returncode == 0
    assert rl.load_recipe(fp)["proven"] is False
