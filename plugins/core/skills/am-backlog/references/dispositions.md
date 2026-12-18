# Dispositions and evidence

Detail for `am-backlog`. The skill file holds the steps. This file holds the definitions, the evidence bar, and the branch and merge rules.

The method comes from `docs/plans/2026-11-09-backlog-delivery.md`: audit every open item's acceptance against the current code, record a disposition with evidence, and close only with proof.

## Read the comments first

Before any disposition, read the comments of the item:

- Issue: all issue comments.
- Pull request: issue comments, review comments, and reviews. A review can hold the decision even when the body does not.
- Branch: find the pull request or issue that owns the branch, then read its comments. Search pull requests by head branch name. If none exists, the branch has no comments. Record that fact. Do not guess its purpose from the name alone; read its commits and diff them against `main`.

What comments often change:

- "Done in #<number>" or a merged pull request link: the disposition becomes Done already. Verify the merge is on `main` before you close.
- "Duplicate of #<number>": verify both items ask for the same work. Then mark Duplicate and name the keeper.
- An owner decision in a comment settles a Wait for the owner item. Quote the decision in your report. The latest owner word wins over an older one.
- A scope cut in a comment narrows the acceptance. Judge against the narrowed scope, and say so.
- A blocker named in a comment (a missing host, a missing license, a waiting dependency) sets Blocked by the environment. Name the missing piece.

## The six dispositions

### Do now

The acceptance is clear, the work is in scope, and this environment can do it and test it. Offline work goes first while host access is missing. Group related items, but verify each item on its own.

### Done already

The work exists on `main` and meets the acceptance. Evidence is one or more of:

- The merged pull request that delivered it, verified on `main`.
- The file or skill that implements it, plus a test that covers it.
- A behavior check you ran yourself, with its output.

A plan document, a ledger entry, or a similar feature is not evidence. Inspect the existing skills, recipes, and tests before you claim Done already. Validate an apparent duplicate by running its existing path.

### Duplicate

Another open item covers the same work. Name the keeper item. The keeper stays open. Close the duplicate only with a comment that names the keeper, and only when the owner agrees or the duplicate is exact.

### Superseded

A newer item, a merged change, or a recorded owner decision replaces the item. Name the replacement. If the replacement covers only part of the acceptance, the item is not superseded. Narrow it or keep it open, and say which part remains.

### Wait for the owner

The item needs a product choice, a scope choice, a priority call, or a merge tap. Present the options with the evidence. Ask one decision at a time. Do not decide undecided product questions for the owner, and do not treat an old approval for one batch as approval for the next.

### Blocked by the environment

The work or its acceptance check needs something this environment does not have: a live Revit or AutoCAD host, a license, a device, a service account. Name the exact missing piece and who can supply it. Green CI and offline tests do not remove this block. Keep the item open.

## Epics and trackers

An epic or tracker item collects child items. It closes last, after every child has an evidenced disposition, including children already closed. A phase that merged does not close the epic when later phases remain in the body or the comments. Never write `close #<number>` for an epic in a pull request body.

## Branches

- List branches with their ahead and behind counts against `main`.
- Ahead 0 means fully contained in `main`. The branch is a delete candidate. Delete it only with the owner's word, unless a standing rule already covers contained branches.
- Ahead above 0 means the branch holds work that `main` does not have. Read its commits and its pull request or issue comments before you judge it.
- "Already in main" needs a file-level diff, not a same-name or same-description match. A different implementation of the same idea can live on `main` while the branch holds unique work. Deleting on a name match loses that work.
- A stale reference gives a false answer. Fetch first, then compare. "Not found against an old copy" does not mean "not there".

## Pull requests

- Re-check live state before you act: open or closed, draft or not, mergeable, head commit, check results. A cached state is a hint, not a fact. Another person can merge the same queue while you work.
- A `dirty` mergeable state can be a stale cache. Only a local merge that fails proves a real conflict. To fix a real conflict, merge `main` into the branch in an isolated work folder, resolve, push, and wait for CI.
- Branch protection is strict. A branch behind `main` must merge `main` in before it can merge. Never rebase. Never force-push.
- Before you merge, look for new comments on the pull request and on its linked issues since the work started (`bash scripts/merge-queue.sh --check-only <number>`). It prints a SHA-256 digest of that exact comment snapshot. Show them to the user. Do not merge until the user read them. Then merge with `--ack <number>:<digest>` for that snapshot only. A changed snapshot stops the merge.
- Merge only an open, non-draft, conflict-free pull request with all checks green on the final head. Verify the merge commit is on `main` after the merge.
- If a check is red, read the log and name the root cause. Fix in-scope causes on the branch. Report causes outside the scope instead of expanding the change.

## Closing issues

Close an issue only with evidence that the acceptance is met:

1. Name the delivering pull request and its merge commit on `main`, or the behavior check you ran.
2. State what remains unverified, if anything. If a live host check is still owed, do not close. Keep the issue open and name the owed check.
3. Use `Refs #<number>` in pull request bodies until all acceptance evidence exists. Use `close #<number>` only when closing is intended and proven.

A governance decision can resolve a decision item when the owner records it. Quote the recorded decision.

## Report format

```text
Backlog report, verified <date and time>
main tip: <sha>. Open issues: <n>. Open pull requests: <n>. Branches: <n>.

Done
- #<number> <title>: <what changed>. Evidence: <pull request, merge commit, test>.

Waiting for the owner
- #<number> <title>: needs <the one decision>.

Still open
- #<number> <title>: <disposition>. <What blocks it or what remains.>
```

Counts come from the live read at report time, not from the start of the run. If the queue moved during the run, say so.
