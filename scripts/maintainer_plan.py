#!/usr/bin/env python3
"""Maintainer planning helper: merge plan, work batches, issue status.

CPython 3.9+, standard library only. Calls `git` (2.38 or newer, for
`git merge-tree --write-tree`) and `gh`. Output is ASCII. Nothing is pushed,
merged, closed or commented; the working tree is never changed.

Usage:
  python scripts/maintainer_plan.py [--repo OWNER/NAME] [--json] <command> ...

  merge-plan [PR ...] [--keep-order] [--remote NAME] [--base REF]
      Simulate merging the PRs one after another onto the base branch
      (default: <remote>/main) with `git merge-tree --write-tree`. Reports
      per PR: clean, conflicts (files) or conflicts only after PR X. Proposes
      an order that merges the most PRs without conflicts (greedy: clean PRs
      first, smallest file sets first; --keep-order keeps the given order and
      only drops PRs that conflict). Lists file overlaps and PRs that touch
      shared files. Prints the scripts/merge-queue.sh command for the order.
      Default PRs: every open PR.

  batches --files FILE.json [--with-open-prs] [--max 5]
      FILE.json is {"group": ["glob", ...]}. Prints batches of at most --max
      groups with no file overlap inside a batch. A group that touches a
      shared file gets its own batch. Use it before starting parallel fix
      agents. Overlap of two globs is judged conservatively.

  issue-status
      Complements plugins/core/skills/am-backlog/scripts/backlog_inventory.py (lists
      issues, PRs and branches with comment counts; read comments with its
      --comments NUMBER). This command adds the link between issues and PR
      states, and shows the issue comment count too.
      Open issues with the PRs that reference them (Closes/Fixes/Resolves or
      Refs) and the PR states. Flags: closes PR open (closes on merge), all
      referenced PRs merged but the issue is open, only Refs PRs and all
      merged (candidate to close or comment).

Environment: REPO (default zsenarchitect/archi-magic).
Exit codes: 0 done, 1 a command failed, 2 bad input.
"""
import argparse
import fnmatch
import itertools
import json
import os
import re
import subprocess
import sys

DEFAULT_REPO = "zsenarchitect/archi-magic"

# Files that more than one PR or script writes. Also add every Source and Copy
# of scripts/lib/shared-files.ps1 (read at run time by shared_files()).
SHARED_FILES = [
    "README.md",
    "CONTRIBUTING.md",
    "CLAUDE.md",
    "HOUSE-RULES.md",
    "hooks/session-rules.md",
    "plugins/revit/skills/am-revit-api-docs/SKILL.md",
]


class ToolError(Exception):
    pass


def ascii_text(text):
    return str(text).encode("ascii", "replace").decode("ascii")


def run(cmd, cwd=None, check=True):
    """Run a command; return (returncode, stdout, stderr) as text."""
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", "maintainer-plan")
    env.setdefault("GIT_AUTHOR_EMAIL", "maintainer-plan@example.invalid")
    env.setdefault("GIT_COMMITTER_NAME", "maintainer-plan")
    env.setdefault("GIT_COMMITTER_EMAIL", "maintainer-plan@example.invalid")
    try:
        p = subprocess.run(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE)
    except OSError as e:
        raise ToolError("cannot run %s: %s" % (cmd[0], e))
    out = p.stdout.decode("utf-8", "replace")
    err = p.stderr.decode("utf-8", "replace")
    if check and p.returncode != 0:
        raise ToolError("%s failed (exit %d): %s" % (" ".join(cmd[:3]), p.returncode, err.strip()))
    return p.returncode, out, err


def gh_json(args):
    _, out, _ = run(["gh"] + args)
    return json.loads(out)


# ---------------------------------------------------------------- shared files

def shared_files(root=None):
    """SHARED_FILES plus the paths in scripts/lib/shared-files.ps1 (Source and Copy)."""
    found = set(SHARED_FILES)
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(root, "scripts", "lib", "shared-files.ps1")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return sorted(found)
    for m in re.finditer(r"(?:Source|Copy)\s*=\s*'([^']+)'", text):
        found.add(m.group(1))
    return sorted(found)


