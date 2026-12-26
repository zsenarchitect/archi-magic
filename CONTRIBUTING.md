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
- **Write files with the file-writing tool, not with shell heredocs.** A multi-line `bash` heredoc or a `sed` one-liner with an apostrophe in it can fail with `unexpected EOF while looking for matching`. Write the file, then splice it with `head` and `tail`.
- **`python` and `python3` can be the Microsoft Store alias on Windows** ("Python was not found", exit 49). Use `py -3`. Set `PYTHONIOENCODING=utf-8` and open text files with `encoding="utf-8"`, or a script that prints non-ASCII text fails with `UnicodeEncodeError`. Put these three habits (file tool instead of heredocs, `py -3`, UTF-8) in every brief for a worker agent.
- Check your git identity before the first commit: `git config user.name` and `git config user.email`. On a new PC both can be empty, and the command then exits with code 1. Ask the user for the name and e-mail to use; do not invent them.
- Read `README.md`, section "For maintainers" (how to add a skill, what the checks do).
- Read `HOUSE-RULES.md`. Edit the rules only there. Every `SKILL.md` ends with a copy that `scripts/sync-house-rules.ps1` writes.
- Every new `SKILL.md` needs a `metadata` block in its frontmatter (layer, app, mode, consumes, produces, next; values are strings, lists are space-separated). Copy a skill of the same kind and see `docs/plans/2026-12-13-skill-family-tree.md`, section 5. Then run `py -3 scripts/build-skill-index.py` to rebuild `providers/shared/skills-index.md` and `docs/skill-family-tree.md`. `--check` (run by `check-skills.ps1`) fails on a missing block, a wrong value, an unknown `next` skill, a consumed kind with no producer, or a `write` skill that names neither `am-safe-change` nor a copies-only rule.
- For anything the user sees (the 3D viewer, tables, cursors, colors), read `design/DESIGN-SYSTEM.md` **first**, before you write the feature. See "Design".
- Some files are copies. The 3D viewer files in `plugins/core/skills/am-model-viewer/viewer/` are copied from `mods/am-model-viewer/viewer/`. Edit the source, then run `scripts/sync-shared-files.ps1` (and `scripts/sync-design-tokens.ps1` first when you change tokens). The check fails when a copy differs from its source. The files in `<skill>/_shared/` are copies of parts in `shared/`. Edit the part there, never in `_shared/`. Then run the same script. See `shared/README.md`.

## What to run

These are the checks CI runs (see `.github/workflows/check-skills.yml`). Run the ones that touch your change.

| Check | Command | When |
|---|---|---|
| Skills, names, README rows, house rules, shared files, your local private-terms list | `pwsh -File scripts/check-skills.ps1` (also under Windows PowerShell 5.1) | any change to `plugins/*/skills/`, `HOUSE-RULES.md`, README, shared files |
| No pinned plugin version | `pwsh -File scripts/check-version-bump.ps1` | any change to a `plugin.json` or the marketplace |
| Repo checks mutation table | `.\scripts\tests\test-checks.ps1` | a change to `scripts/check-*.ps1` |
| Theme logic | `node design/tests/theme.test.js` | a change to `design/` |
| 3D viewer (camera, gumball, walk, pet) | in `plugins/core/skills/am-model-viewer`: `npm ci`, then `npm test`, then `npm run mutate` | a change to the viewer core or template |
| Viewer in a real browser (manual, not in CI) | open a built page and run `plugins/core/skills/am-model-viewer/tests/browser-check.js` in the page | a change to the viewer page |
| Python tests | `python3 -m pytest -q tests` in each `plugins/*/skills/*/tests`, `mods/*/tests` and `scripts/tests` folder that has `test_*.py`. On Windows: `scripts\run-python-tests.ps1` (see below) | a change to those skills or mods |
| Hooks and doctor | the named `.\plugins\core\hooks\tests\test-*.ps1`, `.\hooks\tests\test-guard.ps1` and `.\plugins\core\skills\am-doctor\tests\test-*.ps1` files that CI runs by name (see the workflow) | a change to hooks or `am-doctor` |
| Every `.ps1` parses under Windows PowerShell 5.1 | CI runs it | scripts must be ASCII-only and 5.1-compatible |

