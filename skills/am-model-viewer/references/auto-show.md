# Auto-show: why the viewer did not appear, and the fix

## Diagnosis (2026-12-17)

Users reported that the 3D viewer rarely opened during Revit or Rhino scene
work, so they could not see what the agent was doing in the side panel.
Four causes, each checked in the repository:

1. **No rule asked for it.** The skill description triggers only on an explicit
   request ("show the model in 3D"). `HOUSE-RULES.md` and
   `hooks/session-rules.md` never mentioned the viewer. `am-welcome` listed it
   only as a menu example. During normal scene work, nothing told the agent to
   open the panel.
2. **Launch was heavy.** Export, build, copy the page into the working folder,
   then open it: four manual steps. A full-model export measured 121 s on a
   sample model. Agents skipped the optional, expensive step.
3. **The silent snapshot trap.** A `file://` page outside the working folder
   renders in the Browser pane as a static snapshot: scripts do not run and
   the viewer looks empty, with no console error. The exporter writes to the
   temp folder, so the natural path hit this trap.
4. **No preference, no health check.** The agent had no stored user choice to
   follow, and no step verified that the page actually answered.

## Panel mechanisms (checked 2026-12-17)

- **Claude Code Desktop** (Code tab, Browser pane): Claude can start a dev
  server and open it in the Browser pane; by default the preview opens
  `http://localhost:<port>`. In a local session, clicking an HTML path in the
  chat also opens it in the pane. If the pane does not open after a server
  starts, the server card in chat has an **Open** button.
  Source: https://code.claude.com/docs/en/desktop
- **Codex desktop app** (in-app browser): opens local apps such as
  `http://localhost:3000`, file-backed pages, and public sites. Open a link
  from the chat, use **New tab** / Ctrl+T, or mention `@Browser` to have
  Codex open and check the page. The browser is not in the Codex CLI or the
  IDE extension.
  Source: https://codexdesign.io/guides/codex-in-app-browser (follows
  OpenAI's Browser documentation, as of 2026-11-08)

Both panels load `http://127.0.0.1:<port>` reliably. That is the one target
the launcher prints.

## The fix

- **Hard rule** in `hooks/session-rules.md` (injected every session): during
  Revit or Rhino scene work, show the viewer in the panel; first time, ask
  the user and store the answer.
- **One-step launcher** `scripts/show_viewer.py`: builds the page into
  `<workdir>/.model-viewer-out/`, starts or reuses a localhost server for
  that folder, health-checks the page, prints one JSON line with the URL.
  Failure is loud, with the fix named.
- **Stored preference** `viewer_auto_show` (`auto` / `ask` / `off`) in
  `%LOCALAPPDATA%\archi-magic\settings.json`, with `viewer_auto_show_set_at`
  and `viewer_auto_show_source` as evidence that the user set it. The user
  can change it any time: `show_viewer.py pref set auto|ask|off`.
- **Scoped export**: export the active view or one level for the panel copy,
  not the whole model, so the refresh stays in seconds.

## Desktop acceptance steps (run on the user's machine)

Sandbox CI cannot open the real panels. Verify on Windows:

1. Claude Code Desktop, local session in a project folder. Ask for a small
   Revit or Rhino scene change. Expect: the agent asks the viewer preference
   once (first run only), then opens the viewer in the Browser pane and the
   model orbits (scripts run, not a static snapshot).
2. Ask for a second scene change. Expect: no preference question; the panel
   page refreshes from the same `http://127.0.0.1:8765/model.viewer.html`.
3. Codex desktop app, same project. Ask for a scene change. Expect: the agent
   posts the localhost URL; clicking it opens the viewer in the in-app
   browser, or `@Browser` opens it.
4. Set `pref set off`, ask for a scene change. Expect: no viewer, no question.
   Set `pref set auto` to restore.
5. Kill the server process, run `show` again. Expect: a fresh server starts
   and the health check passes, or a loud error names the cause.
