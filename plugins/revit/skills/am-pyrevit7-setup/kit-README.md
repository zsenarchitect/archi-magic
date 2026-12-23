# pyRevit 7 + Agent Runtime kit (no admin rights)

This kit sets three things up for the current Windows user:
1. **pyRevit 7**, installed per-user. No admin rights needed.
2. **Revit 2024–2026 repointed** to pyRevit 7. This works even when IT installed an older pyRevit (6.x) machine-wide.
3. **The pyRevit Agent Runtime connected to Claude Code**, so Claude can read and edit your open Revit model.

## Read this first: your data

Read this before you start the setup.

- Claude sends what it reads from the model to the AI provider. This includes element data, parameter values, pictures of views (`capture_view` takes them), and project and file names.
- pyRevit keeps a plain-text record of each run in `%APPDATA%\pyRevit\agent` for up to 14 days. This folder is in your Roaming profile, so it can copy to your office servers.
- Claude keeps the chat records in `%USERPROFILE%\.claude\projects`.
- If you are not sure the project allows AI tools, ask your BIM manager first.

## Option A: double-click (about 2 minutes)

1. Save your work and **close Revit**.
2. Double-click **`Setup-pyRevit7.cmd`**. Wait for `Done. No problems found.`, then press a key.
3. Open Revit and **open a model**. The connection check needs one. Any Autodesk sample model is fine, for example *Snowdon Towers Sample Architectural* from the Home screen.
4. Check pyRevit → About. It should say **7.0**.
   - **When it works:** you see one pyRevit tab, and About says 7.x. If IT installed pyRevit for all users, Revit can show one dialog at start: "Duplicated AddInId ... Failed to initialize the add-in 'PyRevitLoader'". This is Revit refusing the second (machine-wide) pyRevit. Close the dialog.
   - **When no pyRevit tab shows, or About says 6.x:** this is not harmless. Close Revit and run `Setup-pyRevit7.cmd -Repoint -Verify`. Read its warnings, then start Revit again. With Claude Code, ask it to run `am-doctor`: it finds two per-user pyRevit manifests, or one with the same file name as the machine-wide manifest. If About still says 6.x after that, send `IT-REQUEST.md` to IT.
   - Why: the setup writes `%APPDATA%\Autodesk\Revit\Addins\<year>\pyRevit7.addin`, with the same add-in ID (AddInId) as the machine-wide `pyRevit.addin`. Older versions of this kit wrote the per-user file as `pyRevit.addin`, the same name as the machine-wide one. Then Revit said the file "is duplicated", and Revit 2026.4 loaded no pyRevit at all (issue #258). A new run removes that old file (the undo journal keeps a copy).
5. Double-click `Setup-pyRevit7.cmd` again. This time the Verify section shows `Revit 20xx ... responding`.
   - **When it does not respond:** do not start Revit with "Run as administrator". pyRevit does not start the agent host in such a Revit, and Reload does not help. With User Account Control (UAC) off, an admin account always runs Revit this way. `am-doctor` shows this as AGENT_ELEVATED_REVIT.
6. Restart the Claude desktop app. In a **new** Code session, paste this line: *"Setup is done. Run am-welcome and give me a first safe Revit question."* Without the archi-magic plugin (kit only), ask instead: *"use the pyrevit tools to get the context of my open Revit model"*.

## Option B: let Claude Code do it

With the archi-magic plugin installed, ask Claude Code to "set up pyRevit 7". The `am-pyrevit7-setup` skill runs the same script and walks you through the Revit check.

## Good to know

- **Updates:** each run compares the installed pyRevit with the latest release on GitHub. It installs when the installed version is older, and skips when it is the same or newer. `-Verify` prints `pyRevit X installed, Y available` when an update exists. To update, close Revit and run `Setup-pyRevit7.cmd` (or `-Install -Repoint -Verify`). If GitHub cannot be reached and pyRevit 7 is already installed, the script prints a warning and continues.
- **Re-run the kit after any pyRevit update.** The pyRevit installer and `pyrevit attach` remove the per-user fix, so Revit can fall back to 6.x. Re-running is safe; `Setup-pyRevit7.cmd -Repoint -Verify` only repoints and checks.
- **Approvals:** every model change Claude makes asks for your approval inside Revit. **Keep** commits it as one undo step. **Discard** rolls it back.
- **Data:** see "Read this first: your data" above.
- **Undo:** run `Setup-pyRevit7.cmd -Undo`. See "Undo" below.
- **Installer check:** the script downloads the latest pyRevit release from GitHub. It runs the installer only when the file matches the SHA256 checksum from GitHub and the signature is valid and comes from the known pyRevit signer (Jean-Marc Couffin, through Microsoft ID Verified signing). If one check fails, the script stops with exit code 3 and does not run the installer.
- **Logs and backups:** each run writes a log to `%TEMP%\pyrevit7-setup\<timestamp>\`. Backups and the undo journal go to `%LOCALAPPDATA%\archi-magic\backups\pyrevit7-setup\<timestamp>\`, because cleanup tools can empty `%TEMP%`.
- **Clean long-term fix (IT, needs admin):** uninstall the machine-wide pyRevit 6.x, or delete `C:\ProgramData\Autodesk\Revit\Addins\<year>\pyRevit.addin`. The per-user setup keeps working after that, and the "Duplicated AddInId" dialog stops.
- **Do not edit Claude Code files under `%USERPROFILE%\.claude\plugins` by hand.** Use `/plugin` in Claude Code. A Windows PowerShell 5.1 edit (`Set-Content -Encoding utf8`, `Out-File`) adds a byte-order mark, and then no Claude Code plugin loads.
- **`pyrevit run` scripts still use the old pyRevit until IT does that.** Batch or CI runs with `pyrevit run` read the machine-wide manifest, not the per-user fix. A test with CLI 7.0 loaded pyRevit 6.4 from `C:\Program Files\pyRevit-Master`. Revit opened by hand and the archi-magic skills (`pyrevit agent run`) are not affected. `am-doctor` shows this as HEADLESS_OLD_PYREVIT. A ready-to-send IT request is in `IT-REQUEST.md`.

## Undo

`Setup-pyRevit7.cmd -Undo` reverses the latest setup run that is not undone yet. `Setup-pyRevit7.cmd -Undo -Stamp <timestamp>` reverses one given run. The timestamp is a folder name under `%LOCALAPPDATA%\archi-magic\backups\pyrevit7-setup\`.

Each run that changes something writes `journal.json` in that folder. Undo reads it and does this:

- It restores each per-user Revit manifest that the run replaced or deleted (an exact byte copy). It deletes each manifest that the run created.
- It restores the previous `pyrevit` MCP registration in Claude Code, or removes the one that the run added.
- It restores the previous agent setting (enabled or disabled) and the previous policy. If the previous policy was `auto`, undo restores it and shows a warning: model changes then run without Keep/Discard.

Undo does not need admin rights and does not stop Revit. If Revit is running, the manifest changes apply the next time Revit starts. Undo does not uninstall pyRevit 7. A manifest that changed after the run (for example, after a pyRevit update) is skipped with a warning. Add `-Force` to restore it anyway.

## Script switches

`pyrevit7-setup.ps1 [-Install] [-Repoint] [-EnableAgent] [-Verify] [-Force] [-StopMcp] [-Policy ask|readonly]`, or `pyrevit7-setup.ps1 -Undo [-Stamp <timestamp>] [-Force]`. With no switch, it runs all four setup steps. `-Verify` alone only checks and changes no setting. Pass each switch bare: with `powershell -File`, a value such as `-EnableAgent:$false` arrives as text and the run stops with a parameter conversion error. `-Install` installs the latest release only when the installed version is missing or older; `-Force` reinstalls even when the latest is present. `-StopMcp` stops the `pyrevit.exe` processes that run from the per-user install before the installer runs (see exit code 9); without it the script never stops them. After `-Install` alone, run `-Repoint` too: the installer removes the per-user fix.

`-ClaudeCli <path to claude.exe>` names the Claude Code command-line program (CLI). Use it when the script says `Claude Code CLI not found` (exit code 6). The message lists the folders that the script searched.

`-EnableAgent` sets the agent policy to `ask`, so every model change needs Keep/Discard in Revit. Use `-Policy readonly` to block all model changes. A re-run keeps an existing `readonly` policy unless you pass `-Policy`. The script never sets `auto` (changes without approval). `-Verify` reports a problem when the policy is not `ask` or `readonly`.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | OK |
| 1 | Unexpected error. Read the log that the script names. |
| 2 | Close Revit first |
| 3 | Install failed |
| 4 | Repoint failed |
| 5 | Agent setup incomplete |
| 6 | Verify found problems |
| 7 | Nothing to undo (no journal, or the run is already undone) |
| 8 | Undo finished with problems (some items were skipped or failed) |
| 9 | pyRevit files are in use: a `pyrevit.exe` from the per-user install still runs, usually the `pyrevit mcp` server of an open Claude Code session. Close all Claude Code sessions and run again, or run again with `-StopMcp` (stops those processes; the sessions lose the pyrevit tools until they restart) |