If you cannot run one of them, do not skip it silently. Write it under "Not verified" in the pull request and let CI decide.

Before you open a pull request, also do these checks:

- Run `git grep -n` for each file, function and command that you changed. Run the tests of every user that you find. Other skills can keep their own test of a shared script (for example `plugins/core/skills/am-backlog/tests/test_build_skill_index.py`).
- Keep a public function signature backward compatible, or update every caller and its tests in the same pull request.
- A test that pads or counts the lines of a real repo file computes the numbers from that file. Never hard-code them.
- A fake of an operating-system object must also work on Linux (see "Python skill tests on Windows" below). For a Windows-only field such as `st_file_attributes`, use a plain object (`types.SimpleNamespace`), not `os.stat_result`.

### Live Revit checks with pyRevit

Use pyRevit to automate testing when a change needs a live Revit check. User consent is required.

- A point can need a live Revit ("not verified in Revit"). If the pyRevit Agent Runtime is available (MCP server `pyrevit`, or the CLI `pyrevit agent run`), offer to test that point. Do not leave it under "Not verified" without the offer.
- Ask the user once per test session, before the first pyRevit call. Name the test Revit, the test document and the scripts. Say that the agent policy goes to `auto` for the session and goes back after. No yes, no connection. A yes covers only that session and those scripts.
- Use a safe model ONLY: a new document from a default template, or a detached copy (open it with "Detach from Central"). Never use a central model or a local copy of one. Never save the test document over a project file. Close it without saving.
- Prefer a separate test Revit that you start for the test: `scripts/revit-auto-test.ps1 -Start -RevitYear <year>`. It copies the default template into a test folder, opens the copy, waits until the agent host answers, and prints `RevitPid=<pid>`. It answers the add-in security dialog with "Do Not Load" in this test Revit (see "Revit add-in security dialog" below). Never open the template in ProgramData directly: that is the real template file. When the test is done, run `scripts/revit-auto-test.ps1 -Stop -RevitPid <pid>`.
- For the family worker (it needs a Revit with no open document), start with `-Start -RevitYear <year> -NoDocument`. Revit opens the home screen, no template is copied, and `TestModel=` is empty. In attach mode, a Revit with no document runs only the family worker scripts (`read_family_library.py`, `batch_family_export.py`, `family_parameter_transfer_export.py`, `read_family_parameter_transfer.py`, or a wrapper that names one of them). Any other script stops with CHECK FAILED.
- For a script-only batch test, `pyrevit run <script> <model> --revit=<year> --purge` starts Revit, runs the script and closes it.
- Automated runs use the policy `auto`. Revit then commits each run with no Keep/Discard click. The policy is one setting for the whole computer. So use `scripts/revit-auto-test.ps1`. Do not set `auto` by hand. Never leave the policy on `auto`. If a test run stopped early, run `scripts/revit-auto-test.ps1 -Restore`.
- After each change to `auto`, pyRevit asks in Revit: "pyRevit Agent policy". This is a safety question for a person. The user answers it, never the agent. For a session with many runs, add `-HoldPolicy` to each run: the policy changes once, and the user answers once. It works only in a test Revit that `-Start` started. End the session with `-Stop` or `-Restore`, and do not open another Revit before that. If the session stops without this, a hidden watch process sets the old policy back 30 minutes after the last run (`-HoldMinutes`). Another agent that works in another open Revit can commit without Keep/Discard while the policy is `auto`. So end the hold before you wait for a person, and tell the user if that happened.
- The helper needs the test Revit to be the only one. If the user must keep another Revit open, explain that `auto` is one setting for the whole computer. With the user's yes, add `-OtherRevitPid <pid>` to each call. The user answers No if that Revit shows "pyRevit Agent policy".
- Any agent session on the computer can connect to the test Revit and open a project in it. Before a test, ask the user to keep other agent sessions away from Revit. The helper checks the active document before each script. When it finds a project, it stops and sets the policy back. Do not use `-Stop` then: it ends the whole Revit, and the other session can lose work.
- Run a read-only `run_query` first where it makes sense.
- Use the user's own open model only for a read-only check that needs real content, with the policy `ask` and the user's yes.
- Starting a Revit also needs the user's yes. It uses a license and the screen.
- Do not connect while a modal dialog is open in Revit. Keep the first queries light (see the `revit_busy` row in `am-revit-api-docs`).
- Keep each live run under 30 minutes, or let the helper answer the save reminder. About 30 minutes after start, Revit shows the modal dialog "Project Not Saved Recently" (`TaskDialog_Project_Not_Saved_Recently` in the journal), because the test copy is never saved. Guarded runs cannot save, so nothing resets that timer. `scripts/revit-auto-test.ps1` answers it with Cancel (nothing is saved, no setting changes) only in the test Revit that `-Start` started: `-Start` writes a state file (pid and process start time), and an attach run (`-RevitPid -Script`) clicks only when that file proves it started this exact Revit. It never presses a Save button, never touches a Revit that the helper did not start, and `-KeepSaveReminder` turns the answering off. With no proof, a run that returns `revit_busy` while the journal shows a new save reminder prints "Revit shows the save reminder; the test copy is not saved" and exits with code 5: answer it in Revit by hand, then run again.
- One Revit, one tester. Subagents never run pyRevit tests at the same time against the same Revit.
- Record the result under "Verified": Revit version, pyRevit version, engine (IronPython or CPython), what ran, and the result. Then change the "not verified" text in the skill to what you verified. Never copy model names, file paths, element ids or project data from the user's model into the PR, an issue or a skill.