# ----------------------------------------------------------------- merge plan

def merge_tree(cwd, left, right):
    """Merge two commits in memory. Return (clean, tree_or_None, conflict_files)."""
    rc, out, err = run(["git", "merge-tree", "--write-tree", "--name-only", "--no-messages",
                        left, right], cwd=cwd, check=False)
    lines = out.replace("\r", "").split("\n")
    if rc == 0:
        return True, lines[0].strip(), []
    if rc == 1:
        files = []
        for ln in lines[1:]:
            if not ln.strip():
                break
            files.append(ln.strip())
        return False, None, sorted(set(files))
    raise ToolError("git merge-tree failed (exit %d): %s" % (rc, err.strip()))


def merge_commit(cwd, tree, left, right):
    """Create (only an object, no ref) a merge commit of tree with parents left, right."""
    _, out, _ = run(["git", "commit-tree", tree, "-p", left, "-p", right,
                     "-m", "maintainer_plan simulated merge"], cwd=cwd)
    return out.strip()


def try_merge(cwd, cur, pr):
    """Merge pr["sha"] onto commit cur. Return (clean, new_commit, files)."""
    ok, tree, files = merge_tree(cwd, cur, pr["sha"])
    if not ok:
        return False, cur, files
    return True, merge_commit(cwd, tree, cur, pr["sha"]), []


def plan_merges(prs, base, cwd, keep_order=False):
    """Simulate merges. prs: [{number, sha, files}]. base: commit-ish.

    Returns a dict: alone, blockers, order, skipped, overlaps.
    """
    by_num = {p["number"]: p for p in prs}
    _, base_sha, _ = run(["git", "rev-parse", "--verify", base + "^{commit}"], cwd=cwd)
    base_sha = base_sha.strip()

    alone = {}
    for p in prs:
        ok, _, files = merge_tree(cwd, base_sha, p["sha"])
        alone[p["number"]] = {"clean": ok, "conflicts": files}

    # blockers[a] = PRs b such that a is clean alone but conflicts once b is merged first
    blockers = {}
    for a in prs:
        blockers[a["number"]] = []
        if not alone[a["number"]]["clean"]:
            continue
        for b in prs:
            if a["number"] == b["number"] or not alone[b["number"]]["clean"]:
                continue
            okb, cb, _ = try_merge(cwd, base_sha, b)
            if not okb:
                continue
            oka, _, files = try_merge(cwd, cb, a)
            if not oka:
                blockers[a["number"]].append({"after": b["number"], "files": files})

    order, skipped = [], []
    cur = base_sha
    if keep_order:
        for p in prs:
            ok, new, files = try_merge(cwd, cur, p)
            if ok:
                cur = new
                order.append(p["number"])
            else:
                skipped.append({"number": p["number"], "files": files})
    else:
        remaining = list(prs)
        while remaining:
            cands = []
            for p in remaining:
                ok, new, _ = try_merge(cwd, cur, p)
                if ok:
                    cands.append((len(p["files"]), p["number"], new))
            if not cands:
                break
            cands.sort()
            _, num, cur = cands[0]
            order.append(num)
            remaining = [p for p in remaining if p["number"] != num]
        for p in remaining:
            _, _, files = try_merge(cwd, cur, p)
            skipped.append({"number": p["number"], "files": files})

    overlaps = []
    for a, b in itertools.combinations(prs, 2):
        common = sorted(set(a["files"]) & set(b["files"]))
        if common:
            overlaps.append({"a": a["number"], "b": b["number"], "files": common})
    return {"base": base_sha, "alone": alone, "blockers": blockers, "order": order,
            "skipped": skipped, "overlaps": overlaps, "by_num": sorted(by_num)}


def shared_hits(files, shared):
    return sorted(set(files) & set(shared))


def merge_queue_command(order, prs, repo):
    sha = {p["number"]: p["sha"] for p in prs}
    prefix = "" if repo == DEFAULT_REPO else "REPO=%s " % repo
    return prefix + "scripts/merge-queue.sh " + " ".join("%d:%s" % (n, sha[n][:12]) for n in order)


