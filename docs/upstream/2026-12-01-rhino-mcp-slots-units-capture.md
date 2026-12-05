# Upstream issue draft: rhino-mcp slot names, open_doc units and materials, viewport capture size

Status: DRAFT. Recorded here per archi-magic issues #289, #292 and #293. Each item below has an upstream number in `mcneel/RhinoAI` (2026-12-04). Do not file an item again. Add a comment to the upstream issue instead.

| Item | Upstream |
|---|---|
| 1 and 2 (slot name, adopted slot) | mcneel/RhinoAI#226, with fix pull requests mcneel/RhinoAI#234 and mcneel/RhinoAI#235 (open) |
| 3 (user's Rhino not listed) | mcneel/RhinoAI#213 |
| 4 (`open_doc` units, `clearFirst`, document replaced) | mcneel/RhinoAI#228, mcneel/RhinoAI#169, mcneel/RhinoAI#231 |
| 5 (capture size) | mcneel/RhinoAI#269 (filed from this draft) |
| Timeout | mcneel/RhinoAI#230, fixed by mcneel/RhinoAI PR 233 (not in a release) |
| Job ids | mcneel/RhinoAI#230 (not taken) |
| Default slot shared by sessions | data point sent to mcneel/RhinoAI#201 |

## Summary

Field sessions in Rhino 8 through the rhino-mcp tools (`spawn_slot`, `list_slots`, `close_slot`, `open_doc`, `run_python`, `get_viewport_image`) met five plugin behaviors. archi-magic documents workarounds (see below). The real fixes belong in rhino-mcp.

1. **Slot names change for the same process.** `spawn_slot` returned one name. Later, `list_slots` showed the same pid and port under a new name. Calls with the old name failed with `rhino_not_installed: the default Rhino couldn't be auto-spawned` or with `slot_not_found`. The first message points at the install, not at a stale name.
2. **A slot that the agent started becomes `adopted: true`.** After the rename, `close_slot` refused with `cannot_close_adopted` and said to ask the user to close a Rhino window that the user never opened.
3. **A user-started Rhino is not listed.** The user's own interactive Rhino did not appear in `list_slots`, and no message said why.
4. **`open_doc` keeps the new document's units and the previous file's materials.** Into a new slot, a file in feet came in at the default millimeters (scaled by 304.8), with a different absolute tolerance. `clearFirst` deletes objects only: materials and textures of the previous file stay in the document.
5. **`get_viewport_image` results go over the tool-result limit or come back blank.** A 900 x 560 capture was about 63,000 characters, so the client saved it to a file. One capture right after a layer visibility change was almost empty.

Also seen: long `open_doc` and `run_python` calls end at the 300 second timeout while Rhino keeps working. That limit is the router's HttpClient timeout, not a client timeout (mcneel/RhinoAI#230). The agent cannot tell whether the job finished.

## Suggested fix (upstream)

- Keep a slot id stable for the life of its process. If it must change, keep "spawned by the agent", so `close_slot` still works on it.
- Do not remove a busy slot as "crashed". Cause of the rename (mcneel/RhinoAI#226; from the RhinoAI source; not tested live): the auto-start and `MCPSpawn` race. The restart makes the router remove the slot. The next announcement is stored as an adopted slot (`SlotStore.AdoptIfNew`). The first call after `spawn_slot` is dropped. A document replaced by script has the same effect (mcneel/RhinoAI#228).
- Return the pid in the `spawn_slot` result, so the agent can record it at once.
- Add a field that says who started the slot (the agent or the user). Keep it when the id changes.
- In `cannot_close_adopted`, do not say that the user started the Rhino unless the router knows it.
- For an unknown slot name, return "slot not found, current slots: ..." with names and pids.
- In `list_slots`, say why a running Rhino is not listed (for example, the plugin is not loaded in that session).
- `open_doc`: when the document is new or empty, match the units and tolerances of the source file. Or return both the source and the document units, with a warning when they differ. Make `clearFirst` also remove unused materials, or report how many materials stayed.
- `get_viewport_image`: keep the result under the tool-output limit (lower quality or size automatically), or save to a file and return the path. Report a blank capture in the metadata. Redraw before the capture.
- Give long calls a job id that a later call can read (mcneel/RhinoAI#230: McNeel raised the timeout and did not add job ids).

## Not verified

- That the race in mcneel/RhinoAI#226 is the only trigger of the rename. It is from the RhinoAI source; not tested live.
- Whether `clearFirst: false` behaves differently for units.
- The cause of the blank capture.

## Environment

- Windows 11, Rhino 8, rhino-mcp plugin as pinned by archi-magic, Claude Code desktop app.
- Session dates: 2026-11 (archi-magic issues #289, #292, #293).

## What archi-magic changed instead (docs and read-only checks)

- `skills/am-rhino-setup/references/rhino-gotchas.md`: slots (stale names, the pid as the key, adopted slots, a missing user Rhino), after a timeout, the unit and tolerance check after `open_doc`, open instead of import, and capture limits.
- `skills/am-rhino-setup/references/texture-repath.md` and `skills/am-rhino-model-health/scripts/rhino_texture_check.py`: the texture repath recipe and its read-only check.

## Addendum 2026-12-04: auto-started default slot shared by parallel sessions (#293)

Draft only. Not filed.

- **What happened.** Two agent sessions tested Rhino scripts at the same time. Neither passed a slot to `get_context`, so rhino-mcp auto-started one default slot, and both sessions used it. While one session tested, the shared document changed from empty to many objects in feet units. Each session said it had not added them. The cause could not be found, because two clients drove one Rhino. A third session tried to start its own Rhino. The start timed out three times, so its work was never tested in Rhino.
- **Suggested fix (upstream).** When a call has no `slot` and more than one client is connected, return an error that lists the current slots instead of using the default slot. Or give each client its own default slot. Return the client or session that last used a slot in `list_slots`. Say in the `spawn_slot` timeout error what the router waited for.
- **Default slot rule (from the RhinoAI source; not tested live).** A call without `slot` goes to this session's last slot, then to the oldest adopted Rhino of any session, then to its own oldest slot. `spawn_slot` does not set the last slot. So the shared database, not only the session, is the likely cause. A Rhino that is adopted again becomes shared by all sessions (mcneel/RhinoAI#201).
- **Not verified.** Why the third start timed out.
- **archi-magic workaround.** `rhino-gotchas.md`, "One Rhino slot, one agent session": each session runs `spawn_slot`, uses only its own slot, writes the slot id in its report, and never uses the default slot.