#### Revit add-in security dialog

At start, Revit can show "Security - Unsigned Add-In" or "Security - Signed Add-In" for an add-in that it does not trust. Revit then waits for a click. A live test that attaches to this Revit can hang or fail.

- Revit has no switch that turns this dialog off.
- The Revit API event `DialogBoxShowing` cannot catch it. The dialog opens while Revit loads its add-ins.
- pyRevit does not suppress the dialogs of other add-ins. `pyrevit run` adds its own runner manifest, and it answers only error dialogs by itself.
- Do not set `DisableUserAddinsAndMacros=1` in the `[API]` section of `Revit.ini`. It also stops the per-user pyRevit 7 loader, so the archi-magic tests could not run.
- "Do Not Load" is the default button, and Revit does not remember it. The dialog comes back at every start, and the add-in ends with `LoadCancelled` in the journal.
- To find the add-in, run `scripts/revit-addin-security.ps1 -RevitYear <year>`. The script only reads. It reads the newest Revit journal, the `.addin` files, the `CodeSigning` registry key and the Trusted Publishers store. It never writes any of them.
- `scripts/revit-auto-test.ps1` prints the same result as a warning before the run, and `am-doctor -Only addins` shows it as a finding. Neither one blocks.
- `scripts/revit-auto-test.ps1 -Start` answers this dialog by itself, in the test Revit that it started. It presses "Do Not Load" and prints `SkippedAddin=<name>` for each add-in that it skipped. It also answers the dialog when `-Minimized` is set: the helper finds the dialog by process id, not by the foreground window, and it shows a hidden dialog again without activating it before it reads it. It never presses "Always Load" or "Load Once", and it never touches a Revit that was already running. Revit does not store a "Do Not Load" answer, so your normal Revit does not change. Add `-KeepAddinPrompts` to turn this off. In attach mode (`-RevitPid`) the script never answers this dialog; the one dialog it may answer there is the save reminder, and only in a Revit that `-Start` started (see the 30 minute rule above).
- If the dialog is about pyRevit, `-Start` presses nothing and stops with exit 1. The agent host cannot load without pyRevit. Start Revit once by hand and choose "Always Load" for pyRevit. Then run `-Start` again.
- To fix it: start Revit. Click "Always Load" for each add-in that you need. For an add-in that you do not need, rename its per-user `.addin` file to end in `.addin.disabled`. A machine-wide file in `%ProgramData%` needs IT.
- The journal is the fact. It names the add-in that ended `LoadCancelled`. The scan is only a prediction. It expects a dialog for an unsigned add-in that has no Always Load value (a DWORD named by its AddInId). It also expects a dialog for an add-in that is signed by a publisher who is not in `Cert:\CurrentUser\TrustedPublisher`. Autodesk does not document these rules. So the check says "predicted", and it lists a weak prediction as `info`.