def find_remote(repo, cwd=None):
    _, out, _ = run(["git", "remote", "-v"], cwd=cwd, check=False)
    for ln in out.splitlines():
        parts = ln.split()
        if len(parts) >= 2 and repo.lower() in parts[1].lower().replace(".git", ""):
            return parts[0]
    return "origin"


def cmd_merge_plan(args, repo):
    remote = args.remote or find_remote(repo)
    if args.prs:
        nums = [int(x) for x in args.prs]
    else:
        nums = sorted(p["number"] for p in gh_json(["pr", "list", "--repo", repo, "--state", "open",
                                                    "--limit", "200", "--json", "number"]))
    if not nums:
        print("No pull requests to plan.")
        return 0
    base = args.base
    if not base:
        run(["git", "fetch", "--quiet", remote, "main"])
        base = remote + "/main"
    prs, meta = [], {}
    for n in nums:
        d = gh_json(["pr", "view", str(n), "--repo", repo, "--json",
                     "number,title,state,headRefOid,files,mergeStateStatus"])
        run(["git", "fetch", "--quiet", remote, "pull/%d/head" % n])
        _, sha, _ = run(["git", "rev-parse", "FETCH_HEAD"])
        sha = sha.strip()
        prs.append({"number": n, "sha": sha, "files": sorted(f["path"] for f in d.get("files", []))})
        meta[n] = {"title": d.get("title", ""), "state": d.get("state", ""),
                   "merge_state": d.get("mergeStateStatus", ""),
                   "head_matches_gh": sha == d.get("headRefOid")}
    res = plan_merges(prs, base, None, keep_order=args.keep_order)
    shared = shared_files()
    for p in prs:
        res.setdefault("shared", {})[p["number"]] = shared_hits(p["files"], shared)
    cmd = merge_queue_command(res["order"], prs, repo) if res["order"] else ""
    if args.json:
        out = {"repo": repo, "base": base, "base_sha": res["base"], "prs": [], "order": res["order"],
               "skipped": res["skipped"], "overlaps": res["overlaps"], "command": cmd}
        for p in prs:
            n = p["number"]
            out["prs"].append(dict(number=n, sha=p["sha"], files=p["files"], shared_files=res["shared"][n],
                                   clean_alone=res["alone"][n]["clean"], conflicts_alone=res["alone"][n]["conflicts"],
                                   conflicts_only_after=res["blockers"][n], **meta[n]))
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    print("Base: %s (%s)" % (base, res["base"][:12]))
    print("")
    for p in prs:
        n = p["number"]
        a = res["alone"][n]
        if a["clean"] and not res["blockers"][n]:
            status = "clean"
        elif a["clean"]:
            status = "clean alone; conflicts only after " + ", ".join("#%d (%s)" % (b["after"], ", ".join(b["files"])) for b in res["blockers"][n])
        else:
            status = "CONFLICTS: " + ", ".join(a["conflicts"])
        print("#%d [%s, %s] %s" % (n, meta[n]["state"], meta[n]["merge_state"], ascii_text(meta[n]["title"])))
        print("    head %s, %d file(s): %s" % (p["sha"][:12], len(p["files"]), status))
        if res["shared"][n]:
            print("    SHARED FILES: " + ", ".join(res["shared"][n]))
    print("")
    print("File overlaps:")
    if not res["overlaps"]:
        print("    none")
    for o in res["overlaps"]:
        print("    #%d + #%d: %s" % (o["a"], o["b"], ", ".join(o["files"])))
    print("")
    print("Proposed order: " + (" ".join("#%d" % n for n in res["order"]) or "none"))
    for s in res["skipped"]:
        print("    not mergeable: #%d conflicts in %s" % (s["number"], ", ".join(s["files"])))
    if cmd:
        print("")
        print(cmd)
    return 0


# -------------------------------------------------------------------- batches

_WILD = re.compile(r"[*?\[]")


def _static_prefix(pat):
    m = _WILD.search(pat)
    return pat if not m else pat[:m.start()]


