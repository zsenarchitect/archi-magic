# archi-magic in the ChatGPT and Codex desktop apps (plugin v0)

Read `providers/README.md` and `providers/shared/ARCHI-MAGIC.md` first.
This file holds only what is special for the ChatGPT/Codex desktop
plugin. The Codex CLI and IDE route stays in `providers/codex/`. This
folder adds the desktop plugin shape on top of the same skills.

Status: v0. The bundle builds and the tools pass fixture tests. It is
**not verified** in the desktop app or on a live Revit yet. The
acceptance steps are in
`plugins/core/skills/am-chatgpt-voice/references/desktop-acceptance.md`.

## Shape

The plugin follows the published desktop plugin shape: one manifest,
one MCP server, one skills folder.

```
.codex-plugin/plugin.json   name, description, skills and MCP pointers
.mcp.json                   one MCP server: archi-magic (local, stdio)
skills/<skill>/SKILL.md     every am-* skill, copied at build time
mcp/archi_magic_mcp.py      the local MCP server (Python standard library)
BUILD-MANIFEST.json         source commit, skill list, build time
```

One plugin connects to one MCP server. The pyRevit server and the
rhino-mcp server stay separate registrations, as in
`providers/shared/mcp-servers.json`. The plugin does not replace them.

## No copied skill text in the repository

Skill text lives once, in `plugins/core|revit|rhino/skills/`. This
folder holds no copy of a skill. A build script generates the bundle:

```
py -3 providers/chatgpt/scripts/build_plugin.py --out <new folder>
py -3 providers/chatgpt/scripts/build_plugin.py --check
```

The build copies the current skills (tests left out), the manifest,
`.mcp.json` and the MCP server into the output folder, and writes
`BUILD-MANIFEST.json` with the source commit and the skill list. The
bundle is generated output: never edit it by hand, never commit it.
Edit the skill in its plugin folder and rebuild. That is the whole
anti-drift rule, and the manifest says which source a bundle came from.

## The local MCP server

`mcp/archi_magic_mcp.py` is pure Python 3 standard library. The desktop
app starts it over stdio through `.mcp.json`. It can also serve HTTP on
`127.0.0.1` only (`serve --http PORT`) for a local client that needs a
URL. It refuses every non-loopback host. It has no authentication, so
never expose the port beyond the same computer.

Eight tools, one verb task each. Six are read-only and carry
`readOnlyHint: true`. A tool with no read-only mark needs host
approval, so every tool here carries the mark on purpose.

| Tool | Read-only | What it does |
|---|---|---|
| `query_model_facts` | yes | Count and list elements in a local model JSON export. |
| `check_issue_board` | yes | Run one am-issue-board check pack on the export. |
| `plan_detail_sheet` | yes | Plan one detail sheet. Plan only, creates nothing. |
| `run_sun_study` | yes | Sunrise, sunset, solar noon, sun position. |
| `classify_masterformat` | yes | Classify one phrase into a MasterFormat division. |
| `get_coord_round_status` | yes | Counters and gate state of a coordination round. |
| `open_viewer` | no | Open the 3D viewer by the `viewer_auto_show` setting. Changes no model. |
| `apply_safe_change` | no | Change one parameter of one element in the local model file, behind the confirmation gate. |

Tool choice, in short: the read tools are the pure calculations and
file reads that already exist as skill scripts, so they run end to end
with no Revit. Typology stays a skill lookup, not a tool, because it
is reference text with questions, not one verb on one input. The write
tool is one parameter of one element, the smallest change that proves
the full loop.

The read tools load the existing skill scripts in place
(`sun_study.py`, `classify.py`, `check_packs.py`,
`detail_sheet_plan.py`, `coord_round.py`, `show_viewer.py`). The server
copies no skill logic. It finds the scripts in the repository layout
and in the bundle layout.

## The write gate

`apply_safe_change` is the only model-write tool. It writes to the
local model JSON file. It does not write to a live Revit model, and it
says so in every result. Live Revit changes stay on am-safe-change
with the pyRevit server and Keep/Discard in Revit.

The gate, in order: dry run, announce what will change, explicit
confirmation, atomic write with a transaction entry, read-back verify.
Without confirmation the tool refuses and writes nothing. The voice
confirmation preference (`voice_confirm`: auto, ask, off, in
`%LOCALAPPDATA%\archi-magic\settings.json`) changes how the agent asks.
It never removes the gate.

## Voice routing and the viewer

The am-chatgpt-voice skill is the router. Low confidence means one
question first, not a guess. On first run it asks the confirmation
mode once and saves it with set time and source, the same evidence
shape as `viewer_auto_show`. "Show me" goes through `open_viewer`,
which follows the am-model-viewer auto-show setting and the
`show_viewer.py` launcher: off means no open, ask or unset means ask
once, auto means open.

## Skydive

Skydive is the computer-use mode of the ChatGPT desktop app. It has no
developer API, and it is not proven that a Skydive session can call
plugin or MCP tools. This plugin does not depend on Skydive. Use
Skydive only as a GUI fallback for a step no tool can reach, then read
the model back and check. Never use GUI clicking as the main path for
a model edit: it has no transaction, no guard and no read-back.

## Not verified

- The desktop app loads this bundle and lists the eight tools.
- Voice input in the app reaches the tools end to end.
- The `.mcp.json` command line (`py -3 ./mcp/archi_magic_mcp.py serve`)
  starts from the bundle folder on Windows.
- The desktop-only submission route and its review.
- A Skydive session calling plugin tools.
- The live Revit route from the desktop app (am-safe-change with
  pyRevit, Keep/Discard), and Rhino through rhino-mcp.

Run the acceptance steps on a real Windows desktop with Revit 2026
before any of these change from "not verified" to fact.
