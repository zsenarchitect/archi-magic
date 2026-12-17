#!/usr/bin/env python3
"""Read-only backlog inventory for a GitHub repository.

Lists the open issues, the open pull requests, and the branches.
Each issue and pull request carries its comment count, so the comments
rule of am-backlog starts from data: read the comments before you
judge an item. Each branch carries its ahead and behind counts
against the default branch.

Usage:
    python backlog_inventory.py [--repo OWNER/NAME] [--json]
    python backlog_inventory.py --comments NUMBER [--repo OWNER/NAME]

The script only reads. It calls the `gh` command and writes nothing.
"""
import argparse
import json
import subprocess
import sys


def fail(code, message, fix):
    """Print one structured error and exit. Shape matches the recipe errors."""
    error = {"code": code, "severity": "error", "message": message,
             "where": "backlog_inventory", "fix": fix}
    print(json.dumps(error), file=sys.stderr)
    raise SystemExit(2)


def gh_api(path, runner=None):
    """Call `gh api <path>` and return the parsed JSON. Read only."""
    run = runner or subprocess.run
    try:
        proc = run(["gh", "api", path], capture_output=True, text=True)
    except FileNotFoundError:
        fail("gh_missing", "The gh command is not installed.",
             "Install GitHub CLI, then run: gh auth login")
    if proc.returncode != 0:
        fail("gh_api_failed",
             "gh api %s failed: %s" % (path, proc.stderr.strip()[:300]),
             "Check `gh auth status` and the repository name.")
    try:
        return json.loads(proc.stdout)
    except ValueError:
        fail("gh_bad_json", "gh api %s did not return JSON." % path,
             "Run the command by hand and read its output.")


def gh_api_all(path, runner=None):
    """Fetch every page of a list endpoint (100 per page)."""
    items = []
    page = 1
    sep = "&" if "?" in path else "?"
    while True:
        batch = gh_api("%s%sper_page=100&page=%d" % (path, sep, page), runner)
        if not isinstance(batch, list):
            fail("gh_bad_shape", "gh api %s did not return a list." % path,
                 "Check the endpoint and the repository name.")
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def detect_repo(runner=None):
    """Return OWNER/NAME for the current folder, or fail with a fix."""
    run = runner or subprocess.run
    try:
        proc = run(["gh", "repo", "view", "--json", "nameWithOwner",
                    "--jq", ".nameWithOwner"], capture_output=True, text=True)
    except FileNotFoundError:
        fail("gh_missing", "The gh command is not installed.",
             "Install GitHub CLI, then run: gh auth login")
    name = proc.stdout.strip()
    if proc.returncode != 0 or "/" not in name:
        fail("repo_unknown", "Cannot tell which repository to read.",
             "Pass --repo OWNER/NAME, or run inside a clone.")
    return name


def split_issues(payload):
    """Split the issues endpoint payload into issues and pull requests.

    The endpoint returns both. A pull request carries a `pull_request`
    key. Each record keeps its comment count: comments first, then judge.
    """
    issues, pulls = [], []
    for item in payload:
        record = {
            "number": item["number"],
            "title": item.get("title", ""),
            "author": (item.get("user") or {}).get("login", ""),
            "comments": item.get("comments", 0),
            "updated_at": item.get("updated_at", ""),
            "labels": [label.get("name", "") for label in item.get("labels", [])],
        }
        if "pull_request" in item:
            pulls.append(record)
        else:
            issues.append(record)
    issues.sort(key=lambda r: r["number"])
    pulls.sort(key=lambda r: r["number"])
    return issues, pulls


def branch_records(payload, compare):
    """Build branch records. `compare(name)` returns (ahead, behind)."""
    records = []
    for branch in payload:
        name = branch["name"]
        ahead, behind = compare(name)
        records.append({
            "name": name,
            "sha": (branch.get("commit") or {}).get("sha", "")[:7],
            "ahead": ahead,
            "behind": behind,
            "contained": ahead == 0,
        })
    records.sort(key=lambda r: r["name"])
    return records


def inventory(repo, runner=None, compare_branches=True):
    """Read the full backlog inventory of one repository."""
    meta = gh_api("repos/%s" % repo, runner)
    default_branch = meta.get("default_branch", "main")
    tip = gh_api("repos/%s/commits/%s" % (repo, default_branch), runner)
    payload = gh_api_all("repos/%s/issues?state=open" % repo, runner)
    issues, pulls = split_issues(payload)
    # Review comments do not ride on the issues payload. Count them per
    # open pull request; there are usually few.
    for pull in pulls:
        review = gh_api_all(
            "repos/%s/pulls/%d/comments" % (repo, pull["number"]), runner)
        pull["review_comments"] = len(review)
    branches_payload = gh_api_all("repos/%s/branches" % repo, runner)

    def compare(name):
        if not compare_branches or name == default_branch:
            return 0, 0
        result = gh_api("repos/%s/compare/%s...%s" % (repo, default_branch, name),
                        runner)
        return result.get("ahead_by", 0), result.get("behind_by", 0)

    branches = branch_records(branches_payload, compare)
    open_heads = set()
    for pull in gh_api_all("repos/%s/pulls?state=open" % repo, runner):
        head = (pull.get("head") or {}).get("ref", "")
        if head:
            open_heads.add(head)
    for branch in branches:
        branch["open_pull_request"] = branch["name"] in open_heads
    return {
        "repo": repo,
        "default_branch": default_branch,
        "main_tip": tip.get("sha", "")[:7],
        "open_issues": issues,
        "open_pull_requests": pulls,
        "branches": branches,
    }


