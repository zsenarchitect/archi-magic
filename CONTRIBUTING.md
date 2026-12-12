# Contributing to archi-magic

Thank you for helping. This page is for people and for AI agents (such as Claude Code) that work on this repo. The README has the full list of what each check does (see "For maintainers"). This page says what to run, what to write in a pull request, and a few rules that came from real sessions.

## The short version

1. Fork the repo, make a branch from `upstream/main`, change one thing, open a pull request. `main` is protected: it accepts only pull requests that pass the `check` job. See "Branches, pushes and CI".
2. Run the checks below before you push, as far as you can.
3. In the pull request, say what you **verified** and what you did **not verify**. Be plain about it.
4. After each push, watch the CI checks of the pull request (`gh pr checks <n> --watch`) and report the result.
5. Keep private data out of issues, pull requests and documents (see "Privacy" and its checklist).

## Before you start

- Install git, gh and a real Python (README, "Prerequisites"). For the Python skill tests on Windows, see "Python skill tests on Windows" below.
- Check your git identity before the first commit: `git config user.name` and `git config user.email`. On a new PC both can be empty, and the command then exits with code 1. Ask the user for the name and e-mail to use; do not invent them.
- Read `README.md`, section "For maintainers" (how to add a skill, what the checks do).
- Read `HOUSE-RULES.md`. Edit the rules only there. Every `SKILL.md` ends with a copy that `scripts/sync-house-rules.ps1` writes.
- For anything the user sees (the 3D viewer, tables, cursors, colors), read `design/DESIGN-SYSTEM.md` **first**, before you write the feature. See "Design".
- Some files are copies. The 3D viewer files in `skills/am-model-viewer/viewer/` are copied from `mods/am-model-viewer/viewer/`. Edit the source, then run `scripts/sync-shared-files.ps1` (and `scripts/sync-design-tokens.ps1` first when you change tokens). The check fails when a copy differs from its source.

## What to run

These are the checks CI runs (see `.github/workflows/check-skills.yml`). Run the ones that touch your change.

| Check | Command | When |
|---|---|---|
| Skills, names, README rows, house rules, shared files, your local private-terms list | `pwsh -File scripts/check-skills.ps1` (also under Windows PowerShell 5.1) | any change to `skills/`, `HOUSE-RULES.md`, README, shared files |
| No pinned plugin version | `pwsh -File scripts/check-version-bump.ps1` | any change to a `plugin.json` or the marketplace |
| Repo checks mutation table | `.\scripts\tests\test-checks.ps1` | a change to `scripts/check-*.ps1` |
| Theme logic | `node design/tests/theme.test.js` | a change to `design/` |
| 3D viewer (camera, gumball, walk, pet) | in `skills/am-model-viewer`: `npm ci`, then `npm test`, then `npm run mutate` | a change to the viewer core or template |
| Viewer in a real browser | open a built page and run `skills/am-model-viewer/tests/browser-check.js` in the page | a change to the viewer page |
| Python skill tests | `python3 -m pytest -q tests` in each `skills/*/tests` that has `test_*.py`. On Windows: `scripts\run-python-tests.ps1` (see below) | a change to those skills |
| Hooks and doctor | `.\hooks\tests\*.ps1`, `.\skills\am-doctor\tests\*.ps1` | a change to hooks or `am-doctor` |
| Every `.ps1` parses under Windows PowerShell 5.1 | CI runs it | scripts must be ASCII-only and 5.1-compatible |

If you cannot run one of them, do not skip it silently. Write it under "Not verified" in the pull request and let CI decide.

### Live Revit checks with pyRevit

Use pyRevit to automate testing when a change needs a live Revit check. User consent is required.

