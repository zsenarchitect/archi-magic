# -*- coding: utf-8 -*-
"""Team recipe library and proven fast-path manager (issue #179).

Saves, versions, runs, and manages reusable team recipes from successful
agent runs. A recipe earns 'proven' status after 3 clean runs (dry run
matched the preview, no new warnings, stale guard held) and drops back to
normal mode on any mismatch.

Store: the folder the user chooses. `set-dir <folder>` saves it as
`recipe_dir` in the per-user settings file
(%LOCALAPPDATA%\\archi-magic\\settings.json, or ARCHI_MAGIC_SETTINGS).
Point it at a shared team folder (repo or project folder) to share recipes.
With no setting, recipes go to %LOCALAPPDATA%\\archi-magic\\recipes, never
inside the installed skill folder (a plugin update can replace that).

Run: `run` loads a saved recipe in a new session with no edits. It checks
the inputs against the inputs schema and the stale guard hashes, then
writes a run plan (script file + recipe-run.json) for the am-safe-change
gate: preview, dry run, Keep/Discard. This script never changes a model.
After the gate, `record` writes the run result back to the recipe.

Compatible with Python 2.7 and 3.x (no f-strings, ASCII only).
"""

import json
import os
import sys

PROVEN_THRESHOLD = 3
SETTINGS_KEY = "recipe_dir"


def settings_path():
    """Per-user settings file, same rule as am-welcome language.ps1."""
    env = os.environ.get("ARCHI_MAGIC_SETTINGS")
    if env:
        return env
    base = os.environ.get("LOCALAPPDATA")
    if not base and os.environ.get("USERPROFILE"):
        base = os.path.join(os.environ["USERPROFILE"], "AppData", "Local")
    if not base:
        home = os.environ.get("HOME") or os.path.expanduser("~")
        return os.path.join(home, ".archi-magic", "settings.json")
    return os.path.join(base, "archi-magic", "settings.json")


def load_settings(path=None):
    path = path or settings_path()
    try:
        with open(path, "r") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_setting(key, value, path=None):
    """Set one key in the settings file. Other keys stay as they are."""
    path = path or settings_path()
    data = load_settings(path)
    data[key] = value
    folder = os.path.dirname(path)
    if folder and not os.path.exists(folder):
        os.makedirs(folder)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    return path


def default_recipes_dir():
    """Durable per-user folder, outside the installed skill folder."""
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return os.path.join(base, "archi-magic", "recipes")
    home = os.environ.get("USERPROFILE") or os.environ.get("HOME") \
        or os.path.expanduser("~")
    return os.path.join(home, ".archi-magic", "recipes")


def get_recipes_dir(base_dir=None, settings=None):
    """Recipe store folder: explicit dir, else the user's setting, else default."""
    if base_dir:
        target = base_dir
    else:
        if settings is None:
            settings = load_settings()
        target = settings.get(SETTINGS_KEY) or default_recipes_dir()
    if not os.path.exists(target):
        try:
            os.makedirs(target)
        except Exception:
            pass
    return target


def slugify(name):
    return "".join(c if (c.isalnum() or c in "-_") else "_"
                   for c in name.lower())


def bump_version(version):
    """1.0.0 -> 1.0.1. A bad version value restarts at 1.0.0."""
    try:
        parts = [int(p) for p in str(version).split(".")]
    except ValueError:
        return "1.0.0"
    while len(parts) < 3:
        parts.append(0)
    parts[2] += 1
    return ".".join(str(p) for p in parts[:3])


