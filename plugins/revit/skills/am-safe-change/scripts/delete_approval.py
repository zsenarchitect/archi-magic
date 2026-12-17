"""Show every planned deletion and check the exact IDs from a Revit dry run."""

import argparse
import hashlib
import json
from pathlib import Path
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
from run_record import GET_RUN_HINT, default_run_dir, find_run_record, quoted_list  # noqa: E402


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


def receipt_ids(data):
    """The full list of deleted IDs from a receipt file.

    The apply script writes the IDs that doc.Delete() returned. Accepted shapes:
    a bare list, or an object with "deleted_ids" or "deleted" (also under "result").
    """
    if isinstance(data, dict) and isinstance(data.get("result"), dict):
        data = data["result"]
    if isinstance(data, dict):
        for key in ("deleted_ids", "deleted"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise ValueError("The receipt has no 'deleted_ids' list.")
    if not isinstance(data, list):
        raise ValueError("The receipt must be a list of deleted IDs.")
    ids = [element_id(row["id"] if isinstance(row, dict) else row) for row in data]
    if len(set(ids)) != len(ids):
        raise ValueError("The receipt repeats a deletion ID.")
    return set(ids)


def check_receipt(by_id, receipt, count, listed):
    """Compare the receipt with the preview, the record count and the listed record IDs."""
    if len(receipt) != count:
        raise ValueError(f"The receipt has {len(receipt)} IDs, but the run record counts {count} deleted elements.")
    if listed - receipt:
        raise ValueError("The run record lists IDs that the receipt lacks: "
                         + ", ".join(sorted(listed - receipt, key=int)) + ".")
    if receipt != by_id.keys():
        extra = ", ".join(sorted(receipt - by_id.keys(), key=int)) or "none"
        missing = ", ".join(sorted(by_id.keys() - receipt, key=int)) or "none"
        raise ValueError(f"The receipt differs from the reviewed delete list. Extra IDs: {extra}. Missing IDs: {missing}.")


def verify_dry_run(by_id, saved, receipt=None):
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
    if isinstance(rows, list) and type(count) is int and 0 < len(rows) < count and not changes.get("other_documents"):
        # The runtime record keeps at most 50 IDs (issue #443). A receipt carries the full list.
        if receipt is None:
            raise ValueError(
                f"The run record lists {len(rows)} of {count} deleted ids. The record cannot prove the full list. "
                "Split the deletion into batches of 50 or fewer, or pass --receipt <file> with the full id list "
                "that the apply script wrote.")
        listed = {element_id(row["id"] if isinstance(row, dict) else row) for row in rows}
        check_receipt(by_id, receipt, count, listed)
        return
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("preview")
    parser.add_argument("--dry-run")
    parser.add_argument("--run-id", help="Read the dry-run record from the runtime's run folder")
    parser.add_argument("--run-dir", help=r"Run folder for --run-id (default: %%APPDATA%%\pyRevit\agent\runs)")
    parser.add_argument("--receipt", help="JSON file with the full list of deleted IDs from the apply script "
                        "(needed when the run record lists fewer IDs than it counts)")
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
            receipt = receipt_ids(load(args.receipt)) if args.receipt else None
            verify_dry_run(rows, load(dry_run_file), receipt)
        elif args.receipt:
            raise ValueError("--receipt needs --dry-run or --run-id.")
        print(delete_list(rows))
        print(f"Preview SHA-256: {digest}")
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        print(f"Delete approval blocked. {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