### Headless and unattended runs

"Headless" means Revit runs with no window. Desktop Revit cannot do this. Use these facts to plan an unattended test.

- Desktop Revit 2026 has no headless or no-UI mode. The Revit 2026 folder has no `RevitCoreConsole.exe`. The Revit 2027 SDK notes list no such mode. This is a negative finding: https://blog.autodesk.io/revit-2027-sdk-net-10-api-changes-and-additions/
- Design Automation for Revit (APS) is headless, but it runs in the cloud: https://aps.autodesk.com/en/docs/design-automation/v3/developers_guide/overview/ . Never upload a client model. `scripts/revit-auto-test.ps1` does not use it.
- Revit Batch Processor and the DynamoDS RevitTestFramework are not used. The first needs a download and its author no longer supports it. The README of the second covers Revit 2017 to 2019.
- To keep the screen free, start the test Revit with `scripts/revit-auto-test.ps1 -Start -RevitYear <year> -Minimized`. The window is minimized, never hidden, so a dialog stays visible in the task bar. Revit restores its own window after the splash, so the helper also minimizes the main window of the Revit it started (user32 `ShowWindowAsync`, once) and prints `IsIconic`. This is not yet verified live. The helper also ignores an agent session whose pid is not a running `Revit` process (a stale registry file) and prints a line for it.
- Each run has a watchdog: `-RunTimeoutSec <seconds>` (default 1800). The script reads the Revit journal while the run waits. It prints each new TaskDialog once. The run waits, and the user can answer the dialog in Revit. The one dialog it answers by itself is the save reminder, and only in the test Revit that `-Start` started (state-file proof, Cancel, never a Save button). A save reminder that blocks a run and was not answered exits with code 5. After the watchdog time, the script ends only its own `pyrevit` child process, never Revit. It records the run as TIMEOUT, skips the remaining scripts, restores the policy and exits with code 4. `pyrevit agent run` has its own `--timeout=<seconds>` (default 300, maximum 3600) for the script inside Revit. The helper does not set it.
- The unsigned add-in dialog (`TaskDialog_Security_Unsigned_File_Loading`) is not answered by the Revit API: `UIApplication.DialogBoxShowing` can set a result by dialog id, but it cannot catch dialogs shown before add-ins load. Only `-Start` answers it from outside, with "Do Not Load" and only in the test Revit that it started (see "Revit add-in security dialog" above). No tool ever presses "Always Load" or "Load Once": the user chooses "Always Load" once, by hand. `-RevitPid` (attach mode) never answers the add-in security dialog.
- Possible later option: `pyrevit run <script> <model> --revit=<year> [--purge] [--allowdialogs]`. It starts Revit with a temporary journal and a temporary add-in manifest for `pyRevitRunner.dll`. It quits Revit without saving. The window still shows. It does not use the agent host, the policy or Keep/Discard, and the script output goes to a log file. Risks: it is untested with pyRevit 7 and Revit 2026, and the temporary manifest can raise the unsigned add-in dialog. Source: https://raw.githubusercontent.com/pyrevitlabs/pyRevit/develop/dev/pyRevitLabs/pyRevitLabs.PyRevit/PyRevitRunner.cs
- All app helpers (Adobe, AutoCAD, SketchUp, Bluebeam, Revit) start and watch their child process with `scripts/lib/am-run-watched.ps1` (`Invoke-CliWatched`, `ConvertTo-ArgString`). Edit that source file only, then run `scripts/sync-shared-files.ps1` to update the skill copies.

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
- **Run the tests as CI does** with the local runner. It finds `py -3`, `python` or `python3`, skips the Store alias and the pyRevit CPython, and runs pytest in each `plugins/*/skills/*/tests`, `mods/*/tests` and `scripts/tests` folder:
  ```
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-python-tests.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run-python-tests.ps1 -Skill am-doctor,am-markup-intake
  ```
  It runs every folder and prints one pass or FAIL line for each. Exit 0 means all passed. Exit 3 means pytest is not installed: run the install line above. `-Python <python.exe>` picks a Python.