def save_recipe(recipes_dir, name, description, script_code, inputs_schema=None,
                tested_years=None, author="team", run_id=None,
                preview_format=None, stale_guard=None,
                dryrun_matched_preview=False):
    """Save or update a recipe file in the recipes directory.

    An update bumps the version. tested_years holds only the years the
    caller names (empty when none); an update keeps earlier years and adds
    new ones. A run id alone is not a clean run: the run counts only when
    dryrun_matched_preview is true, the proof the dry run matched.
    """
    if not os.path.exists(recipes_dir):
        try:
            os.makedirs(recipes_dir)
        except Exception:
            pass
    slug = slugify(name)
    filepath = os.path.join(recipes_dir, slug + ".recipe.json")

    existing = {}
    if os.path.exists(filepath):
        try:
            with open(filepath, "r") as f:
                existing = json.load(f)
        except Exception:
            existing = {}

    clean = bool(run_id) and bool(dryrun_matched_preview)
    runs_count = existing.get("runs_count", 0) + (1 if clean else 0)
    consecutive_clean = existing.get("consecutive_clean_runs", 0) \
        + (1 if clean else 0)
    is_proven = consecutive_clean >= PROVEN_THRESHOLD

    years = list(existing.get("tested_years") or [])
    for year in tested_years or []:
        if str(year) not in years:
            years.append(str(year))

    recipe = {
        "name": name,
        "slug": slug,
        "description": description,
        "author": author,
        "owner": author,
        "version": bump_version(existing["version"]) if existing else "1.0.0",
        "tested_years": years,
        "inputs_schema": inputs_schema if inputs_schema is not None
        else existing.get("inputs_schema", {}),
        "preview_format": preview_format if preview_format is not None
        else existing.get("preview_format", ""),
        "stale_guard": stale_guard if stale_guard is not None
        else existing.get("stale_guard", ""),
        "script": script_code,
        "last_run_id": run_id or existing.get("last_run_id"),
        "runs_count": runs_count,
        "consecutive_clean_runs": consecutive_clean,
        "proven": is_proven,
        "proven_threshold": PROVEN_THRESHOLD,
    }

    with open(filepath, "w") as f:
        json.dump(recipe, f, indent=2)
    return recipe, filepath


def load_recipe(recipe_filepath):
    with open(recipe_filepath, "r") as f:
        return json.load(f)


def find_recipe(recipes_dir, name_or_path):
    """A recipe file path, or a name/slug inside the store. None if absent."""
    if name_or_path and os.path.exists(name_or_path):
        return name_or_path
    candidate = os.path.join(recipes_dir, slugify(name_or_path or "")
                             + ".recipe.json")
    return candidate if os.path.exists(candidate) else None


def record_run(recipe_filepath, run_id, dryrun_matched_preview=True,
               warnings_differ=False, stale_guard_failed=False):
    """Record a run execution and update proven status."""
    recipe = load_recipe(recipe_filepath)

    recipe["runs_count"] = recipe.get("runs_count", 0) + 1
    recipe["last_run_id"] = run_id

    if dryrun_matched_preview and not warnings_differ \
            and not stale_guard_failed:
        recipe["consecutive_clean_runs"] = \
            recipe.get("consecutive_clean_runs", 0) + 1
        if recipe["consecutive_clean_runs"] >= PROVEN_THRESHOLD:
            recipe["proven"] = True
    else:
        recipe["consecutive_clean_runs"] = 0
        recipe["proven"] = False

    with open(recipe_filepath, "w") as f:
        json.dump(recipe, f, indent=2)
    return recipe


def evaluate_fast_path(recipe_data, baseline_hash=None, current_hash=None):
    """Determine whether a recipe may use the fast path (straight to dry-run)."""
    if baseline_hash is not None and current_hash is not None:
        if baseline_hash != current_hash:
            return False, "Model changed since the preview (stale guard failed)"
    if not recipe_data.get("proven"):
        return False, "Recipe is not yet proven (needs %d clean runs)" % \
            recipe_data.get("proven_threshold", PROVEN_THRESHOLD)
    return True, "Fast path approved: proven recipe with valid stale guard"


_TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float))
    and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}


def validate_inputs(inputs_schema, inputs):
    """Check inputs against the schema. Returns a list of problem strings.

    Two schema shapes: {"field": {"type": "string", "required": true}} or
    JSON-schema style {"required": [...], "properties": {"field": {...}}}.
    An empty schema accepts any inputs.
    """
    problems = []
    if not inputs_schema:
        return problems
    inputs = inputs or {}
    if "properties" in inputs_schema or "required" in inputs_schema:
        fields = inputs_schema.get("properties") or {}
        required = inputs_schema.get("required") or []
    else:
        fields = inputs_schema
        required = [k for k, v in fields.items()
                    if isinstance(v, dict) and v.get("required")]
    for field in required:
        if field not in inputs:
            problems.append("missing required input: %s" % field)
    for field, spec in fields.items():
        if field not in inputs or not isinstance(spec, dict):
            continue
        type_name = spec.get("type")
        check = _TYPE_CHECKS.get(type_name)
        if check and not check(inputs[field]):
            problems.append("input %s must be %s" % (field, type_name))
    return problems


