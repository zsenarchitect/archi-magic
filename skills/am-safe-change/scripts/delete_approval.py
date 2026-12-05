"""Show every planned deletion and check the exact IDs from a Revit dry run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys


def element_id(value):
    if type(value) is int:
        value = str(value)
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        raise ValueError("Use a positive Revit ElementId for each deletion.")
    if int(value) > 2 ** 63 - 1:
        raise ValueError("A deletion ID exceeds the Revit ElementId range.")
    return value


def planned_deletions(preview):
    if preview.get("kind") != "change-preview":
        raise ValueError("Use the exact saved change preview.")
    rows = preview.get("deletions", [])
    if not isinstance(rows, list):
        raise ValueError("List each deleted element separately in deletions.")
    by_id = {}
    for row in rows:
        identifier = element_id(row["id"])
        if identifier in by_id:
            raise ValueError(f"Deletion {identifier} is listed more than once.")
        if any(not isinstance(row[key], str) or not row[key].strip() for key in ("category", "name")):
            raise ValueError(f"Name the category and exact element for deletion {identifier}.")
        by_id[identifier] = row
    return by_id


def delete_list(by_id):
    def display(value):
        return value if value.isprintable() else json.dumps(value, ensure_ascii=False)

    count = len(by_id)
    return "\n".join([f"Delete: {count} {'element' if count == 1 else 'elements'}", *(
        f"- ID {identifier} | {display(row['category'])} | {display(row['name'])}"
        for identifier, row in by_id.items()
    )])


# Fields that only the get_run record holds. The run_modify response lacks some of them.
REQUIRED_FIELDS = (
    "mode", "status", "decision", "run_id", "exit_code", "error", "result_truncated",
    "blocked", "failures", "dialogs", "warnings", "closed_documents", "unclosed_documents",
)
GET_RUN_HINT = "save the get_run record for this run_id, not the run_modify response."


def quoted_list(names):
    quoted = ["'" + name + "'" for name in names]
    if len(quoted) <= 2:
        return " and ".join(quoted)
    return ", ".join(quoted[:-1]) + " and " + quoted[-1]


def dry_run_problem(run):
    """Name each field that fails the dry-run check. Return None when none fails."""
    missing = [name for name in REQUIRED_FIELDS if name not in run]
    if missing:
        return f"Missing {quoted_list(missing)}: {GET_RUN_HINT}"
    wrong = []
    for name, expected in (("mode", "dry_run"), ("status", "ok"), ("decision", "rolled_back")):
        if run[name] != expected:
            wrong.append(f"'{name}' is {json.dumps(run[name])}, not {json.dumps(expected)}")
    exit_code = run["exit_code"]
    if type(exit_code) is not int or exit_code != 0:
        wrong.append(f"'exit_code' is {json.dumps(exit_code)}, not 0")
    if run["result_truncated"] is not False:
        wrong.append(f"'result_truncated' is {json.dumps(run['result_truncated'])}, not false")
    if run["error"] is not None:
        wrong.append("'error' is not null")
    for name in ("blocked", "failures", "dialogs", "warnings", "closed_documents", "unclosed_documents"):
        if run[name] != []:
            wrong.append(f"'{name}' is not an empty list")
    if run.get("approval") is not None:
        wrong.append("'approval' is set, so this is not a dry run that Revit rolled back")
    if not isinstance(run["run_id"], str) or not run["run_id"].strip():
        wrong.append("'run_id' is empty")
    if wrong:
        return "This is not a successful rolled-back dry run. " + "; ".join(wrong) + ". Run the dry run again."
    return None


def verify_dry_run(by_id, saved):
    run = saved.get("response", saved)
    problem = dry_run_problem(run)
    if problem:
        raise ValueError(problem)
    run_id = run.get("run_id")
    exit_code = run.get("exit_code")
    if (run.get("mode") != "dry_run" or run.get("status") != "ok" or run.get("decision") != "rolled_back"
            or not isinstance(run_id, str) or not run_id.strip() or type(exit_code) is not int or exit_code != 0
            or run.get("approval") is not None or run.get("result_truncated") is not False
            or "error" not in run or run["error"] is not None
            or any(run.get(field) != [] for field in (
                "blocked", "failures", "dialogs", "warnings", "closed_documents", "unclosed_documents"))):
        raise ValueError("Save the complete successful rolled-back Revit dry run.")
    changes = run["changes"]
    count = changes["deleted_count"]
    rows = changes["deleted"]
    if (not isinstance(rows, list) or type(count) is not int or count != len(rows)
            or changes.get("deleted_ids") or changes.get("other_documents")):
        raise ValueError("The dry run did not return one complete list of deleted elements in the reviewed model.")
    # pyRevit emits bare IDs for deleted elements. Saved evidence can also have named rows.
    actual = {element_id(row["id"] if isinstance(row, dict) else row) for row in rows}
    if len(actual) != count:
        raise ValueError("The dry run repeated a deletion ID.")
    if actual != by_id.keys():
        extra = ", ".join(sorted(actual - by_id.keys(), key=int)) or "none"
        missing = ", ".join(sorted(by_id.keys() - actual, key=int)) or "none"
        raise ValueError(f"The dry run differs from the reviewed delete list. Extra IDs: {extra}. Missing IDs: {missing}.")


def load(path):
    with open(path, encoding="utf-8-sig") as stream:
        return json.load(stream)


def default_run_dir():
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise ValueError("APPDATA is not set. Give --run-dir.")
    return Path(appdata) / "pyRevit" / "agent" / "runs"


def find_run_record(run_dir, run_id):
    """Find <run_dir>/<date>-<time>-<run_id>/response.json, the runtime's own record."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", run_id):
        raise ValueError("The run id has characters that are not allowed.")
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise ValueError(f"Run folder not found: {run_dir}")
    hits = [folder / "response.json" for folder in run_dir.iterdir()
            if folder.is_dir() and (folder.name == run_id or folder.name.endswith("-" + run_id))
            and (folder / "response.json").is_file()]
    if not hits:
        raise ValueError(f"No run folder with response.json for run id {run_id} in {run_dir}.")
    if len(hits) > 1:
        raise ValueError(f"{len(hits)} run folders match run id {run_id}. Use a longer run id or --dry-run.")
    return hits[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview")
    parser.add_argument("--dry-run")
    parser.add_argument("--run-id", help="Read the dry-run record from the runtime's run folder")
    parser.add_argument("--run-dir", help="Run folder for --run-id (default: %%APPDATA%%\pyRevit\agent\runs)")
    parser.add_argument("--approved-preview-sha256", help="SHA-256 printed when the user reviewed the preview")
    args = parser.parse_args()
    try:
        preview = Path(args.preview).read_bytes()
        digest = hashlib.sha256(preview).hexdigest()
        if args.run_id and args.dry_run:
            raise ValueError("Give --dry-run or --run-id, not both.")
        if args.run_dir and not args.run_id:
            raise ValueError("--run-dir needs --run-id.")
        dry_run_file = args.dry_run
        if args.run_id:
            dry_run_file = find_run_record(args.run_dir or default_run_dir(), args.run_id)
        if dry_run_file and not args.approved_preview_sha256:
            raise ValueError("Provide the preview SHA-256 recorded when the user approved the deletion list.")
        if args.approved_preview_sha256 is not None and args.approved_preview_sha256 != digest:
            raise ValueError("The preview differs from the approved file. Show the new preview and ask again.")
        rows = planned_deletions(json.loads(preview.decode("utf-8-sig")))
        if dry_run_file:
            verify_dry_run(rows, load(dry_run_file))
        print(delete_list(rows))
        print(f"Preview SHA-256: {digest}")
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        print(f"Delete approval blocked. {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