- **Run one skill's tests** by hand from the skill folder: `cd plugins/<plugin>/skills/<skill>`, then `py -3 -m pytest -q tests`.
- **CI runs the Python tests on Linux and on Windows.** The Linux run (`check` job) must pass. The Windows run (`windows-pytest` job) uses the runner above, and it must pass too. Common Windows traps: read and write text with `encoding="utf-8"`, do not let text mode add `\r` to bytes a test compares, and skip symlink cases when the account cannot create symlinks. Before you report a Windows failure as yours, run the same test on a clean branch from `upstream/main`, or read the `windows-pytest` log of a recent `main` run.

## Pull requests

- One topic for each pull request. Small is good.
- Use this shape in the description:
  - **What**: what changed and why.
  - **Files**: the main files.
  - **Verified**: what you ran or looked at, and what you saw.
  - **Not verified**: what you did not run, and why.
- Link the issue (`Closes #nn`).
- If the pull request covers issues that must stay open until acceptance, name every covered issue on one line: `Covers, keep open until acceptance: #nn, #nn`. Mark a partly covered issue as partly covered. Do not write only `Refs #nn`: in #230 that left the coverage unclear on the issue pages, and three agents repeated work the draft already covered.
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

- **An agent session may not be allowed to run the repo's checks** (for example `check-skills.ps1`, `npm test`) in a cloned repo. If so, the agent checks the rules by hand (read the script), says so under "Not verified", and CI is the judge. A human can run them in a terminal.
- **Use a fork and, for parallel work, `git worktree`.** Give each independent pull request its own worktree and branch. Do not touch the other branches.
- **Merging several PRs into protected `main`:** merge one PR at a time. The protected `main` branch requires strict up-to-date checks. GitHub auto-merge is allowed in this repo. For one PR, `gh pr merge <n> --auto --merge --match-head-commit <sha>` merges it when the checks pass. A PR that goes `BEHIND` waits until somebody updates it, so for a batch use the script.
  - The preferred way is the script: `bash scripts/merge-queue.sh <n> <n> ...`. Put all PR numbers in the planned order and start ONE run. After a review, use the pinned form `<n>:<sha>` (the head you reviewed, at least 7 characters). The script then stops if the head is a different commit. The script does the steps below for each PR and stops at the first problem.
  - Never start a second run while one is active. Parallel runs make each other `BEHIND` again. The script refuses to start while it finds an active run. A stopped run (for example a background job that was killed) leaves its lock folder. The next run removes it when the pid in it is gone.
  - The script needs Write access on the repo. It stops if a PR head changes while it waits. Review the new commit, then run it again.
  - If the script stops, fix the cause and run it again with the PRs that are left.
  - Comment check: before it changes a PR, and again just before the merge, the script stops when the PR has any comment, review or line comment, or when a linked issue (named in the PR body with `Closes`, `Fixes`, `Resolves` or `Refs`) got a comment after the work started. The check prints a SHA-256 digest of that exact comment snapshot. Read the comments, then run the script again with `--ack <n>:<digest>` for that PR. The ack covers that snapshot only. The snapshot just before the merge must match the first snapshot of the run, also when it is empty. A new, edited or deleted comment changes the digest and stops the merge. `bash scripts/merge-queue.sh --check-only <n> ...` runs only this check and prints the digest. It changes nothing and needs no lock (exit 0 clean, 1 comments found or ack digest mismatch, 2 GitHub could not be read).
  - `bash scripts/merge-queue.sh --dry-run <n> ...` shows the plan and changes nothing. `--help` shows all options.
  - A maintainer with admin rights can later turn on the GitHub merge queue in the repo settings. The script does not need it.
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
  - **Several sessions, one work folder** (#588). A PR, its worktree and its branch belong to the session that opened the PR.
    - Before you merge, update or delete the PR, worktree or branch of another session, send that session a message. Wait for its answer, or for an instruction from the user in your own chat that names the PR numbers.
    - After a takeover, send the owner session the merged PR numbers and the deleted worktrees and branches.
    - Before you push to a PR branch, run `gh pr view <n> --json state`. If the state is `MERGED` or `CLOSED`, do not push: the commit would reach nothing. Open a new PR from `main` for the commit.
- **PowerShell 5.1 JSON-as-argument trap:** Windows PowerShell 5.1 strips embedded double quotes when passing JSON as a native argument to `powershell.exe -File ... $json`. Never pass JSON as a command argument; pipe it on stdin (`$json | powershell.exe ...`) or write it to a temp file.
- **PowerShell 5.1 BOM trap:** in Windows PowerShell 5.1, `Set-Content -Encoding utf8` and `Out-File -Encoding utf8` write a UTF-8 byte-order mark (BOM, the bytes `EF BB BF`), and `>` writes UTF-16. Many JSON readers, Claude Code among them, then fail (`JSON Parse error: Unrecognized token`). To write JSON or other UTF-8 text, use:
  ```powershell
  [IO.File]::WriteAllText($p, $text, (New-Object Text.UTF8Encoding $false))
  ```
  Never edit files under `~/.claude/plugins/` by hand. Use `/plugin`, or the `extraKnownMarketplaces` entry in `settings.json` (README, "Install procedure"). One BOM in `known_marketplaces.json` stopped the plugin from loading for weeks, and no hook could warn.
- **PowerShell 5.1 JSON size trap:** `ConvertFrom-Json` in Windows PowerShell 5.1 stops at about 2 MB of text. When the data can be large, read JSON with the shared helper `scripts/lib/am-json.ps1` (`Read-AmJson`, `Get-AmField`, `ConvertTo-AmScriptJson`), not `ConvertFrom-Json`. A skill uses a checked copy: list it in `scripts/lib/shared-files.ps1` and run `scripts/sync-shared-files.ps1`.
- **PowerShell: call a quoted exe path with `&`.** `"<path>\gh.exe" auth login` fails with `Unexpected token 'auth'`. Write `& "<path>\gh.exe" auth login`. A tool that winget installed a moment ago is not on PATH in the current session, so you often need its full path.
- **Show what you did not do.** If the agent could not test a feature live, say what it checked instead (state values, screenshots) and what it could not (sound, long motion).
- **Several sessions, one Revit.** `HOUSE-RULES.md` ("Several sessions, one Revit") has the short rules every skill loads. The coordinator also does these things, from real sessions in #95:
  - Say in your own reply which child session will ask the user for an approval, so the user knows where to answer. Ask for a merge approval only after the pull request is open, and name its number: an earlier "push and merge" did not count, and the user had to type it again.
  - Treat every message to a busy session as late. A "do not open the pull request yet" message was read after the pull request was open, and a stop message arrived after the user clicked Keep. The only real stop for a running change is Discard in Revit, clicked by the user. A brief sent to an idle session can also sit unread; do not assume a session picked it up.
  - The user's newest words in any session win. The session that hears them tells the other sessions, and the shared decisions file is updated.
  - Expect usage limits to stop a session in the middle of a Revit step (about ten times in the sessions behind #95, once between a Keep and the sync). The one-line state note in the house rules is what lets a restarted session resume: read it, then re-read the model, before the next step.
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
- a **comment** on an existing **open** issue, when yours is the same topic. Never comment on a closed issue, or on a closed or merged pull request: open a new issue and link the old one as `#nn`.

Scan every feedback text for private data first (see "Privacy").
