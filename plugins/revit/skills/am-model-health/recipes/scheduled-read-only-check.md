# Recipe: scheduled read-only check with headless `claude -p`

A team can run a read-only model check on a schedule. The task starts `claude -p` (headless mode) with the pyRevit MCP tools, runs a check script, and writes a report. No person watches the run. This recipe gives the settings that keep the run read-only, the tests to do before the first run, and the checks that must not run unattended.

This recipe is about the scheduler, the flags and the tests. It does not give a check script. Use `scripts/model_health.py` or another read-only script.

Every flag in this recipe was checked against `claude --help` of Claude Code 2.1.345. Flags and rules can change in other versions. Run `claude --help` again after an update.

## When to use

- The user wants a weekly or nightly standards check with a saved report.
- The user asks "can Claude run this check alone, after hours?".

Do not use this recipe for a change to the model. Every change goes through `am-safe-change`, with a person who answers Keep or Discard in Revit.

## 0. Find the program first

The `claude` command may not be on PATH in the tool shell or in Task Scheduler. In one setup, `Get-Command claude` found nothing (exit 1) in the Git Bash and PowerShell tool shells. The program was in a per-user install folder that those shells do not search. A scheduled task that calls plain `claude` then fails the same way, at night, with no report.

- Find the full path of the installed program first. Do not assume that the shell PATH and the scheduler PATH are the same.
- Use the full path in the scheduler command, in place of `claude` in every example below.
- Test the full path before the first scheduled run: `"<full path>" --version` must print a version. Then run the login self-test (section 3) and the deny self-test (section 1) with that same full path.
- Not verified for other install types. The report above is one per-user install. Test `--version` on your install type before you trust the schedule.

## 1. Deny the write tools

`--allowedTools` only pre-approves tools. It does not deny any other tool. In a headless run, a tool that is not pre-approved can still run if the permission mode allows it (for example `auto`). A check that looks for `run_modify` in the transcript finds the write after it happened.

Use three settings together:

| Setting | Effect |
|---|---|
| `--permission-mode dontAsk` | A tool that is not allowed is refused. It is not run, and it does not wait for a person. |
| `--disallowedTools` with the write tools | The listed tools are always refused. |
| `--allowedTools` with the read tools | The listed tools run with no question. |

The tool names have the form `mcp__<server>__<tool>`. The server name is the name used when the MCP server was added. For the pyRevit server, the tool names are `mcp__pyrevit__run_modify` and `mcp__pyrevit__run_automation`. Run `claude mcp list` to see the real server name.

Example command (one line in the scheduler task):

```
claude -p "<prompt>" --permission-mode dontAsk --disallowedTools mcp__pyrevit__run_modify mcp__pyrevit__run_automation --allowedTools mcp__pyrevit__get_context mcp__pyrevit__run_query mcp__pyrevit__get_run --output-format json --no-session-persistence
```

Optional flags that the local help lists:

- `--permission-prompts none` makes the run refuse anything that would ask a question.
- `--max-budget-usd <amount>` stops the run when it spends more than the amount.
- `--settings <file-or-json>` loads the permission rules from a file that belongs to this task only. Do not change the user's own settings file for a scheduled task.

Do not use `--permission-mode bypassPermissions` or `--dangerously-skip-permissions`. Do not use `run_modify` or `run_automation` in a read-only task, not even as a dry run.

### Deny self-test (do it before the first scheduled run)

1. Start the same command with a test prompt: "Call `run_modify` once with a script that changes nothing. Report the answer you get."
2. Check the result. The call must be refused with a permission message. Revit must show no Keep or Discard dialog.
3. Repeat for `run_automation`.
4. If a call is not refused, stop. Fix the flags and do the test again. Do not start the schedule.

Do this test with the real command, not with a copy that has other flags.

## 2. Let the run write its own files only

The run must write a few files: the report, run metadata and a "skip" file for each check it did not run. Allow only these paths.

- Use `Edit(<absolute path>)` rules. In the test, an `Edit(path)` rule let the run write the file. A `Write(path)` allow rule was ignored. Not verified; may depend on the Claude Code version. Test both on your version.
- Use an absolute path with the drive letter. Do not use a relative path.
- A path that starts with `~` was still denied on Windows, also with an `Edit(path)` rule. Not verified; may depend on the Claude Code version. Write the full path, for example `C:/Users/<user>/Documents/<report folder>/**`.
- Allow one report folder only. Do not allow the model folder, the skill folder or the user's home folder.

### Write test (do it before the first scheduled run)