- A point can need a live Revit ("not verified in Revit"). If the pyRevit Agent Runtime is available (MCP server `pyrevit`, or the CLI `pyrevit agent run`), offer to test that point. Do not leave it under "Not verified" without the offer.
- Ask the user once per test session, before the first pyRevit call. Name the test Revit, the test document and the scripts. Say that the agent policy goes to `auto` for the session and goes back after. No yes, no connection. A yes covers only that session and those scripts.
- Use a safe model ONLY: a new document from a default template, or a detached copy (open it with "Detach from Central"). Never use a central model or a local copy of one. Never save the test document over a project file. Close it without saving.
- Prefer a separate test Revit that you start for the test. Start Revit with a default template (for example `Revit.exe "<ProgramData>\Autodesk\RVT <year>\Templates\<template>.rte"`). Wait until `pyrevit agent status` lists it.
- For a script-only batch test, `pyrevit run <script> <model> --revit=<year> --purge` starts Revit, runs the script and closes it.
- Automated runs use the policy `auto`. Revit then commits each run with no Keep/Discard click. The policy is one setting for the whole computer. So use `scripts/revit-auto-test.ps1`. Do not set `auto` by hand. Never leave the policy on `auto`. If a test run stopped early, run `scripts/revit-auto-test.ps1 -Restore`.
- Run a read-only `run_query` first where it makes sense.
- Use the user's own open model only for a read-only check that needs real content, with the policy `ask` and the user's yes.
- Starting a Revit also needs the user's yes. It uses a license and the screen.
- Do not connect while a modal dialog is open in Revit. Keep the first queries light (see the `revit_busy` row in `am-revit-api-docs`).
- One Revit, one tester. Subagents never run pyRevit tests at the same time against the same Revit.
- Record the result under "Verified": Revit version, pyRevit version, engine (IronPython or CPython), what ran, and the result. Then change the "not verified" text in the skill to what you verified. Never copy model names, file paths, element ids or project data from the user's model into the PR, an issue or a skill.

### Python skill tests on Windows

- **Get a Python with pip.** The CPython inside the pyRevit folder (`bin\cengines`) has no pip and no pytest, so it cannot run the tests. A per-user install needs no admin (about 1 minute):
  ```
  winget install --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  ```
- **Call it as `py -3` when `python` is the Microsoft Store alias.** The alias prints `Python was not found` (exit 49 in PowerShell; in Bash the exit code can be 0). The per-user install also adds the Python Launcher `py`. In a session that started before the install, neither is on PATH yet: use the full path that winget prints, or start a new session. `am-doctor -Only tools` names the command that works.
- **Install the test packages for your user.** `requirements-dev.txt` lists the packages that CI installs (see `.github/workflows/check-skills.yml`):
  ```
  py -3 -m pip install --user -r requirements-dev.txt
  ```
  pip can warn that its Scripts folder is not on PATH. That is fine: always run `py -3 -m pytest`, not `pytest`.
- **Run the tests as CI does** with the local runner. It finds `py -3`, `python` or `python3`, skips the Store alias and the pyRevit CPython, and runs pytest in each `skills/*/tests` folder:
  ```
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-python-tests.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-python-tests.ps1 -Skill am-doctor,am-markup-intake
  ```
  It runs every folder and prints one pass or FAIL line for each. Exit 0 means all passed. Exit 3 means pytest is not installed: run the install line above. `-Python <python.exe>` picks a Python.
- **Run one skill's tests** by hand from the skill folder: `cd skills/<skill>`, then `py -3 -m pytest -q tests`.
- **CI runs the Python tests on Linux and on Windows.** The Linux run (`check` job) must pass. The Windows run (`windows-pytest` job) uses the runner above, and it must pass too. Common Windows traps: read and write text with `encoding="utf-8"`, do not let text mode add `\r` to bytes a test compares, and skip symlink cases when the account cannot create symlinks. Before you report a Windows failure as yours, run the same test on a clean branch from `upstream/main`, or read the `windows-pytest` log of a recent `main` run.

## Pull requests

- One topic for each pull request. Small is good.
- Use this shape in the description:
  - **What**: what changed and why.
  - **Files**: the main files.
  - **Verified**: what you ran or looked at, and what you saw.
  - **Not verified**: what you did not run, and why.
- Link the issue (`Closes #nn`).
- Add a new commit when you change an open pull request. Do not rewrite its history (amend, force-push). A visible correction is more honest, and an agent session may be blocked from force-pushing anyway.
- Skills: new skills follow the steps in the README ("Adding a skill"), including a row in both tables.

## Branches, pushes and CI

These steps come from sessions where a stale base, a missing write permission or an unchecked CI run cost time. The commands use `zsenarchitect/archi-magic` as the upstream repo and `upstream` as its git remote.