def globs_overlap(a, b):
    """Conservative test: can two path globs match the same file?"""
    a = a.replace("\\", "/").lstrip("./") if a.startswith("./") else a.replace("\\", "/")
    b = b.replace("\\", "/").lstrip("./") if b.startswith("./") else b.replace("\\", "/")
    if a.endswith("/"):
        a += "**"
    if b.endswith("/"):
        b += "**"
    wa, wb = bool(_WILD.search(a)), bool(_WILD.search(b))
    if not wa and not wb:
        return a == b
    if not wa:
        return fnmatch.fnmatchcase(a, b)
    if not wb:
        return fnmatch.fnmatchcase(b, a)
    pa, pb = _static_prefix(a), _static_prefix(b)
    # One directory prefix must contain the other, else the globs match different trees.
    if not (pa.startswith(pb) or pb.startswith(pa)):
        return False
    # Same directory depth with different literal extensions cannot overlap.
    ea, eb = os.path.splitext(a)[1], os.path.splitext(b)[1]
    if ea and eb and not _WILD.search(ea) and not _WILD.search(eb) and ea != eb:
        return False
    return True


def group_overlap(ga, gb):
    return any(globs_overlap(x, y) for x in ga for y in gb)


def group_is_shared(globs, shared):
    return any(globs_overlap(g, s) for g in globs for s in shared)


def make_batches(groups, maxn, shared):
    """groups: ordered {name: [globs]}. Return list of lists of group names."""
    batches = []   # each: {"names": [], "globs": [[...]], "solo": bool}
    for name, globs in groups.items():
        if group_is_shared(globs, shared):
            batches.append({"names": [name], "globs": [globs], "solo": True})
            continue
        for b in batches:
            if b["solo"] or len(b["names"]) >= maxn:
                continue
            if any(group_overlap(globs, g) for g in b["globs"]):
                continue
            b["names"].append(name)
            b["globs"].append(globs)
            break
        else:
            batches.append({"names": [name], "globs": [globs], "solo": False})
    return [{"groups": b["names"], "shared_file_batch": b["solo"]} for b in batches]


def cmd_batches(args, repo):
    try:
        with open(args.files, encoding="utf-8") as fh:
            groups = json.load(fh)
    except (OSError, ValueError) as e:
        print("cannot read %s: %s" % (args.files, e), file=sys.stderr)
        return 2
    if not isinstance(groups, dict) or not all(isinstance(v, list) for v in groups.values()):
        print("input must be a JSON object {group: [globs]}", file=sys.stderr)
        return 2
    if args.max < 1:
        print("--max must be at least 1", file=sys.stderr)
        return 2
    groups = dict(groups)
    if args.with_open_prs:
        for p in sorted(gh_json(["pr", "list", "--repo", repo, "--state", "open", "--limit", "200",
                                 "--json", "number,files"]), key=lambda x: x["number"]):
            groups["PR#%d" % p["number"]] = [f["path"] for f in p.get("files", [])]
    batches = make_batches(groups, args.max, shared_files())
    if args.json:
        print(json.dumps({"max": args.max, "batches": batches}, indent=2, sort_keys=True))
        return 0
    for i, b in enumerate(batches, 1):
        note = "  (shared files, alone)" if b["shared_file_batch"] else ""
        print("Batch %d%s: %s" % (i, note, ", ".join(ascii_text(g) for g in b["groups"])))
    return 0


# --------------------------------------------------------------- issue status

_KEYWORD = re.compile(
    r"\b(close[sd]?|fix(?:e[sd])?|resolve[sd]?|refs?|references?|see|related to)\b\s*:?\s*"
    r"((?:(?:[\w.-]+/[\w.-]+)?#\d+(?:\s*(?:,|and|&)\s*)?)+)", re.I)
_REF = re.compile(r"(?:([\w.-]+/[\w.-]+))?#(\d+)")