def run_recipe(recipe_filepath, inputs=None, baseline_hash=None,
               current_hash=None, out_dir=None):
    """Prepare a saved recipe to run through the am-safe-change gate.

    Checks the stale guard and the inputs, then writes the script and a
    recipe-run.json plan into out_dir (default: beside the recipe). The
    agent runs the plan through preview, dry run and Keep/Discard, then
    records the result with record_run. Returns (plan, plan_path).
    Raises ValueError with the stop reason when a check fails.
    """
    recipe = load_recipe(recipe_filepath)
    if baseline_hash is not None and current_hash is not None \
            and baseline_hash != current_hash:
        raise ValueError("Model changed since the preview")
    problems = validate_inputs(recipe.get("inputs_schema"), inputs)
    if problems:
        raise ValueError("Bad recipe inputs: " + "; ".join(problems))

    fast_ok, fast_reason = evaluate_fast_path(recipe, baseline_hash,
                                              current_hash)
    out_dir = out_dir or os.path.dirname(os.path.abspath(recipe_filepath))
    if not os.path.exists(out_dir):
        os.makedirs(out_dir)
    script_path = os.path.join(out_dir, recipe.get("slug", "recipe") + ".py")
    with open(script_path, "w") as f:
        f.write(recipe.get("script", ""))

    plan = {
        "recipe": recipe.get("name"),
        "slug": recipe.get("slug"),
        "version": recipe.get("version"),
        "recipe_file": os.path.abspath(recipe_filepath),
        "script_file": os.path.abspath(script_path),
        "inputs": inputs or {},
        "inputs_schema": recipe.get("inputs_schema", {}),
        "preview_format": recipe.get("preview_format", ""),
        "stale_guard": recipe.get("stale_guard", ""),
        "tested_years": recipe.get("tested_years", []),
        "fast_path": fast_ok,
        "fast_path_reason": fast_reason,
        "gate": ["preview", "dry run", "Keep/Discard"],
        "record_after_gate": (
            "recipe_library.py record %s --run-id <id> "
            "--matched|--mismatch [--warnings-differ] [--stale-failed]"
            % os.path.abspath(recipe_filepath)),
    }
    plan_path = os.path.join(out_dir, "recipe-run.json")
    with open(plan_path, "w") as f:
        json.dump(plan, f, indent=2)
    return plan, plan_path


def list_recipes(recipes_dir, keyword=None):
    """List recipes with optional keyword search."""
    found = []
    if not os.path.exists(recipes_dir):
        return found
    for fname in sorted(os.listdir(recipes_dir)):
        if fname.endswith(".recipe.json"):
            fp = os.path.join(recipes_dir, fname)
            try:
                with open(fp, "r") as f:
                    r = json.load(f)
                    if keyword:
                        kw = keyword.lower()
                        match = (
                            kw in r.get("name", "").lower() or
                            kw in r.get("description", "").lower() or
                            kw in r.get("slug", "").lower()
                        )
                        if not match:
                            continue
                    found.append(r)
            except Exception:
                continue
    return found


def _opts(args):
    """--key value pairs and --flag switches from args[1:]."""
    opts = {}
    i = 1
    while i < len(args):
        arg = args[i]
        if arg.startswith("--") and i + 1 < len(args) \
                and not args[i + 1].startswith("--"):
            opts[arg[2:]] = args[i + 1]
            i += 2
        elif arg.startswith("--"):
            opts[arg[2:]] = True
            i += 1
        else:
            opts.setdefault("_pos", []).append(arg)
            i += 1
    return opts


def _json_opt(value):
    """A JSON string, or @path to a JSON file."""
    if value is None:
        return None
    if isinstance(value, str) and value.startswith("@"):
        with open(value[1:], "r") as f:
            return json.load(f)
    return json.loads(value)


