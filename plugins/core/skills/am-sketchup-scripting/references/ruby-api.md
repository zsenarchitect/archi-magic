# SketchUp Ruby API and startup facts (reference for am-sketchup-scripting)

NOT VERIFIED ON A LIVE SKETCHUP. The author read the pages below on 2026-12-13. No script ran in SketchUp. "Docs" means the page was read. "Unverified" means a forum post, an old version, or memory. Check each one on the first live run.

## 1. Run a Ruby script from outside

| Fact | Status | Source |
|---|---|---|
| Command line is `SketchUp.exe [opts] [file.skp]`. | Forum, SketchUp 8 era. Unverified for 2025 and 2026. | https://community.sketchucation.com/post/1375044 |
| `-RubyStartup "<file.rb>"` runs a Ruby file at start. | Forum posts, 2010 to 2019. No official page found. Unverified for 2025 and 2026. | https://community.sketchucation.com/topic/121859/sketchup-command-line-rubystartup , https://gist.github.com/jimfoltz/f7525da9f11629372d67a23017a74b4c (SketchUp 2016 launcher) |
| A 2019 user could start SketchUp but the file did not run, because the path was not put in the command text. Put the full path in double quotes. | Forum. | https://community.sketchucation.com/post/1621885 |
| `-RubyStartupForceLoad` | Not found on any page. Do not use it. | - |
| Other switches (`-template`, `-notemplate`, `-page`, `-timing`, `-DisableRubyAPI`) | Listed in the forum; the author says they are not confirmed. | https://community.sketchucation.com/post/1375044 |
| Arguments cannot be passed to the script. | Forum, unconfirmed. So the helper uses environment variables `AM_SKP_*`. | https://community.sketchucation.com/topic/121859/sketchup-command-line-rubystartup |
| SketchUp does not run window-less. | Forum. | same topic |
| Opening a `.skp`: give it as the last argument. | Forum. Unverified. | post 1375044 |
| SketchUp loads every `.rb` file in the user Plugins folder at start. Fallback if `-RubyStartup` fails. Needs an install in a user folder, so ask first. | Forum. | https://community.sketchucation.com/post/1621885 |
| `Sketchup.open_file(path, with_status: true)` opens a model from Ruby (2021.0 and later). `show_version_warning_dialog:` since 2026.0. Docs warn: do not save over a file from a newer version. | Docs. | https://ruby.sketchup.com/Sketchup.html |
| `Sketchup.quit` quits. It shows the normal save prompt for an unsaved model. Code after it may not run. Write the result before it. | Docs. | https://ruby.sketchup.com/Sketchup.html |
| `Sketchup.active_model` returns the one model on Windows. | Docs. | same page |
| `Sketchup.is_pro?`, `Sketchup.version` (String) | Docs. | same page |