def parse_refs(body, repo=DEFAULT_REPO):
    """Return {issue_number: "closes" | "refs"} from a PR body. Closes wins over Refs."""
    body = body or ""
    body = re.sub(r"```.*?```", "", body, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    found = {}
    for m in _KEYWORD.finditer(body):
        word = m.group(1).lower()
        kind = "closes" if word.startswith(("clos", "fix", "resolv")) else "refs"
        for r in _REF.finditer(m.group(2)):
            if r.group(1) and r.group(1).lower() != repo.lower():
                continue
            n = int(r.group(2))
            if found.get(n) != "closes":
                found[n] = kind
    return found


def issue_status(issues, prs, repo=DEFAULT_REPO):
    """Pure: issues [{number,title}], prs [{number,state,body,title}] -> list of dicts."""
    refs = {}
    for p in prs:
        for n, kind in parse_refs(p.get("body", ""), repo).items():
            refs.setdefault(n, []).append({"pr": p["number"], "state": p["state"], "kind": kind,
                                           "title": p.get("title", "")})
    out = []
    for i in sorted(issues, key=lambda x: x["number"]):
        lst = sorted(refs.get(i["number"], []), key=lambda x: x["pr"])
        flags = []
        open_closes = [r for r in lst if r["kind"] == "closes" and r["state"] == "OPEN"]
        live = [r for r in lst if r["state"] in ("OPEN", "MERGED")]
        if open_closes:
            flags.append("CLOSES_PR_OPEN: closes on merge of " + ", ".join("#%d" % r["pr"] for r in open_closes))
        if live and all(r["state"] == "MERGED" for r in live):
            if any(r["kind"] == "closes" for r in live):
                flags.append("ALL_MERGED_ISSUE_OPEN: every referenced PR is merged but the issue is open")
            else:
                flags.append("REFS_ONLY_ALL_MERGED: candidate to close or comment")
        c = i.get("comments", 0)
        c = len(c) if isinstance(c, list) else c
        out.append({"number": i["number"], "title": i.get("title", ""), "comments": c,
                    "prs": lst, "flags": flags})
    return out


def cmd_issue_status(args, repo):
    issues = gh_json(["issue", "list", "--repo", repo, "--state", "open", "--limit", "500",
                      "--json", "number,title,comments"])
    prs = gh_json(["pr", "list", "--repo", repo, "--state", "all", "--limit", "1000",
                   "--json", "number,state,title,body"])
    res = issue_status(issues, prs, repo)
    if args.json:
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0
    for r in res:
        print("#%d [%d comments] %s" % (r["number"], r["comments"], ascii_text(r["title"])))
        if r["prs"]:
            print("    PRs: " + ", ".join("#%d %s %s" % (p["pr"], p["kind"], p["state"]) for p in r["prs"]))
        for f in r["flags"]:
            print("    FLAG " + f)
    return 0


# ----------------------------------------------------------------------- main

def build_parser():
    ap = argparse.ArgumentParser(prog="maintainer_plan.py", description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=os.environ.get("REPO", DEFAULT_REPO))
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    sub = ap.add_subparsers(dest="command")
    mp = sub.add_parser("merge-plan", help="simulate merges, propose an order")
    mp.add_argument("prs", nargs="*")
    mp.add_argument("--keep-order", action="store_true")
    mp.add_argument("--remote", help="git remote of the repo (default: found from --repo)")
    mp.add_argument("--base", help="base commit-ish (default: <remote>/main, fetched)")
    bt = sub.add_parser("batches", help="group work into conflict-free batches")
    bt.add_argument("--files", required=True)
    bt.add_argument("--with-open-prs", action="store_true")
    bt.add_argument("--max", type=int, default=5)
    sub.add_parser("issue-status", help="open issues and the PRs that reference them")
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 2
    try:
        if args.command == "merge-plan":
            for x in args.prs:
                if not x.isdigit():
                    print("not a pull request number: %s" % x, file=sys.stderr)
                    return 2
            return cmd_merge_plan(args, args.repo)
        if args.command == "batches":
            return cmd_batches(args, args.repo)
        return cmd_issue_status(args, args.repo)
    except ToolError as e:
        print("STOP: %s" % ascii_text(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
