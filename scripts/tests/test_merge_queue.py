"""Offline tests for the lock handling of scripts/merge-queue.sh (fake gh, no network).

Run: python -m pytest -q scripts/tests/test_merge_queue.py
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

import pytest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
SCRIPT = os.path.join(ROOT, "scripts", "merge-queue.sh")

# merge-queue.sh is a POSIX shell tool. On Windows, "bash" is usually the WSL
# launcher stub (no distro installed: it prints an install prompt and exits 1),
# and the lock/pid semantics under test are POSIX ones, so skip there; the
# Linux check job runs these tests.
pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("bash") is None,
    reason="merge-queue.sh needs a POSIX bash (not Windows/WSL stub)",
)


def fake_gh(tmp_path):
    """A gh stub: WRITE permission, every pull request is MERGED (so the run skips it)."""
    d = tmp_path / "bin"
    d.mkdir()
    gh = d / "gh"
    gh.write_text(
        '#!/usr/bin/env bash\n'
        'case "$1 $2" in\n'
        '  "repo view") echo WRITE ;;\n'
        '  "pr view") echo MERGED ;;\n'
        'esac\n', newline="\n")
    gh.chmod(0o755)
    return str(d)


def run(tmp_path, lock, *args, timeout=60):
    env = dict(os.environ, MERGE_QUEUE_LOCK=str(lock), MERGE_QUEUE_POLL="1",
               PATH=fake_gh(tmp_path) + os.pathsep + os.environ["PATH"])
    return subprocess.run(["bash", SCRIPT] + list(args), env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, universal_newlines=True, timeout=timeout)


def hold(lock):
    """Make a lock directory owned by a live process (its own shell pid); return the process."""
    p = subprocess.Popen(["bash", "-c", 'mkdir "$1" && echo $$ > "$1/pid"; exec sleep 30', "bash", str(lock)])
    for _ in range(100):
        if os.path.exists(os.path.join(str(lock), "pid")) and os.path.getsize(os.path.join(str(lock), "pid")) > 0:
            return p
        time.sleep(0.1)
    p.kill()
    raise AssertionError("lock holder did not start")


def test_help_lists_wait():
    p = subprocess.run(["bash", SCRIPT, "--help"], stdout=subprocess.PIPE, universal_newlines=True)
    assert p.returncode == 0
    assert "--wait" in p.stdout and "--wait-timeout" in p.stdout and "3600" in p.stdout


def test_bad_timeout_is_refused(tmp_path):
    r = run(tmp_path, tmp_path / "l.lock", "--wait", "--wait-timeout", "abc", "1")
    assert r.returncode == 2


def test_free_lock_runs(tmp_path):
    r = run(tmp_path, tmp_path / "l.lock", "1")
    assert r.returncode == 0 and "DONE" in r.stdout
    assert not (tmp_path / "l.lock").exists()


def test_active_lock_stops_without_wait(tmp_path):
    lock = tmp_path / "l.lock"
    p = hold(lock)
    try:
        r = run(tmp_path, lock, "1")
        assert r.returncode == 1 and "another merge-queue run is active" in r.stdout
    finally:
        p.kill()
        p.wait()


def test_stale_lock_is_removed(tmp_path):
    lock = tmp_path / "l.lock"
    p = hold(lock)
    p.kill()
    p.wait()
    r = run(tmp_path, lock, "--wait", "1")
    assert r.returncode == 0 and "removing stale lock" in r.stdout


def test_wait_times_out(tmp_path):
    lock = tmp_path / "l.lock"
    p = hold(lock)
    try:
        r = run(tmp_path, lock, "--wait", "--wait-timeout", "2", "1")
        assert r.returncode == 1
        assert r.stdout.count("waiting:") == 1 and "timeout after" in r.stdout
    finally:
        p.kill()
        p.wait()


def test_wait_takes_lock_when_released(tmp_path):
    lock = tmp_path / "l.lock"
    p = hold(lock)
    env = dict(os.environ, MERGE_QUEUE_LOCK=str(lock), MERGE_QUEUE_POLL="1",
               PATH=fake_gh(tmp_path) + os.pathsep + os.environ["PATH"])
    q = subprocess.Popen(["bash", SCRIPT, "--wait", "--wait-timeout", "30", "1"], env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
    time.sleep(2)
    p.kill()
    p.wait()
    out, _ = q.communicate(timeout=60)
    assert q.returncode == 0 and "waiting:" in out and "DONE" in out


# ---------------------------------------------------------------------------
# Comment check. A fake gh answers from files in $FAKE_GH_DIR. The files hold the
# text that the real gh prints AFTER its --jq filter, so these tests cover the shell
# logic (linked-issue regex, work start, digest-bound --ack, exit codes), not the
# jq filters. Each comment line is "<canonical JSON><tab><display line>", as the
# script's jq filters print it; a linked-issue line starts with "<created_at><tab>".
#   pr<N>.<fields>      output of: gh pr view N --json <fields> (commas become _)
#   api_<path>          output of: gh api <path> (slashes become _)
#   <file>.fail         the call exits with 1 (a failed GitHub read)
#   <file>.2            second answer for an api call, served after the call count
#                       passes <file>.switch_after (a comment that lands mid-run)
# An api call without --paginate gets only the first line, as one capped page
# would give, so a test with many comments fails when the script drops the flag.
# A file that does not exist prints nothing and succeeds.
# ---------------------------------------------------------------------------
FAKE_CHECK_GH = r'''#!/usr/bin/env bash
d=$FAKE_GH_DIR
if [ "$1 $2" = "repo view" ]; then echo WRITE; exit 0; fi
if [ "$1 $2" = "pr merge" ]; then echo "$3" >> "$d/merged.log"; exit 0; fi
if [ "$1 $2" = "pr view" ]; then
  key="pr$3."
  while [ $# -gt 0 ]; do [ "$1" = "--json" ] && key="$key$(printf '%s' "$2" | tr ',' '_')"; shift; done
elif [ "$1" = "api" ]; then
  key="api_$(printf '%s' "$2" | tr '/' '_')"
  paginate=0
  for a in "$@"; do [ "$a" = "--paginate" ] && paginate=1; done
  count=0
  [ -e "$d/count.$key" ] && count=$(cat "$d/count.$key")
  count=$((count + 1)); echo "$count" > "$d/count.$key"
  [ -e "$d/$key.fail" ] && exit 1
  file="$d/$key"
  if [ -e "$d/$key.2" ]; then
    after=1
    [ -e "$d/$key.switch_after" ] && after=$(cat "$d/$key.switch_after")
    [ "$count" -gt "$after" ] && file="$d/$key.2"
  fi
  [ -e "$file" ] || exit 0
  if [ "$paginate" -eq 1 ]; then cat "$file"; else head -n 1 "$file"; fi
  exit 0
else
  exit 0
fi
[ -e "$d/$key.fail" ] && exit 1
[ -e "$d/$key" ] && cat "$d/$key"
exit 0
'''

API = "api_repos_zsenarchitect_archi-magic_"


def canon(*fields):
    return json.dumps(list(fields), ensure_ascii=False, separators=(",", ":"))


def issue_comment(n, cid=101, author="alice", created="2026-01-11T00:00:00Z",
                  updated=None, body="hello"):
    return (canon("issue-comment", cid, author, created, updated or created, body)
            + "\t  PR #%d comment by %s at %s: %s\n" % (n, author, created, body[:140]))


def review(n, rid=201, author="bob", submitted="2026-01-11T00:00:00Z",
           state="COMMENTED", body="looks ok", commit="abc123"):
    return (canon("review", rid, author, submitted, state, body, commit)
            + "\t  PR #%d review %s by %s at %s: %s\n" % (n, state, author, submitted, body[:140]))


def line_comment(n, cid=301, author="carol", created="2026-01-11T00:00:00Z",
                 updated=None, body="nit", path="a/b.py", commit="def456"):
    return (canon("line-comment", cid, author, created, updated or created, body, path, commit)
            + "\t  PR #%d line comment by %s at %s on %s: %s\n" % (n, author, created, path, body[:140]))


def linked_comment(issue, cid=401, author="someone", created="2026-01-20T00:00:00Z",
                   updated=None, body="please read"):
    return (created + "\t" + canon("linked-issue-comment", issue, cid, author, created,
                                   updated or created, body)
            + "\t  issue #%d comment by %s at %s: %s\n" % (issue, author, created, body[:140]))


def digest_of(out, n):
    m = re.search(r"comment snapshot digest for #%d: ([0-9a-f]{64})" % n, out)
    assert m, out
    return m.group(1)


class Fake(object):
    def __init__(self, tmp_path):
        self.dir = tmp_path / "fake"
        self.dir.mkdir()
        bindir = tmp_path / "fakebin"
        bindir.mkdir()
        gh = bindir / "gh"
        gh.write_text(FAKE_CHECK_GH, newline="\n")
        gh.chmod(0o755)
        self.env = dict(os.environ, FAKE_GH_DIR=str(self.dir), MERGE_QUEUE_POLL="1",
                        MERGE_QUEUE_LOCK=str(tmp_path / "c.lock"),
                        PATH=str(bindir) + os.pathsep + os.environ["PATH"])

    def put(self, name, text=""):
        (self.dir / name).write_text(text, newline="\n")

    def pr(self, n, since=("2026-01-10T10:00:00Z",), body="", comments="", reviews="",
           lines="", issues=None):
        self.put("pr%s.createdAt_commits" % n, "\n".join(since) + "\n")
        self.put("pr%s.body" % n, body)
        self.put(API + "issues_%s_comments" % n, comments)
        self.put(API + "pulls_%s_reviews" % n, reviews)
        self.put(API + "pulls_%s_comments" % n, lines)
        for num, text in (issues or {}).items():
            self.put(API + "issues_%s_comments" % num, text)

    def switch(self, name, text, after):
        """Serve text for api file name once its call count passes after."""
        self.put(name + ".2", text)
        self.put(name + ".switch_after", "%d\n" % after)

    def mergeable(self, n, sha="a" * 40):
        self.put("pr%s.state" % n, "OPEN\n")
        self.put("pr%s.headRefOid" % n, sha + "\n")
        self.put("pr%s.mergeStateStatus" % n, "CLEAN\n")
        self.put("pr%s.headRefOid_statusCheckRollup" % n,
                 "%s SUCCESS,SUCCESS,SUCCESS\n" % sha)

    def merged(self):
        log = self.dir / "merged.log"
        return log.read_text() if log.exists() else ""

    def run(self, *args):
        return subprocess.run(["bash", SCRIPT] + list(args), env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, universal_newlines=True, timeout=60)


ISSUE_NEW = linked_comment(7, created="2026-01-20T00:00:00Z", body="please read")
ISSUE_OLD = linked_comment(7, cid=402, created="2026-01-01T00:00:00Z", body="old")


@pytest.mark.parametrize("body,expect", [
    ("Closes #1", "1"),
    ("fixes: #2", "2"),
    ("Refs #3", "3"),
    ("RESOLVED   #8\nand Fix: #9, Ref #3", "3 8 9"),
    ("see #4", "none"),
    ("issue #5", "none"),
    ("prefix #6 and Disclose #6", "none"),
])
def test_linked_issue_regex(tmp_path, body, expect):
    f = Fake(tmp_path)
    nums = [x for x in expect.split() if x != "none"] or [str(n) for n in range(1, 10)]
    f.pr(10, body=body, issues=dict((x, "") for x in nums))
    r = f.run("--check-only", "10")
    assert r.returncode == 0, r.stdout
    assert "linked issues (%s) since" % expect in r.stdout or "linked issues: %s)" % expect in r.stdout, r.stdout


def test_clean_pr_passes_and_prints_a_stable_digest(tmp_path):
    f = Fake(tmp_path)
    f.pr(1)
    f.pr(2)
    r = f.run("--check-only", "1")
    assert r.returncode == 0 and "no PR comments or reviews" in r.stdout
    # The empty snapshot still has a digest, it is stable, and it names its PR.
    assert digest_of(r.stdout, 1) == digest_of(f.run("--check-only", "1").stdout, 1)
    assert digest_of(r.stdout, 1) != digest_of(f.run("--check-only", "2").stdout, 2)


def test_pr_comment_review_and_line_comment_stop(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    f.pr(2, reviews=review(2, state="CHANGES_REQUESTED", body="fix"))
    f.pr(3, lines=line_comment(3))
    for n, who in (("1", "alice"), ("2", "bob"), ("3", "carol")):
        r = f.run("--check-only", n)
        assert r.returncode == 1 and who in r.stdout, r.stdout
        digest_of(r.stdout, int(n))


def test_linked_issue_comment_only_after_work_start(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, body="Closes #7", issues={"7": ISSUE_OLD + ISSUE_NEW})
    r = f.run("--check-only", "1")
    assert r.returncode == 1 and "please read" in r.stdout and ": old" not in r.stdout, r.stdout
    f.pr(2, body="Closes #7", issues={"7": ISSUE_OLD})
    assert f.run("--check-only", "2").returncode == 0


def test_work_start_is_the_earlier_time(tmp_path):
    f = Fake(tmp_path)
    # PR created 2026-01-10; first commit 2026-01-05. The issue comment of 2026-01-08
    # is before the PR creation but after the first commit, so it counts.
    comment = linked_comment(7, created="2026-01-08T00:00:00Z", body="between")
    f.pr(1, since=("2026-01-10T10:00:00Z", "2026-01-05T09:00:00Z", "2026-01-06T09:00:00Z"),
         body="Fixes #7", issues={"7": comment})
    r = f.run("--check-only", "1")
    assert r.returncode == 1 and "work started 2026-01-05T09:00:00Z" in r.stdout, r.stdout
    # A PR created before its commits: the creation time is the work start.
    f.pr(2, since=("2026-01-03T09:00:00Z", "2026-01-12T09:00:00Z"), body="Fixes #7", issues={"7": comment})
    r = f.run("--check-only", "2")
    assert r.returncode == 1 and "work started 2026-01-03T09:00:00Z" in r.stdout, r.stdout


def test_ack_digest_matches_only_that_snapshot(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    f.pr(2, comments=issue_comment(2))
    d1 = digest_of(f.run("--check-only", "1").stdout, 1)
    d2 = digest_of(f.run("--check-only", "2").stdout, 2)
    r = f.run("--ack", "1:" + d1, "--check-only", "1", "2")
    assert r.returncode == 1 and "--ack digest matches the snapshot of #1" in r.stdout, r.stdout
    assert f.run("--ack", "1:" + d1, "--ack", "2:" + d2, "--check-only", "1", "2").returncode == 0
    # A wrong digest, and the digest of another PR, do not skip the check.
    wrong = ("0" if d1[0] != "0" else "1") + d1[1:]
    r = f.run("--ack", "1:" + wrong, "--check-only", "1")
    assert r.returncode == 1 and "does not match" in r.stdout, r.stdout
    assert f.run("--ack", "2:" + d1, "--check-only", "2").returncode == 1


def test_ack_without_a_digest_no_longer_skips(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    for bad in ("1", "abc", "1:abc", "1:" + "a" * 63, "1:" + "g" * 64, ":"):
        r = f.run("--ack", bad, "--check-only", "1")
        assert r.returncode == 2, (bad, r.stdout)
    assert f.run("1", "--ack").returncode == 2
    d1 = digest_of(f.run("--check-only", "1").stdout, 1)
    assert f.run("--ack", "1:" + d1, "--ack", "1:" + "b" * 64,
                 "--check-only", "1").returncode == 2
    assert f.run("--ack", "1:" + d1, "--ack", "1:" + d1.upper(),
                 "--check-only", "1").returncode == 0


@pytest.mark.parametrize("broken", [
    "pr1.createdAt_commits",
    "pr1.body",
    API + "issues_1_comments",
    API + "pulls_1_reviews",
    API + "pulls_1_comments",
    API + "issues_7_comments",
])
def test_read_failure_is_exit_2_and_prints_no_digest(tmp_path, broken):
    f = Fake(tmp_path)
    f.pr(1, body="Closes #7", issues={"7": ""})
    f.put(broken + ".fail")
    r = f.run("--check-only", "1")
    assert r.returncode == 2 and "cannot read" in r.stdout, r.stdout
    assert "no PR comments" not in r.stdout
    assert not re.search(r"comment snapshot digest for #1: [0-9a-f]{64}", r.stdout), r.stdout


def test_bad_response_is_unverifiable_not_no_comments(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, reviews="this is not a canonical line\n")
    r = f.run("--check-only", "1")
    assert r.returncode == 2 and "bad response" in r.stdout, r.stdout
    assert "no PR comments" not in r.stdout


def test_check_only_exit_codes_and_any_state(tmp_path):
    f = Fake(tmp_path)
    f.pr(1)
    f.put("pr1.state", "MERGED\n")      # any state is checked
    assert f.run("--check-only", "1").returncode == 0
    f.pr(2, comments=issue_comment(2, body="hi"))
    assert f.run("--check-only", "1", "2").returncode == 1
    f.put("pr3.body.fail")
    assert f.run("--check-only", "2", "3").returncode == 2    # a read failure wins
    assert not (tmp_path / "c.lock").exists()                 # no lock was taken


def test_comments_stop_a_real_run_before_any_change(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    f.mergeable(1)
    r = f.run("1")
    assert r.returncode == 1 and "--ack 1:" + digest_of(r.stdout, 1) in r.stdout, r.stdout
    assert "update-branch" not in r.stdout and f.merged() == ""
    f.pr(2)
    f.mergeable(2)
    f.put(API + "pulls_2_reviews.fail")
    r = f.run("2")
    assert r.returncode == 1 and "could not read GitHub" in r.stdout, r.stdout
    assert f.merged() == ""


def test_dry_run_shows_the_check_and_digest(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    r = f.run("--dry-run", "1")
    assert r.returncode == 0 and "comment check on #1" in r.stdout and "alice" in r.stdout, r.stdout
    digest_of(r.stdout, 1)


def test_digest_does_not_depend_on_page_order(tmp_path):
    f = Fake(tmp_path)
    lines = [issue_comment(1, cid=100 + k, author="user%d" % k, body="c%d" % k)
             for k in range(3)]
    f.pr(1, comments="".join(lines))
    first = digest_of(f.run("--check-only", "1").stdout, 1)
    f.pr(1, comments="".join(reversed(lines)))
    assert digest_of(f.run("--check-only", "1").stdout, 1) == first


def test_digest_covers_the_full_body_and_old_linked_comments(tmp_path):
    f = Fake(tmp_path)
    # An edit past the 140-character display cut still changes the digest.
    f.pr(1, comments=issue_comment(1, body="x" * 200))
    first = digest_of(f.run("--check-only", "1").stdout, 1)
    f.pr(1, comments=issue_comment(1, body="x" * 199 + "y"))
    assert digest_of(f.run("--check-only", "1").stdout, 1) != first
    # An old linked-issue comment does not stop the check, but its edit changes
    # the digest, so a final snapshot with the edit does not match the first one.
    f.pr(2, body="Closes #7", issues={"7": ISSUE_OLD})
    r = f.run("--check-only", "2")
    assert r.returncode == 0, r.stdout
    edited = linked_comment(7, cid=402, created="2026-01-01T00:00:00Z",
                            updated="2026-01-21T00:00:00Z", body="old, edited")
    f.pr(2, body="Closes #7", issues={"7": edited})
    r2 = f.run("--check-only", "2")
    assert r2.returncode == 0 and digest_of(r2.stdout, 2) != digest_of(r.stdout, 2), r2.stdout


def test_more_comments_than_one_page_still_stop(tmp_path):
    f = Fake(tmp_path)
    many = "".join(issue_comment(1, cid=1000 + k, author="user%d" % k, body="c%d" % k)
                   for k in range(150))
    f.pr(1, comments=many)
    r = f.run("--check-only", "1")
    # The fake serves one line without --paginate, so the last comment in the
    # output proves the read was paginated REST, not one capped page.
    assert r.returncode == 1 and "user149" in r.stdout and "user0" in r.stdout, r.stdout[-2000:]
    f.pr(2, comments=issue_comment(2, cid=1000, author="user0", body="c0"))
    assert digest_of(r.stdout, 1) != digest_of(f.run("--check-only", "2").stdout, 2)


def acked_run(f, n=1):
    """Digest from --check-only, then a real run with that ack. The switch files
    use after=2: check-only reads once, the run preflight reads the same answer,
    the final read before the merge gets the second answer."""
    d = digest_of(f.run("--check-only", str(n)).stdout, n)
    return f.run("--ack", "%d:%s" % (n, d), str(n))


@pytest.mark.parametrize("second,marker", [
    (issue_comment(1) + issue_comment(1, cid=102, author="mallory", body="new one"), "mallory"),
    (issue_comment(1, updated="2026-01-22T00:00:00Z", body="hello, edited"), "edited"),
    ("", "changed after the first check"),
], ids=["added", "edited", "deleted"])
def test_comment_change_after_ack_stops_the_merge(tmp_path, second, marker):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    f.mergeable(1)
    f.switch(API + "issues_1_comments", second, after=2)
    r = acked_run(f)
    assert r.returncode == 1 and "changed after the first check" in r.stdout, r.stdout
    assert marker in r.stdout and f.merged() == "", r.stdout


def test_review_state_change_after_ack_stops_the_merge(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, reviews=review(1, state="COMMENTED"))
    f.mergeable(1)
    f.switch(API + "pulls_1_reviews", review(1, state="CHANGES_REQUESTED"), after=2)
    r = acked_run(f)
    assert r.returncode == 1 and "CHANGES_REQUESTED" in r.stdout, r.stdout
    assert "changed after the first check" in r.stdout and f.merged() == "", r.stdout


def test_new_comment_on_a_clean_pr_stops_the_merge(tmp_path):
    # No ack and an empty first snapshot: the final snapshot must still match it.
    f = Fake(tmp_path)
    f.pr(1)
    f.mergeable(1)
    f.switch(API + "issues_1_comments", issue_comment(1, author="mallory"), after=1)
    r = f.run("1")
    assert r.returncode == 1 and "changed after the first check" in r.stdout, r.stdout
    assert "mallory" in r.stdout and f.merged() == "", r.stdout


def test_matching_ack_and_clean_pr_merge(tmp_path):
    f = Fake(tmp_path)
    f.pr(1, comments=issue_comment(1))
    f.mergeable(1)
    r = acked_run(f)
    assert r.returncode == 0 and "final snapshot of #1 matches" in r.stdout, r.stdout
    assert "DONE" in r.stdout and f.merged() == "1\n", r.stdout
    f.pr(2)
    f.mergeable(2)
    r = f.run("2")
    assert r.returncode == 0 and f.merged() == "1\n2\n", r.stdout


def test_pr_discussion_is_read_via_paginated_rest():
    with open(SCRIPT) as fh:
        text = fh.read()
    for endpoint in ('issues/$n/comments', 'pulls/$n/reviews', 'pulls/$n/comments',
                     'issues/$i/comments'):
        assert endpoint in text, endpoint
    assert text.count("--paginate") >= 4
    assert "comments,reviews" not in text and "--json comments" not in text


def test_help_lists_comment_check():
    p = subprocess.run(["bash", SCRIPT, "--help"], stdout=subprocess.PIPE, universal_newlines=True)
    assert "--ack <pr>:<digest>" in p.stdout and "--check-only" in p.stdout
    assert "snapshot" in p.stdout