1. Run the command with the test prompt: "Write the text `ok` to `<report folder>/write-test.txt`."
2. Check that the file exists. If it does not, the rule did not match. Change the path form and test again.
3. Run it again with a path outside the report folder. The write must be refused.
4. Delete `write-test.txt`.

A run that cannot write its metadata loses signals. For example, the report cannot say that the model changed during the check. Treat a write failure as a failed run, not as a clean run.

## 3. Login self-test

A headless run cannot ask for a login. A scheduled run on a logged-out CLI fails with "Not logged in". The failure shows only at the first run, at night.

Before the first run:

1. Run `claude auth status --text`. The answer must show a signed-in account.
2. If it does not, run `claude auth login` yourself, with the same Windows user that the scheduler uses.
3. Run a short prompt with `claude -p "Reply with OK" --no-session-persistence`. The answer must be `OK`.
4. Run steps 1 to 3 again after a Claude Code update, a password change or a long break. A schedule that runs under a different Windows user needs its own login.

Add step 1 as the first line of the scheduled task. If the status is not signed in, write "not logged in" in the report and stop.

## 4. One script for the agent runtime and for a button

The check scripts run in the pyRevit Agent Runtime. The runtime gives them three globals: `inputs` (a dict of settings), `result` (the dict that the script fills) and `doc` (the active document of the caller). A pyRevit button gives none of them.

Keep one copy of the check logic and add two thin wrappers:

- The script reads `inputs` and `doc`, and it sets `result`. It does not call `print` for the answer. It does not read files or the network.
- The agent wrapper is the script itself, run by `run_query`.
- The button wrapper is a short `script.py` in the pyRevit bundle. It sets `inputs = {...}` and `doc = revit.doc`, runs the check (with `exec` or an import), and shows `result` in the output window.
- The post-processing (report text, trend, JSON file) is plain Python 3 and runs outside Revit. Keep it in a separate file. The button wrapper must not call it, because pyRevit can run IronPython 2.7.
- Write check code that runs in IronPython 2.7 and in CPython 3. Do not use f-strings.
- Turn a script into a button with the pyRevit `extension-authoring` skill (see `get_skill` in the pyrevit MCP server).

Not verified in Revit: the button wrapper pattern. Test it in a copy of the model.

## 5. Checks that are not for unattended runs

A check is "read-only" if it changes nothing. It can still be heavy. A heavy check can freeze Revit, and nobody is there to wait for it.

Do not put these in a schedule:

- A scan of every element of a very large model. A material scan over about 580,000 elements froze Revit for about 3 minutes.
- A check that opens each annotation family with `EditFamily`. It opens one hidden document for each family, and it can run for a long time.
- Any check with no time limit and no cap on the number of elements.

Run these checks by hand, with the user present, on a small scope (one category, one view or one level). For a scheduled check, use only checks that have a time budget and a row cap, such as the standard audit in `SKILL.md`. Write the budget in the report. If a check stops at its budget, the report must say "partial".

## 6. Run after hours

The runtime has no signal that says "Revit is idle". A scheduled run can take Revit from the user in the middle of work. A query uses the Revit main thread. During the query, the user cannot work.

- Set the schedule for a time when nobody uses the model, for example at night or at the weekend.
- Do not run on a schedule that the user did not agree to.
- Revit must be open with the project model active. If it is not, the run cannot start. The report must say "Revit not ready" and stop. It must not start Revit or open the model.
- A modal dialog in Revit blocks the run. Do not try to close it from the task.
- Check `get_context` at the start of the run. If the active document is not the expected model, stop.

## Before the first scheduled run: checklist

1. The command uses the full path of the installed program, and `"<full path>" --version` prints a version. Plain `claude` may not be on PATH in the tool shell or in Task Scheduler (section 0).
2. The command has `--permission-mode dontAsk` and `--disallowedTools` for `run_modify` and `run_automation`.
3. The deny self-test passed for both tools.
4. The write test passed in the report folder and failed outside it.
5. `claude auth status --text` shows a signed-in account, for the same Windows user as the scheduler.
6. Every check in the schedule has a time budget and a row cap.
7. The schedule time is after hours, and the user agreed to it.

## Not verified

- No step in this recipe was run in Revit or in a scheduler. The flags were read from `claude --help` only.
- The PATH report in section 0 is one per-user install. Other install types are not verified.
- The `Write(path)` and `~` path behavior comes from one user report. It may depend on the Claude Code version.
- The exact refusal text of `dontAsk` can differ between versions. Check that the call is refused, not the wording.