def item_comments(repo, number, runner=None):
    """Read every comment of one issue or pull request.

    Returns the body plus issue comments, and for a pull request also
    the review comments and the reviews. Read these before you set a
    disposition.
    """
    item = gh_api("repos/%s/issues/%d" % (repo, number), runner)
    result = {
        "number": number,
        "title": item.get("title", ""),
        "state": item.get("state", ""),
        "is_pull_request": "pull_request" in item,
        "body": item.get("body") or "",
        "issue_comments": [
            {"author": (c.get("user") or {}).get("login", ""),
             "created_at": c.get("created_at", ""),
             "body": c.get("body") or ""}
            for c in gh_api_all("repos/%s/issues/%d/comments" % (repo, number),
                                runner)
        ],
        "review_comments": [],
        "reviews": [],
    }
    if result["is_pull_request"]:
        result["review_comments"] = [
            {"author": (c.get("user") or {}).get("login", ""),
             "created_at": c.get("created_at", ""),
             "path": c.get("path", ""),
             "body": c.get("body") or ""}
            for c in gh_api_all("repos/%s/pulls/%d/comments" % (repo, number),
                                runner)
        ]
        result["reviews"] = [
            {"author": (r.get("user") or {}).get("login", ""),
             "submitted_at": r.get("submitted_at", ""),
             "state": r.get("state", ""),
             "body": r.get("body") or ""}
            for r in gh_api_all("repos/%s/pulls/%d/reviews" % (repo, number),
                                runner)
        ]
    return result


def print_inventory(data):
    print("%s  %s tip %s" % (data["repo"], data["default_branch"],
                              data["main_tip"]))
    print("Open issues: %d" % len(data["open_issues"]))
    for issue in data["open_issues"]:
        print("  #%d [%d comments] %s" % (issue["number"], issue["comments"],
                                          issue["title"]))
    print("Open pull requests: %d" % len(data["open_pull_requests"]))
    for pull in data["open_pull_requests"]:
        print("  #%d [%d comments, %d review comments] %s"
              % (pull["number"], pull["comments"],
                 pull.get("review_comments", 0), pull["title"]))
    contained = [b for b in data["branches"] if b["contained"]
                 and b["name"] != data["default_branch"]]
    print("Branches: %d (%d contained in %s, delete candidates)"
          % (len(data["branches"]), len(contained), data["default_branch"]))
    for branch in data["branches"]:
        if branch["name"] == data["default_branch"]:
            continue
        mark = "contained" if branch["contained"] else \
            "ahead %d, behind %d" % (branch["ahead"], branch["behind"])
        pr = ", open PR" if branch["open_pull_request"] else ""
        print("  %s (%s, %s%s)" % (branch["name"], branch["sha"], mark, pr))


def print_comments(data):
    kind = "pull request" if data["is_pull_request"] else "issue"
    print("#%d %s (%s, %s)" % (data["number"], data["title"], kind,
                               data["state"]))
    print("--- body ---")
    print(data["body"] or "(empty)")
    for comment in data["issue_comments"]:
        print("--- comment by %s at %s ---"
              % (comment["author"], comment["created_at"]))
        print(comment["body"])
    for comment in data["review_comments"]:
        print("--- review comment by %s on %s at %s ---"
              % (comment["author"], comment["path"], comment["created_at"]))
        print(comment["body"])
    for review in data["reviews"]:
        print("--- review by %s: %s at %s ---"
              % (review["author"], review["state"], review["submitted_at"]))
        print(review["body"] or "(no text)")
    total = (len(data["issue_comments"]) + len(data["review_comments"])
             + len(data["reviews"]))
    if total == 0:
        print("--- no comments ---")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Read-only backlog inventory: open issues, open pull "
                    "requests, branches, with comment counts.")
    parser.add_argument("--repo", help="OWNER/NAME (default: current clone)")
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--comments", type=int, metavar="NUMBER",
                        help="print the body and all comments of one item")
    parser.add_argument("--no-compare", action="store_true",
                        help="skip branch ahead/behind counts (faster)")
    args = parser.parse_args(argv)
    repo = args.repo or detect_repo()
    if args.comments is not None:
        data = item_comments(repo, args.comments)
        if args.json:
            print(json.dumps(data, indent=2))
        else:
            print_comments(data)
        return 0
    data = inventory(repo, compare_branches=not args.no_compare)
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print_inventory(data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