- **Check your access before any push.** Run `gh repo view zsenarchitect/archi-magic --json viewerPermission`.
  - `ADMIN`, `MAINTAIN` or `WRITE`: you can push a branch to the repo.
  - `READ` (or `TRIAGE`): do not push to it. The push waits on a sign-in prompt and then fails with `403`. Push to your fork (`gh repo fork --remote`) and open the pull request from the fork. If you cannot make a fork, open an issue for the maintainer.
- **Branch from `upstream/main`, never from your fork's `main`.** `gh repo fork --clone` can reuse an old fork whose `main` is weeks behind, and a branch cut from it conflicts with `main`. Do this:
  ```
  git fetch upstream
  git switch -c <branch> upstream/main
  ```
  When `main` moves on while your pull request is open, merge it in (`git fetch upstream`, then `git merge upstream/main`). Do not rebase or force-push.
- **Read upstream from `upstream/main`, not from the local marketplace clone.** `~/.claude/plugins/marketplaces/archi-magic` and the plugin cache can be weeks old. To decide whether a skill or a file is already upstream, use `git show upstream/main:<path>` after a fetch, or GitHub.
  - **In Git Bash, MSYS path conversion breaks this command.** Git Bash reads `upstream/main:.github/...` as a list of POSIX paths and rewrites it, and git then fails with `fatal: ambiguous argument 'upstream\main;.github\...'`. Use one of these:
    - Run the command in PowerShell. PowerShell does not rewrite arguments.
    - Start the path with `./`, in single quotes, from the repo root: `git show 'upstream/main:./.github/workflows/check-skills.yml'`. A `./` path is relative to the current folder.
    - Set `MSYS_NO_PATHCONV=1` for the command: `MSYS_NO_PATHCONV=1 git show upstream/main:<path>`. This also stops the conversion of `/c/...` paths. With `git -C`, give the folder as `C:/...`, not `/c/...`, or git fails with `fatal: cannot change to '/c/...'`.
