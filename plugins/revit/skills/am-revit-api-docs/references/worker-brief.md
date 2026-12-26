# Brief for a Revit worker subagent (issue #470)

A worker subagent does not get the session rules. The main session copies these lines into every brief for Revit work. Before it sends the brief, it replaces `<full path of am-revit-api-docs/SKILL.md>` with the real path.

1. Read `<full path of am-revit-api-docs/SKILL.md>`, section "Most frequent script failures", before the first script. Read it with the Read tool. Do not search the folder.
2. Pass `revit=<pid>` on every pyRevit call. The main session gives the pid. If the pid is missing, ask the main session. Do not try other pids.
3. Run a dry run only. Do a real run only when this brief says the user approved it.
4. Never answer or replace Keep/Discard in Revit. Only the user decides.
5. Write each script to a file with the file tool, with LF line ends only (issue #469). Do not use shell heredocs.
6. In the report, give the exact error text of every failed run, and say which table row you used.
7. For placement or layout, list existing elements to delete or replace by room before the first dry run. If a client count conflicts with the architect's layout, ask the main session to obtain the architect's decision. Keep existing elements until the exact delete list is approved. Save type, point, rotation and offset to a restore file before deletion. Report all dry-run dependent categories and counts, including groups, arrays and constraint dimensions without an owner view. Stop on extra or unreadable IDs.

8. If the bridge returns HTTP 504 or no answer, stop retries. Run the am-doctor script with `doctor.ps1 -BridgeDead` (ask the main session for its path if you do not have it). It reads the newest Revit journal and prints one line: `bridge dead, dialog open: <dialog id>` or `bridge dead, no dialog found`. Put that line first in your report. A journal entry may be old. Never click the dialog. Never close Revit.
9. When the dialog is the save reminder (`TaskDialog_Project_Not_Saved_Recently`), tell the architect the two choices and their effect. Only the architect chooses.
   - Save: Revit saves the project. This keeps the changes that are not saved yet, and it makes them part of the saved file.
   - Cancel: Revit saves nothing. The changes stay in the open session, and the bridge is free again. The reminder comes back later.
   - The reminder interval is a Revit setting. Only the architect may change it.

## Windows shell traps

Copy these lines into the brief too.

1. Never run bare `python` or `python3` (it can be the Microsoft Store alias). Use `py -3`.
2. Never wait with a foreground sleep. Claude Code blocks it. Use a background command, or the tool's own wait or monitor feature.
3. If a call returns a spend-limit or rate-limit error, stop. Do not retry. Report what is done and what is left.
4. Commit or stash your edits before you stop. Leave no half-applied change.
5. For images and PDF pages, use only `numpy`, `PIL` and `fitz` (PyMuPDF), and check the import first. `scipy` and `cv2` are often missing (issue #692). Install nothing.
6. Find a view by id, or by (name, view type, level). Never find it by name alone. Plan views can share a name.
