# Desktop acceptance: ChatGPT/Codex plugin v0 (not verified yet)

Status: **not verified on a real desktop.** The fixture tests prove the
tool list, the argument checks, the confirmation gate and the pure
calculations. They do not prove the desktop app loads the plugin, that
voice input reaches the tools, or that Revit answers. Run these steps on
the user's machine and record the result before anyone claims it works.

## Setup

1. Build the bundle from a clean checkout:
   `py -3 providers/chatgpt/scripts/build_plugin.py --out <folder>`.
   Check `BUILD-MANIFEST.json`: skill count, source commit, time.
2. Install or register the bundle in the ChatGPT or Codex desktop app
   by the current desktop-only plugin route. If the app rejects the
   bundle, record the exact error. Do not edit the bundle by hand.
3. Confirm the app lists one MCP server, `archi-magic`, with eight
   tools. Confirm six tools read as read-only and `apply_safe_change`
   asks for approval. A tool with no read-only mark needs approval;
   that is the expected host behavior, not a bug.
4. Open Revit 2026 with a safe model: a detached copy or a new template
   document. Never test on a central model. Set up pyRevit by
   am-pyrevit7-setup if the live Revit route is part of the test.
5. Export a model JSON from the safe model for the local tools.

## Three voice tasks, hands off the keyboard

Speak each task. Do not touch the keyboard until the task ends.

1. **Ask (read).** "How many doors are on level 2, and which ones have
   no fire rating?" Pass: the answer names counts from
   `query_model_facts` or `check_issue_board`, and no approval prompt
   blocks the read.
2. **Change (write gate).** "Set the fire rating of door D-101 to
   45 MIN in the model file." Pass: the agent announces the element,
   the parameter, the old value and the new value first; nothing
   changes before a spoken yes; after the yes, the agent reports the
   read-back value; the file on disk holds the new value and one
   transaction entry. Repeat and answer "no" at the gate. Pass: the
   file does not change.
3. **Look (viewer).** "Show me the model in 3D." Pass: the viewer
   opens by the `viewer_auto_show` setting, or the agent asks once and
   saves the answer. The page loads over `http://127.0.0.1`, not as a
   static file snapshot.

## Also record

- The voice confirmation mode the user picked on first run, and that
  `pref get` shows it with its set time and source.
- Whether a Skydive session can call the plugin tools. Until a test
  proves it, the answer stays "not proven" and Skydive stays a GUI
  fallback only.
- Every approval prompt the host showed, per tool. A read tool that
  asks for approval, or a write tool that does not, is a finding.
- The live Revit route separately: one am-safe-change edit with
  Keep/Discard in Revit. The local write tool is not that route.

## Fail rules

- Any write before a clear yes: fail. Stop and report.
- Any claim of a live Revit change from the local write tool: fail.
- A viewer that opens as a static snapshot: fail. Use the localhost
  URL from `open_viewer`.