- **Check the pull request state before you add commits.** Run `gh pr view <n> --repo zsenarchitect/archi-magic --json state,mergedAt`. If it is `MERGED` or `CLOSED`, do not push to its branch. Make a new branch from `upstream/main` and open a new pull request.
- **Watch CI after every push.** Run `gh pr checks <n> --repo zsenarchitect/archi-magic --watch` and report the result. `mergeable` does not say that the checks passed. A pull request from a fork can wait for maintainer approval before CI runs: then write "CI waits for approval", not "CI passed".
- **The required `check` job runs the Python tests on Linux (`ubuntu-latest`).** A pass on your Windows PC does not prove that the `check` job passes. Tests that pass on Windows can fail on Linux, for example when the code accepts only a drive letter or a UNC path and the test gives it a pytest `tmp_path` such as `/tmp/pytest-of-runner/...`. For tests that touch file paths:
  - Make paths with `tmp_path` and `os.path` (or `pathlib`). Do not assume a drive letter or `\` in a test.
  - When the code is Windows-only on purpose (it runs in Revit), accept a POSIX absolute path only when `os.sep == "/"`, so only on a Linux test host. Mark the test cases that need Windows behavior with `@pytest.mark.skipif(os.sep == "/", reason="Windows paths only")`.
  - Read the `check` job log when it fails, even when your local run passed.
- **Delete your personal copy after a merge.** If you kept a skill in your personal skills folder (`~/.claude/skills/<name>`) while you worked on it, delete that copy after the skill is merged (ask the user first), then type `/reload-plugins`. A personal copy with the same name shows next to the plugin copy and drifts from it. When you copy it back into the repo, it can overwrite the synced house rules, and `check-skills.ps1` fails with `house rules differ from HOUSE-RULES.md`.

## Working with an AI agent

These tips come from sessions where an agent did most of the work.

- **Write files with the file-writing tool, not with shell heredocs.** A multi-line `bash` heredoc or a `sed` one-liner with an apostrophe in it can fail with `unexpected EOF while looking for matching`. Write the file, then splice it with `head` and `tail`.
- **An agent session may not be allowed to run the repo's checks** (for example `check-skills.ps1`, `npm test`) in a cloned repo. If so, the agent checks the rules by hand (read the script), says so under "Not verified", and CI is the judge. A human can run them in a terminal.
- **Use a fork and, for parallel work, `git worktree`.** Give each independent pull request its own worktree and branch. Do not touch the other branches.
- **Merging several PRs into protected `main`:** merge one PR at a time. The protected `main` branch requires strict up-to-date checks. Auto-merge is off in this repo, so no tool can merge a PR when CI turns green.
  - The preferred way is the script: `bash scripts/merge-queue.sh <n> <n> ...`. Put all PR numbers in the planned order and start ONE run. After a review, use the pinned form `<n>:<sha>` (the head you reviewed, at least 7 characters). The script then stops if the head is a different commit. The script does the steps below for each PR and stops at the first problem.
  - Never start a second run while one is active. Parallel runs make each other `BEHIND` again. The script refuses to start while it finds an active run.
  - The script needs Write access on the repo. It stops if a PR head changes while it waits. Review the new commit, then run it again.
  - If the script stops, fix the cause and run it again with the PRs that are left.
  - `bash scripts/merge-queue.sh --dry-run <n> ...` shows the plan and changes nothing. `--help` shows all options.
  - A maintainer with admin rights can later turn on the GitHub merge queue or auto-merge in the repo settings. The script does not need them.
  - The manual steps are the reference for what the script does:
  1. Before the first merge, make a trial merge of the whole batch (for example `git merge-tree --write-tree`) and run the checks on the result. This shows conflicts early.
  2. Update the branch of the next PR (`gh pr update-branch`).
  3. Wait for both CI jobs on the new head SHA. Read the head SHA *after* the checks finish.
  4. Merge at once with `gh pr merge --merge --match-head-commit <sha>`. The merge fails safely if the head changed.
  5. Repeat for the next PR.
  - `UNKNOWN` mergeability right after a merge is a wait state, not a failure.
  - "no checks reported" right after an update-branch is not a result. CI has not started on the new head yet. Wait and look again.
  - A PR from a fork can show its CI run as `action_required`. A maintainer must approve the run. If your `gh` has no `gh run approve`, use `gh api -X POST repos/<owner>/<repo>/actions/runs/<run-id>/approve`. Each update-branch starts a new run, so approve again.
  - If other sessions merge often, the PR can go `BEHIND` again while it waits for CI. Do steps 2 to 4 again. Do not merge a PR that is `BEHIND`.
- **PowerShell 5.1 JSON-as-argument trap:** Windows PowerShell 5.1 strips embedded double quotes when passing JSON as a native argument to `powershell.exe -File ... $json`. Never pass JSON as a command argument; pipe it on stdin (`$json | powershell.exe ...`) or write it to a temp file.
- **PowerShell 5.1 BOM trap:** in Windows PowerShell 5.1, `Set-Content -Encoding utf8` and `Out-File -Encoding utf8` write a UTF-8 byte-order mark (BOM, the bytes `EF BB BF`), and `>` writes UTF-16. Many JSON readers, Claude Code among them, then fail (`JSON Parse error: Unrecognized token`). To write JSON or other UTF-8 text, use:
  ```powershell
  [IO.File]::WriteAllText($p, $text, (New-Object Text.UTF8Encoding $false))
  ```
  Never edit files under `~/.claude/plugins/` by hand. Use `/plugin`, or the `extraKnownMarketplaces` entry in `settings.json` (README, "Install procedure"). One BOM in `known_marketplaces.json` stopped the plugin from loading for weeks, and no hook could warn.
- **PowerShell 5.1 JSON size trap:** `ConvertFrom-Json` in Windows PowerShell 5.1 stops at about 2 MB of text. When the data can be large, read JSON with the shared helper `scripts/lib/am-json.ps1` (`Read-AmJson`, `Get-AmField`, `ConvertTo-AmScriptJson`), not `ConvertFrom-Json`. A skill uses a checked copy: list it in `scripts/lib/shared-files.ps1` and run `scripts/sync-shared-files.ps1`.
- **PowerShell: call a quoted exe path with `&`.** `"<path>\gh.exe" auth login` fails with `Unexpected token 'auth'`. Write `& "<path>\gh.exe" auth login`. A tool that winget installed a moment ago is not on PATH in the current session, so you often need its full path.
- **Show what you did not do.** If the agent could not test a feature live, say what it checked instead (state values, screenshots) and what it could not (sound, long motion).
- **Browser pane quirks** (see the `am-model-viewer` skill for the viewer): a page outside the project folder is a static snapshot; opening the same URL again does not reload the page (use a new file name or close the tab); about nine open tabs block new ones.

## Design

`design/DESIGN-SYSTEM.md` is the rule for anything the user sees. Its first rule is "Value, not hue": black, white and grays only. It also lists things not to use (colored chips, rounded cards, emoji, and more).

If your feature needs something the design system does not allow (a mascot, a status color, a rounded shape), **do not decide alone.** Say so in the pull request, name the exact things that break the rule, and ask the maintainer. Good options to offer:

- a grayscale version by default, with color as an opt-in;
- a written exception for one named feature, added to `DESIGN-SYSTEM.md`.

Check this **before** you write the feature, not after.

## Assets and licenses

- Do not add third-party characters, logos, images, 3D models or sounds to the repo unless the license is clear and recorded (name, source, license) next to the file.
- Do not download assets from sources you cannot trust or whose license you cannot read. Do not copy art from games, films or brands.
- Prefer original work that is built in code (shapes, a small SVG, a synthesized sound). It keeps the page one self-contained file and carries no third-party license.
- Dependencies are pinned, and `scripts/check-upstream.ps1` watches them. Add a new one only with a reason.

## Privacy and Neutrality

archi-magic is a public open-source repository and must NEVER contain any client or office project information. Only abstract skills and abilities belong in archi-magic, not office-specific or project-specific workflows.

Issues, pull requests, documents and test files must not contain project, client or building names, firm abbreviations, file paths with user names, element ids, e-mail addresses, tokens or links to document-management systems. Replace them with neutral words ("the project model", "a manufacturer .rvt", "Firm A"). Scan and desensitize your text before you post it.

Pages made by `am-model-viewer` contain the geometry, element names, ids and parameters of the model. Do not commit them and do not post them. Keep them out of the repo (for example in a folder that you ignore).

### Private-data checklist (before every commit and pull request)

A search for the project number and the client name is not enough. One merged skill still had office-specific family, type, tag and room names. Look for all of these, in the text, the scripts, the tests and the pull request description:

- project, client, building and firm names and abbreviations, project numbers;
- person names, user names, e-mail addresses, tokens;
- file paths that contain a user name (a profile or home folder), model and file names, links to document-management systems;
- real element ids;
- names that you copied from a model: **family names, type names (wall, floor, door types), tag type names, room names and numbers**, view and sheet names. A name from a project model is project data, even when it looks generic;
- **script default values** and examples: a default family or type name in a script is the same as a name in the text. Make it an input that the user gives, or use a neutral example (`<family>`, "Wall Type A", "Project A");
- test fixtures, sample JSON and screenshots.

Then scan the whole change, not only the lines you remember.

**Local deny list.** Keep your own list of private terms in `%LOCALAPPDATA%\archi-magic\private-terms.txt`: one regular expression per line, case-insensitive. Blank lines and lines that start with `#` are skipped. Keep this file outside the repo and **never commit it**.

- `scripts/check-skills.ps1` reads the list when it exists and fails when a pattern matches any text file in a skill folder. It names the file, the line and the line number in your list, never the term. Another location: `-PrivateTerms <file>` or the `ARCHI_MAGIC_PRIVATE_TERMS` environment variable. With no list, the check does not change (CI has no list).
- For the rest of the change (README, docs, hooks, the pull request text), scan the diff with the same list. It must print nothing:
  ```powershell
  $terms = @(Get-Content -Encoding UTF8 "$env:LOCALAPPDATA\archi-magic\private-terms.txt" | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') })
  git diff upstream/main...HEAD | Select-String -Pattern $terms
  ```

## Feedback

You can send feedback in three ways:

- an **issue** for one problem or idea (the note that archi-magic offers after a troubled session can file one);
- a **pull request** that adds a document `docs/feedback/<date>-<topic>.md` for a whole session, with these sections: the task, what worked, gaps and friction, proposals, done when;
- a **comment** on an existing issue, when yours is the same topic.

Scan every feedback text for private data first (see "Privacy").
