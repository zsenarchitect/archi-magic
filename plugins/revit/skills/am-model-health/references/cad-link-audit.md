# CAD link audit

Read this file from [SKILL.md](../SKILL.md) when you report `cad_links` rows and their flags and suggested fixes. The core rules in SKILL.md still apply to everything here.

### CAD link audit

`result.cad_links[]` has one row for each CAD instance (`ImportInstance`): `name` (file name), `kind` (`linked` or `imported`), `path`, `path_kind`, `status`, `workset`, `pinned`, `view_specific`, `owner_view`, `origin_ft` and `rotation_deg` (insertion point and angle from `GetTotalTransform()`), `extent_ft` (bounding box width and depth), `views`, `creator` and `flags[]`.

- `status` is `Loaded`, `NotFound`, another Revit link status (for example `Unloaded`), `unreadable` (the path could not be read, or Revit returned no path) or `Imported` (no file reference).
- `views` is the number of model views (plans, sections, elevations, 3D) that show a model-level instance. A view-specific instance counts its owner view only. `result.cad_view_count` tells how many views were checked. If `partial` is true, the time limit (`cad_view_budget_s`) stopped the count: say that the counts are lower bounds.

| Flag | Meaning | Suggested fix (never done by this skill) |
|---|---|---|
| `personal OneDrive/SharePoint path` | The path is in `C:\Users\<name>\OneDrive...` | Move the file to the shared document store (for example ACC), then link it again. Do this by hand. |
| `personal folder path` | The path is in another folder of one person's profile (`C:\Users\<name>\<company>\...`, Desktop, Downloads) | Same as above. Use `creator` to find the person. |
| `file not found` | Revit cannot find the file | Repath by hand, or remove the link. |
| `path unreadable` | Revit gave no readable path | Open Manage Links and check the link by hand. |
| `not loaded (...)` | Another link status, for example Unloaded | Reload or remove the link. |
| `not pinned` | Anybody can move it by accident | Pin it (`am-safe-change`). |
| `not on a CAD workset` | Model-level instance on a workset without "CAD" in its name (workshared models only) | Move it to the CAD links workset (`am-safe-change`). |
| `far from the other CAD links` | Insertion point more than `cad_outlier_ft` (default 1,000 ft) from the median of the other model-level CAD instances, and from each of them (3 or more instances needed) | Check the placement with the file owner. |
| `same file placed more than once` | Same file name twice at model level, or twice in one view | Delete the extra copy. A full and a reduced copy of one file have different names; the check does not find them. |
| `shows in N views` | A model-level instance shows in `cad_many_views` (default 25) views or more | Hide it in the views that do not need it (`am-safe-change`, view graphics). |

The audit is read only. Give the fixes as suggestions only. Each model change goes through `am-safe-change` with Keep/Discard in Revit.