How the helper gets results out: the Ruby script writes `result.json.tmp`, then renames it to `result.json`. The helper waits for that file. The `UI.start_timer` method runs code later without blocking SketchUp (docs: https://ruby.sketchup.com/UI.html , unverified here).

Unverified: when `-RubyStartup` code runs compared to the model load. The scripts wait with a 1 second repeating timer until `Sketchup.active_model.path` equals the copy, for up to 90 tries.

## 2. API calls for the inventory

All from https://ruby.sketchup.com/Sketchup/Model.html unless noted.

- Units: `model.options['UnitsOptions']['LengthUnit']` (0 inches, 1 feet, 2 mm, 3 cm, 4 m) and `['LengthPrecision']`. From memory, unverified. https://ruby.sketchup.com/Sketchup/OptionsManager.html
- `model.entities` = root entities only, not nested ones. `model.active_entities` = the open group or component. `model.path`, `model.title`, `model.modified?`.
- `Sketchup::Group#definition`, `Sketchup::ComponentInstance#definition`, `#name`, `#layer`, `#bounds` (inches). Memory, unverified.
- `model.definitions` (DefinitionList). `ComponentDefinition#name`, `#instances`, `#count_instances`, `#count_used_instances` (2016+), `#group?`, `#image?`, `#entities`. Docs: https://ruby.sketchup.com/Sketchup/ComponentDefinition.html
- `model.layers` = tags (the Ruby class is still named Layer; Tag is the newer name). `model.materials`. `model.pages` (scenes): `each`, `count`, `selected_page=`, `[]`. Docs: https://ruby.sketchup.com/Sketchup/Pages.html . `Page#name`, `#hidden?`, `#transition_time`: not read on the page, unverified.
- The ruby API has no `model.tags` collection. `model.tags` is a String property (docs).

## 3. Exports (`model.export(path, options)`)

Docs: https://ruby.sketchup.com/Sketchup/Model.html and https://ruby.sketchup.com/file.exporter_options.html . The file extension selects the format. An unsupported extension raises ArgumentError. A wrong option key is ignored without an error.

| Format | Extension | Pro needed (per docs) | Options the scripts use |
|---|---|---|---|
| COLLADA | .dae | No (Pro and Free) | `triangulated_faces`, `doublesided_faces`, `edges`, `texture_maps` |
| IFC | .ifc | Yes | 2026 and later: `ifc_version` ("IFC 2x3" or "IFC 4"), `standard_ifc_hierarchy`, `hidden_geometry`, `tessellated_geometry`, `selectionset_only`. Older: `ifc_types`, `ifc_mapped_items`. The docs say the IFC exporter was replaced with a new one in 2026. |
| DWG, DXF | .dwg, .dxf | Yes | `acad_version` ("acad_2013" and others), `faces_flag`, `construction_geometry`, `dimensions`, `text`, `edges`, `materials` (2019+) |
| OBJ | .obj | Yes | `units` ("model", "inch", "foot", "yard", "mile", "mm", "cm", "m", "km"), `triangulated_faces`, `texture_maps`, `swap_yz`, `selectionset_only` |
| 2D PDF | .pdf | Docs say "Pro 2016+" | Windows keys: `output_profile_lines`, `full_scale`, `map_fonts`, `drawing_units` and more. Not used by the helper. |
| PNG by scene | .png | Not listed as Pro. Unverified. | `view.write_image(filename:, width:, height:, antialias:, transparent:)`, max 16000 px. Docs: https://ruby.sketchup.com/Sketchup/View.html . For PDF use `Model#export`, not `write_image`. |
| glb, usdz | | Added in 2024; the docs do not state a Pro need. Not used by the helper. | |

Scene PNG recipe: set `model.pages.selected_page = page`, wait for the animation, then `write_image`. The docs say the setter animates as if a user clicked the tab. Whether camera and tags are restored is not stated. Unverified.

## 4. Official AI connector, community MCP

- Official: "SketchUp Connector for Claude". Announced 2026-04-28 by Trimble. It runs in a cloud SketchUp session, signs in with a Trimble ID, makes `.skp` models from text or images, and offers a download link. The article does not say it reads a local `.skp` file. https://news.trimble.com/2026-04-28-Trimble-Links-SketchUp-with-Anthropics-Claude,-Bringing-New-Conversational-AI-powered-Capabilities-to-3D-Modeling , https://sketchup.trimble.com/en/blog/article/sketchup-claude-connector . A forum post from the same year asks for an official MCP server for local use, so no local official MCP is known: https://forums.sketchup.com/t/agentic-work-embracing-mcp-agentic-harnesses-to-survive/350957
- Community (option only, the user must approve, needs a download and an extension install):
  - `mhyrr/sketchup-mcp`: Ruby extension with a TCP server in SketchUp plus a Python MCP server; has `eval_ruby`.
  - `zinin/sketchup-mcp2` (PyPI `sketchup-mcp2`): fork; JSON-RPC over TCP, default 127.0.0.1:9876; a viewport screenshot tool needs SketchUp 2026. https://github.com/zinin/sketchup-mcp2 . The Extension Warehouse build keeps `eval_ruby` off; the GitHub build turns it on (per the PyPI text).
  - `darwin/supex`: lets the AI write and run Ruby scripts in git-versioned projects. https://github.com/darwin/supex
- Risk: a local port that runs Ruby is a code-execution door for any local program. Keep it on 127.0.0.1. The author did not read the source of these projects.

## 5. C API (document only)

The SketchUp C API reads and writes `.skp` files without SketchUp. It cannot export 2D images. Docs: https://extensions.sketchup.com/developers/sketchup_c_api/sketchup/index.html . The SDK needs a Trimble developer download and access approval (forum reports that access is gated): https://forums.sketchup.com/t/pending-c-sdk-access-approval-facadeos/349252 . This skill does not use it.
