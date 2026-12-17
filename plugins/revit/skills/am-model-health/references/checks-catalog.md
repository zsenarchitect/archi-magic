# Result format and check catalog

Read this file from [SKILL.md](../SKILL.md) when you read `result`, explain a metric id, or need the thresholds (WARN and BAD) of a check. The core rules in SKILL.md still apply to everything here.

## What the script returns

`result` is JSON: `model`, `revit_year`, `timestamp`, `path`, `workshared`, and `metrics[]`. Each metric has `id`, `label`, `value`, `unit`, `threshold {warn, bad}`, `status` (`ok`, `warn`, `bad` or `info`), `hint`, and `details[]` (`label`, `count`, `ids` = element IDs).

| id | What it counts | WARN above / BAD above |
|---|---|---|
| `warnings` | Revit warnings, grouped by warning text | 50 / 500 |
| `links_unloaded` | Revit link types that are not loaded | 0 / 2 |
| `links_unpinned` | Revit link instances that are not pinned | 0 / 3 |
| `links_not_shared` | Link instances named `location <Not Shared>` (hint, English Revit only) | 0 / - |
| `links_far` | Link origins more than 100 m from the project origin (hint) | 0 / - |
| `links_total` | Link instances, and link types not placed | information |
| `in_place_families` | In-place families (instances grouped by family) | 10 / 30 |
| `rooms_unplaced` | Rooms with no location | 0 / 20 |
| `rooms_not_enclosed` | Placed rooms with zero area | 0 / 10 |
| `rooms_redundant` | Rooms in "Multiple Rooms are in the same enclosed region" warnings (English Revit only) | 0 / 10 |
| `duplicate_marks` | Model elements that share a Mark in the same category | 0 / 50 |
| `cad_imported` | Imported (not linked) CAD | 0 / 5 |
| `cad_links` | CAD instances (linked or imported) with at least one CAD flag (see "CAD link audit") | 0 / 3 |
| `heavy_2d_views` | Views with 250 or more 2D elements (see "Heavy 2D views") | 0 / 10 |
| `views_not_on_sheets` | Printable views and schedules that are not on a sheet | 150 / 400 |
| `color_schemes` | Color fill schemes with no users (see "Color fill scheme usage") | 0 / - |
| `file_size` | Size of the local .rvt file, in MB | 300 / 600 |

For hidden elements in one view, use the [visibility recipe](../../am-safe-change/recipes/graphics-and-materials/hidden-elements.md). It separates direct hides from category, filter and template settings.

The two link hints are not proof. The Revit API has no simple "uses shared coordinates" flag. Say "hint" when you report them.