USAGE = """Usage: recipe_library.py <command> [options]
  list [--keyword <text>] [--dir <folder>]
  save --name <name> --desc <text> --script <path> [--run-id <id> --matched]
       [--author <name>] [--years 2025,2026] [--inputs-schema <json|@file>]
       [--preview-format <text>] [--stale-guard <text>] [--dir <folder>]
  run <name|path> [--inputs <json|@file>] [--baseline-hash <h>]
       [--current-hash <h>] [--out <folder>] [--dir <folder>]
  record <name|path> --run-id <id> --matched|--mismatch
       [--warnings-differ] [--stale-failed]
       [--baseline-hash <h>] [--current-hash <h>] [--dir <folder>]
  check-fast-path <name|path> [--baseline-hash <h>] [--current-hash <h>]
  set-dir <folder>    save the shared team recipe folder in settings
  dir                 print the recipe folder in use"""


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0

    cmd = args[0]
    opts = _opts(args)
    recipes_dir = get_recipes_dir(opts.get("dir"))

    if cmd == "dir":
        print(recipes_dir)
        return 0

    if cmd == "set-dir":
        pos = opts.get("_pos") or []
        if not pos:
            print("Error: set-dir needs a folder path")
            return 1
        path = save_setting(SETTINGS_KEY, os.path.abspath(pos[0]))
        print("Recipe folder saved in %s: %s"
              % (path, os.path.abspath(pos[0])))
        return 0

    if cmd == "list":
        recipes = list_recipes(recipes_dir, opts.get("keyword"))
        print("Recipes in library (%d) in %s:" % (len(recipes), recipes_dir))
        for r in recipes:
            p_badge = "[PROVEN]" if r.get("proven") else "[STANDARD]"
            print("  - %-10s %-25s (v%s, %d runs) - %s" % (
                p_badge, r.get("name"), r.get("version"),
                r.get("runs_count", 0), r.get("description", "")))
        return 0

    if cmd == "save":
        script_code = ""
        script_path = opts.get("script")
        if script_path and os.path.exists(script_path):
            with open(script_path, "r") as f:
                script_code = f.read()
        years = None
        if opts.get("years"):
            years = [y.strip() for y in str(opts["years"]).split(",")
                     if y.strip()]
        try:
            schema = _json_opt(opts.get("inputs-schema"))
        except Exception as exc:
            print("Error: bad --inputs-schema: %s" % exc)
            return 1
        rec, fp = save_recipe(
            recipes_dir,
            opts.get("name", "Custom Recipe"),
            opts.get("desc", "Team recipe"),
            script_code,
            inputs_schema=schema,
            tested_years=years,
            author=opts.get("author", "team"),
            run_id=opts.get("run-id"),
            preview_format=opts.get("preview-format"),
            stale_guard=opts.get("stale-guard"),
            dryrun_matched_preview=bool(opts.get("matched")),
        )
        print("Saved recipe '%s' v%s to %s"
              % (rec["name"], rec["version"], fp))
        return 0

    if cmd in ("run", "record", "check-fast-path"):
        pos = opts.get("_pos") or []
        recipe_path = find_recipe(recipes_dir, pos[0]) if pos else None
        if not recipe_path:
            print("Error: recipe not found: %s" % (pos[0] if pos else ""))
            return 1
        baseline = opts.get("baseline-hash")
        current = opts.get("current-hash")

        if cmd == "check-fast-path":
            ok, reason = evaluate_fast_path(load_recipe(recipe_path),
                                            baseline, current)
            print("Fast path: %s (%s)"
                  % ("ALLOWED" if ok else "DENIED", reason))
            return 0 if ok else 2

        if cmd == "record":
            if not opts.get("run-id"):
                print("Error: record needs --run-id")
                return 1
            if not opts.get("matched") and not opts.get("mismatch"):
                print("Error: record needs --matched or --mismatch "
                      "(did the dry run match the preview?)")
                return 1
            stale = bool(opts.get("stale-failed")) or (
                baseline is not None and current is not None
                and baseline != current)
            rec = record_run(
                recipe_path, opts["run-id"],
                dryrun_matched_preview=bool(opts.get("matched")),
                warnings_differ=bool(opts.get("warnings-differ")),
                stale_guard_failed=stale)
            print("Recorded run %s: %d runs, %d clean in a row, proven=%s"
                  % (opts["run-id"], rec["runs_count"],
                     rec["consecutive_clean_runs"], rec["proven"]))
            return 0

        # run
        try:
            inputs = _json_opt(opts.get("inputs")) or {}
            plan, plan_path = run_recipe(recipe_path, inputs, baseline,
                                         current, opts.get("out"))
        except ValueError as exc:
            print("Stopped: %s" % exc)
            return 2
        print("Run plan: %s" % plan_path)
        print("Script: %s" % plan["script_file"])
        print("Gate: preview -> dry run -> Keep/Discard "
              "(fast path: %s)" % ("yes" if plan["fast_path"] else "no"))
        print("After the gate: %s" % plan["record_after_gate"])
        return 0

    print("Unknown command: %s" % cmd)
    print(USAGE)
    return 1


if __name__ == "__main__":
    sys.exit(main())
