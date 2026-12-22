# Grasshopper through the rhino-mcp tools

Read this page before you read or change a Grasshopper definition with the rhino-mcp tools.

**Status of this page.** Every point comes from the RhinoAI source; not tested live. The source is McNeel's `mcneel/RhinoAI` at the pinned commit `15822fd` (router 0.4.0). Nobody ran these tools in Rhino for this page. Treat each point as a hint. Check it in the tool answer.

Adapted from mcneel/RhinoAI (MIT), `rhino/plugin/Tools/GH1/` and `rhino/plugin/Tools/GH2/` (tool names and the meaning of the options).

Grasshopper 1 is the Grasshopper in Rhino 8 and Rhino 9. Grasshopper 2 is in Rhino 9 only.

If Rhino 9 is open and no `g2_*` tool is in the tool list, the AI tool probably uses the router of the Rhino 8 package. That router lists no `g2_*` tools (0.4.1, checked 2026-12-21). See "Rhino 9" in `../kit-README.md`.

## Which tools exist (from the RhinoAI source; not tested live)

Each tool name starts with `g1_` (Grasshopper 1) or `g2_` (Grasshopper 2). The full name in Claude Code has a prefix: `mcp__plugin_rhino-mcp_rhino__g1_apply_graph`.

| Tool (`g1_` and `g2_`) | What it does | Changes the canvas? |
|---|---|---|
| `g1_start`, `g2_start` | Starts Grasshopper. | Yes. Ask first. |
| `g1_search_components`, `g2_search_components` | Looks for components by words. | No. Read only. |
| `g1_describe_component`, `g2_describe_component` | Shows the inputs and outputs of one component. | No. Read only. |
| `g1_get_canvas_graph`, `g2_get_canvas_graph` | Returns the objects and wires on the canvas. | No. Read only. |
| `g1_apply_graph`, `g2_apply_graph` | Places sliders and components and wires them, in one call. | Yes. Ask first. |
| `g1_place_component`, `g2_place_component` | Places one component. | Yes. Ask first. |
| `g1_place_slider`, `g2_place_slider` | Places one number slider. | Yes. Ask first. |
| `g1_connect`, `g2_connect` | Wires one output to one input. | Yes. Ask first. |
| `g1_connect_many`, `g2_connect_many` | Wires many outputs to inputs. | Yes. Ask first. |
| `g1_solve_graph`, `g2_solve_canvas` | Solves the canvas. | Yes. Ask first. |
| `g1_delete_component`, `g2_delete_component` | Deletes one component. | Yes. Ask first. Destructive. |
| `g1_clear_canvas`, `g2_clear_canvas` | Removes every object from the canvas. | Yes. Ask first. Destructive. |

Notes:

- `get_context` also gives a short Grasshopper summary (version, number of components and wires). It never opens a canvas that is closed. It is read only.
- A `g2_*` tool needs Rhino 9. On Rhino 8, use only the `g1_*` tools.
- The solve tool is `g1_solve_graph` for Grasshopper 1 and `g2_solve_canvas` for Grasshopper 2. The names differ.
- The source has the same 12 tools for Grasshopper 2 as for Grasshopper 1. Check the tool list in your session before you call a name.
- `apply_graph` can place script components. A script component can run code. Read the graph before you approve it.
- The setup script puts every tool in the "changes the canvas" column in the Claude Code ask list. Do not remove these rules (see `SKILL.md`).

## Safe order (from the RhinoAI source; not tested live)

1. Pass `slot` on every call (see "Slots" in `rhino-gotchas.md`).
2. Read the canvas first: `get_context`, then `g1_get_canvas_graph`. Tell the user what is on the canvas.
3. Look up components: `g1_search_components`, then `g1_describe_component`. Read the exact input and output names.
4. Build the whole graph in one `g1_apply_graph` call. Give each slider and component a short `key`. Use the keys in the wires.
5. Read the answer. It lists each placed object, each failed placement and each failed wire. A failure does not stop the other steps, so the canvas can be half built. Fix each failure. Do not start again from the beginning.
6. Solve. `g1_apply_graph` solves at the end when `solve` is true (the default). Read the solve summary and the component messages in `g1_get_canvas_graph`.
7. Show the result to the user. Use `get_viewport_image` in Rendered mode (never Raytraced, see "Raytraced hangs Rhino" in `rhino-gotchas.md`) or ask the user to look in Rhino.
8. Never call `g1_clear_canvas` or `g1_delete_component` without the user's clear yes for that action. `g1_clear_canvas` also needs `confirm=true`.

Notes on `apply_graph`:

- By default (`replace=true`), a new wire into an input removes the old wires of that input first. Set `replace=false` to add a wire beside the old ones.
- A name that matches more than one component gives an "ambiguous" error with the candidates. Use the component Guid from `search_components` instead of the name.
- Obsolete and hidden components are not found by name. A Guid still works.
- The tool refuses a wire that would make a loop (a cycle).
- Do not call it "atomic". The code does not undo the earlier steps when one step fails.

## How to save the definition (from the RhinoAI source; not tested live)

At the pinned version there is no tool to open or save a Grasshopper file. The tool list has no `g1_save_definition`. McNeel plans one (`mcneel/RhinoAI#232`). It is not in the pinned version.

Until then:

1. Ask the user to save in Grasshopper: File > Save Document As. Give the folder and the file name that you propose.
2. Do not try to save through `run_python` or `run_command` unless the user asks for it. A script call is a code run and asks first.
3. When `mcneel/RhinoAI#232` ships, its save tool writes a file. It must get an ask rule. Check the setup script before you use it.

## Gotchas

- **Python 3 output.** After a Python 3 script runs in Rhino, the `print` output of Grasshopper Python 3 components without an `out` output can go to the Rhino command line. See "Python 3 output in Grasshopper (mcneel/RhinoAI#142)" in `rhino-gotchas.md`. Keep an `out` output on your own Python 3 components.
- **Sliders.** Use `type` `float`, `int`, `even` or `odd` in Grasshopper 1. Use `decimals` (0 to 12) in Grasshopper 2. A slider with a decimal value failed in an older version. McNeel fixed it in version 0.4.0 (`mcneel/RhinoAI#172`). The pinned version has the fix. Check the slider value in the answer. The tool may change a value that is outside the range or not valid (the answer then carries a note). Read each note.
- **Slot rules.** Always pass `slot`, also on `get_context` and on each `g1_*` call. A call without `slot` can reach the user's Rhino. See "Default slot rule" in `rhino-gotchas.md`.
- **One canvas.** The `g1_*` tools work on the active canvas. If the user opens another definition in the same Rhino, the tools use that one. Read the canvas again before you change it.
- **Units.** Grasshopper uses the unit system of the Rhino document. A slider value of 10 means 10 model units. Check the units first (see "Which document and slot" in `rhino-gotchas.md`). Canvas positions `x` and `y` are in canvas pixels. They are not model units.
- **Canvas positions.** Put the objects in a clear left-to-right order, with space between them. The tool does not arrange them.
- **Rhino 8 and 9.** On Rhino 9 you can have both `g1_*` and `g2_*`. They are two separate canvases. Use one version for one definition.
- **Subagents.** Do not use McNeel's `rhino-*` agents for this work. They get no Rhino tools (`mcneel/RhinoAI#227`).
