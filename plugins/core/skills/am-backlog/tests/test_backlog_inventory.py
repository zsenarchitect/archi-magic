"""Tests for plugins/core/skills/am-backlog/scripts/backlog_inventory.py.

Run with pytest (as CI does) or with the standard library:
    python -m unittest discover -s tests -v
No network and no gh sign-in are needed: a fake runner answers gh api
calls from canned payloads.
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import backlog_inventory as inv


class FakeProc:
    def __init__(self, payload, returncode=0, stderr=""):
        self.stdout = payload if isinstance(payload, str) else json.dumps(payload)
        self.stderr = stderr
        self.returncode = returncode


def fake_runner(routes):
    """Return a subprocess.run stand-in keyed by the gh api path."""
    def run(argv, capture_output=True, text=True):
        assert argv[:2] == ["gh", "api"], argv
        path = argv[2].split("?")[0]
        if path not in routes:
            return FakeProc("", returncode=1, stderr="not found: " + path)
        return FakeProc(routes[path])
    return run


ISSUES_PAYLOAD = [
    {"number": 12, "title": "Add a widget", "comments": 3,
     "user": {"login": "alice"}, "updated_at": "2026-12-01T00:00:00Z",
     "labels": [{"name": "enhancement"}]},
    {"number": 9, "title": "Fix the panel", "comments": 0,
     "user": {"login": "bob"}, "updated_at": "2026-12-02T00:00:00Z",
     "labels": [], "pull_request": {"url": "https://example.com/pulls/9"}},
    {"number": 20, "title": "Old idea", "comments": 1,
     "user": {"login": "alice"}, "updated_at": "2026-11-01T00:00:00Z",
     "labels": []},
]


class SplitIssuesTest(unittest.TestCase):
    def test_splits_and_keeps_comment_counts(self):
        issues, pulls = inv.split_issues(ISSUES_PAYLOAD)
        self.assertEqual([i["number"] for i in issues], [12, 20])
        self.assertEqual([p["number"] for p in pulls], [9])
        self.assertEqual(issues[0]["comments"], 3)
        self.assertEqual(issues[0]["labels"], ["enhancement"])
        self.assertEqual(pulls[0]["author"], "bob")


class InventoryTest(unittest.TestCase):
    def routes(self):
        return {
            "repos/octo/demo": {"default_branch": "main"},
            "repos/octo/demo/commits/main": {"sha": "abcdef1234567"},
            "repos/octo/demo/issues": ISSUES_PAYLOAD,
            "repos/octo/demo/pulls/9/comments": [{"id": 1}, {"id": 2}],
            "repos/octo/demo/branches": [
                {"name": "main", "commit": {"sha": "abcdef1234567"}},
                {"name": "fix/panel", "commit": {"sha": "1234567abcdef"}},
                {"name": "old/done", "commit": {"sha": "7654321abcdef"}},
            ],
            "repos/octo/demo/compare/main...fix/panel":
                {"ahead_by": 2, "behind_by": 5},
            "repos/octo/demo/compare/main...old/done":
                {"ahead_by": 0, "behind_by": 40},
            "repos/octo/demo/pulls": [
                {"number": 9, "head": {"ref": "fix/panel"}},
            ],
        }

    def test_inventory_shape(self):
        data = inv.inventory("octo/demo", runner=fake_runner(self.routes()))
        self.assertEqual(data["main_tip"], "abcdef1")
        self.assertEqual(len(data["open_issues"]), 2)
        self.assertEqual(len(data["open_pull_requests"]), 1)
        self.assertEqual(data["open_pull_requests"][0]["review_comments"], 2)
        branches = {b["name"]: b for b in data["branches"]}
        self.assertTrue(branches["old/done"]["contained"])
        self.assertFalse(branches["fix/panel"]["contained"])
        self.assertEqual(branches["fix/panel"]["ahead"], 2)
        self.assertTrue(branches["fix/panel"]["open_pull_request"])
        self.assertFalse(branches["old/done"]["open_pull_request"])


class CommentsTest(unittest.TestCase):
    def test_issue_comments(self):
        routes = {
            "repos/octo/demo/issues/12": {
                "number": 12, "title": "Add a widget", "state": "open",
                "body": "Please add it."},
            "repos/octo/demo/issues/12/comments": [
                {"user": {"login": "bob"},
                 "created_at": "2026-12-03T00:00:00Z",
                 "body": "Done in #30."}],
        }
        data = inv.item_comments("octo/demo", 12, runner=fake_runner(routes))
        self.assertFalse(data["is_pull_request"])
        self.assertEqual(len(data["issue_comments"]), 1)
        self.assertEqual(data["issue_comments"][0]["body"], "Done in #30.")
        self.assertEqual(data["review_comments"], [])

    def test_pull_request_comments_and_reviews(self):
        routes = {
            "repos/octo/demo/issues/9": {
                "number": 9, "title": "Fix the panel", "state": "open",
                "body": "Fix.", "pull_request": {"url": "x"}},
            "repos/octo/demo/issues/9/comments": [],
            "repos/octo/demo/pulls/9/comments": [
                {"user": {"login": "alice"},
                 "created_at": "2026-12-03T00:00:00Z",
                 "path": "panel.py", "body": "Rename this."}],
            "repos/octo/demo/pulls/9/reviews": [
                {"user": {"login": "alice"},
                 "submitted_at": "2026-12-03T01:00:00Z",
                 "state": "CHANGES_REQUESTED", "body": "One fix left."}],
        }
        data = inv.item_comments("octo/demo", 9, runner=fake_runner(routes))
        self.assertTrue(data["is_pull_request"])
        self.assertEqual(data["review_comments"][0]["path"], "panel.py")
        self.assertEqual(data["reviews"][0]["state"], "CHANGES_REQUESTED")


class FailureTest(unittest.TestCase):
    def test_gh_failure_is_structured(self):
        runner = fake_runner({})
        with self.assertRaises(SystemExit) as caught:
            inv.gh_api("repos/octo/demo", runner)
        self.assertEqual(caught.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
